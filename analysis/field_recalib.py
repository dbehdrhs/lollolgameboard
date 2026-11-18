"""사용자 재보정(앱 '재보정' 화면, project.quarters[q].fieldCalib) → 경기장 대응 재전파. 작업 qitem-20261117193018-90045e5cd232194c (B).
사용: python3 analysis/field_recalib.py --project 내보낸.json --quarter 1 --map analysis/work/field/map-q1-v2.json --out analysis/work/field/map-q1-v3.json [--radius 30]
- 재보정 한 장(4점 이상) = 그 화면의 화면 → 경기장 평면 호모그래피(DLT, 가정 치수의 기준점 좌표, app/field_view.mjs landmarks와 같은 정의).
- 같은 기준 화면의 앞뒤 radius초 프레임은 영상 사이 연결(T_calib⁻¹ · T_frame)로 그 재보정에 잇는다. 사용자 재보정이 자동 결과보다 우선한다.
- 결과는 대응 파일의 기준 화면에 'Hg'(화면 → 지면)로 들어간다. analysis/field_export.py가 Hg를 쓴다. 표준 라이브러리만 쓴다.
- 이후: python3 analysis/field_export.py --quarter 1 --map <out> ... 로 앱 자료를 다시 만든다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def landmarks(d):
    """app/field_view.mjs landmarks()와 같은 이름·좌표(가정 치수)."""
    L, ln, bw, gw, pw, hw = d['length'] / 2, d['length'], d['box_width'] / 2, d['goal_area_width'] / 2, d['goal_width'] / 2, d['width'] / 2
    out = []
    for m, label in ((0, '오른쪽 골'), (1, '왼쪽 골')):
        X = (lambda x: ln - x) if m else (lambda x: x)
        Y = (lambda y: -y) if m else (lambda y: y)
        near, far = ('먼 쪽', '카메라 쪽') if m else ('카메라 쪽', '먼 쪽')
        out += [(f'{label} 골포스트 밑동({far})', X(0), Y(-pw)), (f'{label} 골포스트 밑동({near})', X(0), Y(pw)),
                (f'{label} 박스·골라인 모서리({far})', X(0), Y(-bw)), (f'{label} 박스·골라인 모서리({near})', X(0), Y(bw)),
                (f'{label} 박스 앞 모서리({far})', X(d['box_depth']), Y(-bw)), (f'{label} 박스 앞 모서리({near})', X(d['box_depth']), Y(bw)),
                (f'{label} 골 에어리어 앞 모서리({far})', X(d['goal_area_depth']), Y(-gw)), (f'{label} 골 에어리어 앞 모서리({near})', X(d['goal_area_depth']), Y(gw)),
                (f'{label} 페널티 스폿', X(d['spot']), 0.0)]
    out += [('센터마크', L, 0.0), ('하프라인·센터서클 교점(먼 쪽)', L, -d['circle_r']), ('하프라인·센터서클 교점(카메라 쪽)', L, d['circle_r']),
            ('하프라인·터치라인 교점(먼 쪽, 폭 가정)', L, -hw), ('하프라인·터치라인 교점(카메라 쪽, 폭 가정)', L, hw)]
    return {n: (round(x, 2), round(y, 2)) for n, x, y in out}


def _solve(A, b):
    n = len(b); M = [row[:] + [v] for row, v in zip(A, b)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            raise ValueError('singular')
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * bb for a, bb in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]


def homography(src, dst):
    """최소제곱 DLT(h33=1, 정규방정식). 4점 이상, 같은 직선 위만이면 실패."""
    if len(src) < 4:
        return None
    A, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    AtA = [[sum(r[i] * r[j] for r in A) for j in range(8)] for i in range(8)]
    Atb = [sum(r[i] * bb for r, bb in zip(A, b)) for i in range(8)]
    try:
        h = _solve(AtA, Atb)
    except ValueError:
        return None
    return [h[0:3], h[3:6], [h[6], h[7], 1.0]]


def apply(H, p):
    w = H[2][0] * p[0] + H[2][1] * p[1] + H[2][2]
    return ((H[0][0] * p[0] + H[0][1] * p[1] + H[0][2]) / w, (H[1][0] * p[0] + H[1][1] * p[1] + H[1][2]) / w)


def matmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def inv3(m):
    a, b, c = m[0]; d, e, f = m[1]; g, h, i = m[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [[(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
            [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]]


def recalib(project, quarter, mp, dims, radius=30):
    lm = landmarks(dims)
    calibs = project['quarters'][str(quarter)].get('fieldCalib') or []
    frames = dict(mp['frames']); anchors = dict(mp['anchors']); report = []
    for k, c in enumerate(sorted(calibs, key=lambda c: c['time'])):
        pts = [p for p in c['points'] if p['name'] in lm]
        t = round(c['time'] * 25)
        r0 = mp['frames'].get(str(t))
        H = homography([(p['x'], p['y']) for p in pts], [lm[p['name']] for p in pts])
        if H is None or not r0 or r0.get('a') is None:
            report.append({'time': c['time'], 'points': len(pts), 'used': False, 'why': 'fewer than 4 usable points or no mapping at that frame'}); continue
        err = [((apply(H, (p['x'], p['y']))[0] - lm[p['name']][0]) ** 2 + (apply(H, (p['x'], p['y']))[1] - lm[p['name']][1]) ** 2) ** .5 for p in pts]
        aid = str(2000 + k)
        anchors[aid] = {'frame': t, 'Hg': H, 'quality': {'user_points': len(pts), 'max_resid_m': round(max(err), 2)}, 'source': 'user recalibration'}
        Tc_inv = inv3(r0['T']); n = 0
        for i in range(t - radius * 25, t + radius * 25 + 1):
            ri = mp['frames'].get(str(i))
            if ri and ri.get('a') == r0['a']:
                frames[str(i)] = {**ri, 'a': int(aid), 'T': matmul(Tc_inv, ri['T']), 'how': (ri.get('how') or '') + '+user'}; n += 1
        report.append({'time': c['time'], 'points': len(pts), 'used': True, 'frames': n, 'max_resid_m': round(max(err), 2)})
    return {**mp, 'anchors': anchors, 'frames': frames}, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--project', required=True); ap.add_argument('--quarter', type=int, required=True)
    ap.add_argument('--map', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--dims', default='app/auto-v5/field-q1-000000.json', help='가정 치수를 읽을 v5 자료 파일')
    ap.add_argument('--radius', type=int, default=30)
    a = ap.parse_args()
    project = json.loads(Path(a.project).read_text(encoding='utf-8'))
    mp = json.loads(Path(a.map).read_text(encoding='utf-8'))
    dims = json.loads(Path(a.dims).read_text(encoding='utf-8'))['dims_assumed']
    out, rep = recalib(project, a.quarter, mp, dims, a.radius)
    Path(a.out).write_text(json.dumps(out), encoding='utf-8')
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
