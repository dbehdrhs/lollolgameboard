"""경기장 평면 보정(호모그래피) 계산과 유효성 판정. 표준 라이브러리만 사용한다.

좌표 약속
- 영상 좌표: 원본 프레임 픽셀, 원점 왼쪽 위, x 오른쪽, y 아래.
- 경기장 좌표: 실제 치수가 확인되지 않았으므로 단위는 'pitch-normalized'다.
  u = 한쪽 골라인(0)에서 반대 골라인(1)까지, v = 한쪽 터치라인(0)에서 반대 터치라인(1)까지.
  치수 없이 정의되는 기준점(모서리, 하프라인과 터치라인 교점, 센터 스폿)만 기본 모델에 둔다.
  미터 좌표(105x68 등)는 가정하지 않는다.
- 기준선: 이번 경기는 흰색 경기장 선만 쓴다. 사용자 확인(2026-11-15): 주황색 선은 어린이용이며
  이 경기와 무관하다. 주황 기준점은 보정 입력에서 거부한다(원본 픽셀은 보존).
- H는 영상 픽셀 → 경기장 좌표 변환이다. 재투영 오차는 경기장 점을 H^-1로 영상에 되돌려 px로 잰다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

FIELD_UNIT = 'pitch-normalized'
ALLOWED_LINE_COLORS = {'white'}

# 치수 없이 정의되는 흰 선 기준점. 실제 경기장 방향(어느 쪽이 u=0인지)은 구간별로 사람이 확인해야 한다.
DIMENSION_FREE_LANDMARKS = {
    'corner_u0_v0': (0.0, 0.0), 'corner_u0_v1': (0.0, 1.0),
    'corner_u1_v0': (1.0, 0.0), 'corner_u1_v1': (1.0, 1.0),
    'halfway_v0': (0.5, 0.0), 'halfway_v1': (0.5, 1.0),
    'center_spot': (0.5, 0.5),
}


class CalibrationError(ValueError):
    pass


@dataclass
class Correspondence:
    image_px: tuple
    field_uv: tuple
    landmark: str = ''
    line_color: str = 'white'
    role: str = 'fit'          # 'fit'(적합용) 또는 'check'(평가용, 적합에 쓰지 않음)


def _solve(a, b):
    """가우스 소거(부분 피벗)로 a x = b를 푼다."""
    n = len(a)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise CalibrationError('특이 행렬: 기준점 배치가 퇴화했다')
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            for c in range(col, n + 1):
                m[r][c] -= f * m[col][c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def _normalizer(points):
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    d = sum(math.hypot(p[0] - cx, p[1] - cy) for p in points) / len(points)
    s = math.sqrt(2) / d if d > 0 else 1.0
    return [[s, 0, -s * cx], [0, s, -s * cy], [0, 0, 1]]


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def invert(h):
    a, b, c = h[0]; d, e, f = h[1]; g, i_, j = h[2]
    det = a * (e * j - f * i_) - b * (d * j - f * g) + c * (d * i_ - e * g)
    if abs(det) < 1e-15:
        raise CalibrationError('역행렬 없음')
    inv = [[e * j - f * i_, c * i_ - b * j, b * f - c * e],
           [f * g - d * j, a * j - c * g, c * d - a * f],
           [d * i_ - e * g, b * g - a * i_, a * e - b * d]]
    return [[v / det for v in row] for row in inv]


def apply(h, pt):
    x, y = pt
    w = h[2][0] * x + h[2][1] * y + h[2][2]
    if abs(w) < 1e-12:
        raise CalibrationError('지평선 위의 점은 평면에 투영할 수 없다')
    return ((h[0][0] * x + h[0][1] * y + h[0][2]) / w, (h[1][0] * x + h[1][1] * y + h[1][2]) / w)


def _triangle_area(a, b, c):
    return abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2


def _hull_area(points):
    pts = sorted(set(points))
    if len(pts) < 3:
        return 0.0
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    return abs(sum(hull[i][0] * hull[(i + 1) % len(hull)][1] - hull[(i + 1) % len(hull)][0] * hull[i][1] for i in range(len(hull)))) / 2


def check_inputs(corrs, frame_size=(1280, 720), min_points=4, min_coverage=0.05, collinear_ratio=0.01):
    """적합 입력의 퇴화 여부를 판정하고 사유 목록을 돌려준다(빈 목록 = 통과)."""
    reasons = []
    for c in corrs:
        if c.line_color not in ALLOWED_LINE_COLORS:
            reasons.append(f'{c.landmark or c.image_px}: {c.line_color} 선 기준점은 이번 경기 보정에 쓰지 않는다(흰 선만)')
    fit = [c for c in corrs if c.role == 'fit']
    if len(fit) < min_points:
        reasons.append(f'적합용 기준점 {len(fit)}개 < {min_points}개')
        return reasons
    img = [c.image_px for c in fit]
    hull = _hull_area(img)
    coverage = hull / (frame_size[0] * frame_size[1])
    if coverage < min_coverage:
        reasons.append(f'기준점이 화면의 {coverage:.1%}만 덮는다(최소 {min_coverage:.0%})')
    # 어떤 세 점이든 거의 일직선이면 4점 적합이 불안정하다.
    if len(fit) == 4:
        diag2 = (frame_size[0] ** 2 + frame_size[1] ** 2)
        for i in range(4):
            tri = [img[j] for j in range(4) if j != i]
            if _triangle_area(*tri) < collinear_ratio * diag2 / 2:
                reasons.append(f'기준점 세 개가 거의 일직선이다: {tri}')
                break
    fields = [c.field_uv for c in fit]
    if _hull_area(fields) < 1e-6:
        reasons.append('경기장 쪽 기준점이 일직선/중복이다')
    return reasons


def fit_homography(corrs):
    """정규화 DLT(h33=1) 최소제곱 적합. H: 영상 px → 경기장 좌표."""
    fit = [c for c in corrs if c.role == 'fit']
    if len(fit) < 4:
        raise CalibrationError('기준점 4개 이상 필요')
    src = [c.image_px for c in fit]
    dst = [c.field_uv for c in fit]
    ts, td = _normalizer(src), _normalizer(dst)
    s = [apply(ts, p) for p in src]
    d = [apply(td, p) for p in dst]
    rows, rhs = [], []
    for (x, y), (u, v) in zip(s, d):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); rhs.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y]); rhs.append(v)
    ata = [[sum(r[i] * r[j] for r in rows) for j in range(8)] for i in range(8)]
    atb = [sum(r[i] * b for r, b in zip(rows, rhs)) for i in range(8)]
    h = _solve(ata, atb)
    hn = [[h[0], h[1], h[2]], [h[3], h[4], h[5]], [h[6], h[7], 1.0]]
    full = matmul(invert(td), matmul(hn, ts))
    scale = full[2][2]
    return [[v / scale for v in row] for row in full]


def reprojection_errors_px(h, corrs, role=None):
    """경기장 점을 영상으로 되돌렸을 때 관측 px와의 거리."""
    hinv = invert(h)
    out = []
    for c in corrs:
        if role and c.role != role:
            continue
        x, y = apply(hinv, c.field_uv)
        out.append(math.hypot(x - c.image_px[0], y - c.image_px[1]))
    return out


def percentile(values, p):
    """평가 계약 정의: 정렬한 n개 중 ceil(p*n)번째 값, n=0이면 None."""
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(p * len(s)) - 1)]


@dataclass
class CalibrationResult:
    calibration_id: str
    valid: bool
    reasons: list = field(default_factory=list)
    homography: list | None = None
    fit_rms_px: float | None = None
    check_median_px: float | None = None
    check_p95_px: float | None = None
    check_count: int = 0
    field_unit: str = FIELD_UNIT
    valid_from_pts: int | None = None   # 유효 구간(프레임 PTS tick). 구간 밖 재사용 금지.
    valid_to_pts: int | None = None


def calibrate(calibration_id, corrs, valid_from_pts, valid_to_pts, frame_size=(1280, 720), max_check_p95_px=None):
    """기준점으로 보정을 만들고 평가용 점(role='check')의 재투영 오차로 유효성을 판정한다.

    max_check_p95_px가 None이면 수치 합격선은 판정하지 않는다(수락 수치는 측정 후 확정).
    평가용 점이 없으면 valid=False(독립 근거 없음)로 둔다.
    """
    reasons = check_inputs(corrs, frame_size)
    res = CalibrationResult(calibration_id, False, reasons, valid_from_pts=valid_from_pts, valid_to_pts=valid_to_pts)
    if reasons:
        return res
    h = fit_homography(corrs)
    res.homography = h
    fit_err = reprojection_errors_px(h, corrs, 'fit')
    res.fit_rms_px = math.sqrt(sum(e * e for e in fit_err) / len(fit_err))
    chk = reprojection_errors_px(h, corrs, 'check')
    res.check_count = len(chk)
    if not chk:
        res.reasons.append('적합에 쓰지 않은 평가용 기준점이 없어 보정을 검증할 수 없다')
        return res
    res.check_median_px = percentile(chk, .5)
    res.check_p95_px = percentile(chk, .95)
    if max_check_p95_px is not None and res.check_p95_px > max_check_p95_px:
        res.reasons.append(f'평가점 재투영 P95 {res.check_p95_px:.2f}px > {max_check_p95_px}px')
        return res
    res.valid = True
    return res


def to_field(result: CalibrationResult, image_px, pts_ticks):
    """유효한 보정의 유효 구간 안에서만 영상 점을 경기장 좌표로 바꾼다. 아니면 None."""
    if not result.valid or result.homography is None:
        return None
    if result.valid_from_pts is None or not (result.valid_from_pts <= pts_ticks <= result.valid_to_pts):
        return None
    return apply(result.homography, image_px)
