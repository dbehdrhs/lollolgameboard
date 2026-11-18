"""추적 ID 단위 속도·이동거리(근사·자동 추정). 작업 qitem-20261118054619-40d03fefd1bf0ed1. 표준 라이브러리만 쓴다.
사용: python3 analysis/speed_stats.py --field app/auto-v5 --teams app/auto --quarter 1 --out app/auto-v5/speed-q1.json [--window 15] [--range 22500:24000]
- 입력: 경기장 좌표 자료(field-qN-*.json, 관측 프레임만 들어 있음 — 보간 위치는 내보내지 않음). 좌표 버전(data_version)을 결과에 적는다.
  좌표를 고치면 같은 명령으로 다시 만든다.
- 방법: 추적 ID(key = 구간:번호)마다 프레임 순서로 묶는다. 5프레임(0.2초) 넘게 비거나 순간이동(허용 거리 초과)이면 끊는다.
  끊긴 묶음 안에서 위치를 가운데 이동평균(window 프레임)으로 평활한다. 0.2초 간격 걸음의 거리·속도를 잰다.
  36 km/h(10 m/s) 넘는 걸음은 버리고 센다. 최고 속도는 1초(걸음 5개) 평균의 최댓값이다.
- 보정 의심(sus=1) 프레임이 끝점인 걸음은 기본 집계(clean)에서 빼고, 포함 값(all)을 따로 낸다.
- 추적 ID가 끊기면 같은 선수라도 ID가 나뉜다. 결과는 선수 1명의 경기 전체가 아니라 '추적 ID 단위'다.
- 필터(작업 qitem-20261118063353, reviewer 확인 반영; 기준값은 dev 비보호 구간 분포로 정함):
  · 좌표 튐(jump): 걸음 사이에 기준 화면·골문 쪽 기준 프레임 전환(--map)이 있거나, 여러 선수가 한꺼번에 같은 쪽으로 밀린 프레임(공통 이동)이거나,
    0.2초 동안 5명 이상의 이동 중앙값이 15 km/h를 넘고 선수 사이 퍼짐이 작으면(공통 흐름 = 보정 흐름) 버린다.
    퍼짐 조건(2026-11-18, qitem-20261118103802): 퍼짐이 크면 여러 명이 제각각 달리는 장면(역습 등)이라 버리지 않는다.
  · 걸음마다 버림 사유를 남긴다(dropped: key → [[가운데 프레임, 사유, km/h]], 사유 over36·jump·idmix·boxdepth).
  · ID 섞임(idmix): 화면 줌을 뺀 상자 키가 0.2초에 30% 이상 바뀌면 버린다.
  · 설명 안 되는 상자 키(boxdepth): 줌·카메라 거리 변화로 설명되지 않는 상자 키 변화(25% 초과)면 버린다.
  · 먼 쪽·경기장 밖(far): 카메라에서 수평 거리가 FAR_M을 넘거나 경기장 밖(여유 5m)이면 속도 지표(평균·최고·스프린트·속도 구간)에서 뺀다.
    거리·시간에는 넣고 먼 쪽 몫(far_distance_m)을 따로 적는다(먼 걸음은 속도가 부풀어 거리도 과대 가능, 문서 19-2).
  · 최고 속도·스프린트는 앱에서 '참고(과대 가능)'로 표시한다."""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

FPS = 25
STEP = 5                 # 0.2초
MAX_GAP = 5              # 이보다 길게 비면 끊는다
MAX_MS = 10.0            # 36 km/h
ZONES = ((0, 7, 'walk'), (7, 14, 'jog'), (14, 20, 'high'), (20, 1e9, 'sprint'))   # km/h
SPRINT_KMH, SPRINT_MIN_STEPS = 20.0, 5     # 1초 이상 이어진 >20 km/h = 스프린트 1회
FAR_M = 30.0             # 카메라에서 수평 거리(m) 초과 = 먼 쪽(깊이 증폭). dev 분포: 평균 걸음 속도가 20m 안의 1.5배를 넘는 지점(문서 19-2)
OUT_MARGIN = 5.0         # 경기장 밖 판정 여유(m)
IDMIX, BOXDEPTH = 0.30, 0.25
DRIFT_KMH, DRIFT_MIN, DRIFT_REL = 15.0, 5, 0.4   # + 퍼짐(각 선수 벡터와 중앙값 거리의 중앙값) < 0.4 × 중앙값 크기일 때만: 모두가 똑같이 밀림 = 보정 흐름, 제각각 달림(역습)은 아님   # 공통 흐름: 0.2초 동안 5명 이상 이동 벡터 중앙값 > 15 km/h(모두가 같은 쪽으로 질주는 드묾 → 보정 흐름)
SHIFT_M, SHIFT_MIN = 0.35, 4   # 공통 이동: 한 프레임에 4명 이상, 이동 중앙값 > 0.35 m(= 31 km/h를 모두가 같은 쪽으로)


def load_tracks(field_dir, quarter, rng=None, meta=None):
    """key → [(frame, X, Y, sus)], 좌표 버전. meta(dict)를 주면 카메라·치수를 채운다."""
    tracks, version = {}, None
    for p in sorted(Path(field_dir).glob(f'field-q{quarter}-*.json')):
        d = json.loads(p.read_text(encoding='utf-8'))
        version = d.get('data_version')
        if meta is not None and not meta:
            meta.update({'camera': d.get('camera'), 'dims': d.get('dims_assumed')})
        for f in d['frames']:
            if rng and not rng[0] <= f['i'] < rng[1]:
                continue
            for o in f['o']:
                if o.get('k') == 'p':
                    tracks.setdefault(o['key'], []).append((f['i'], o['X'], o['Y'], f.get('sus', 0)))
    for v in tracks.values():
        v.sort()
    return tracks, version


def runs_of(pts):
    """끊김(빈 프레임 > MAX_GAP 또는 순간이동)으로 나눈 묶음 목록과 순간이동 횟수."""
    out, cur, tele = [], [], 0
    for p in pts:
        if cur:
            gap = p[0] - cur[-1][0]
            jump = math.hypot(p[1] - cur[-1][1], p[2] - cur[-1][2])
            if gap > MAX_GAP or jump > MAX_MS * gap / FPS + 2.0:
                tele += gap <= MAX_GAP
                out.append(cur); cur = []
        cur.append(p)
    if cur:
        out.append(cur)
    return out, tele


def smooth(run, window):
    """가운데 이동평균(창 = window 표본). 끝에서는 양쪽 표본 수를 같게 줄인 대칭 창을 쓴다(등속 움직임을 그대로 보존,
    한쪽으로 치우친 창은 짧은 묶음의 거리를 줄인다)."""
    h = window // 2; out = []
    for i, p in enumerate(run):
        k = min(h, i, len(run) - 1 - i); xs = run[i - k:i + k + 1]
        out.append((p[0], sum(q[1] for q in xs) / len(xs), sum(q[2] for q in xs) / len(xs), p[3]))
    return out


def steps_of(run):
    """0.2초 간격 걸음: (가운데 프레임, 거리 m, 시간 s, 속도 m/s, sus)."""
    out, j = [], 0
    for i in range(len(run)):
        if i < j:
            continue
        k = i + 1
        while k < len(run) and run[k][0] - run[i][0] < STEP:
            k += 1
        if k >= len(run) or run[k][0] - run[i][0] > STEP + 2:
            j = i + 1; continue
        dt = (run[k][0] - run[i][0]) / FPS; d = math.hypot(run[k][1] - run[i][1], run[k][2] - run[i][2])
        out.append(((run[i][0] + run[k][0]) // 2, d, dt, d / dt, run[i][3] or run[k][3], run[i][0], run[k][0],
                    (run[i][1] + run[k][1]) / 2, (run[i][2] + run[k][2]) / 2))
        j = k
    return out


def summarize(steps):
    """걸음 목록 → 거리·시간·평균·최고(1초 평균)·구간별 거리/시간·스프린트 횟수."""
    dist = sum(s[1] for s in steps); t = sum(s[2] for s in steps)
    best = 0.0
    for i in range(len(steps) - 4):
        w = steps[i:i + 5]
        if w[-1][0] - w[0][0] <= 5 * STEP + 2:
            best = max(best, sum(s[1] for s in w) / sum(s[2] for s in w))
    zones = {name: {'m': 0.0, 's': 0.0} for _, _, name in ZONES}
    for s in steps:
        kmh = s[3] * 3.6
        name = next(n for a, b, n in ZONES if a <= kmh < b)
        zones[name]['m'] += s[1]; zones[name]['s'] += s[2]
    sprints, streak = 0, 0
    for s in steps:
        streak = streak + 1 if s[3] * 3.6 > SPRINT_KMH else 0
        sprints += streak == SPRINT_MIN_STEPS
    return {'distance_m': round(dist, 1), 'time_s': round(t, 1), 'mean_kmh': round(dist / t * 3.6, 1) if t else None,
            'max_kmh_1s': round(best * 3.6, 1), 'sprints': sprints,
            'zones': {k: {'m': round(v['m'], 1), 's': round(v['s'], 1)} for k, v in zones.items()}}


def common_shift_frames(tracks):
    """여러 선수(SHIFT_MIN 이상)가 한 프레임 사이에 같은 쪽으로 크게 밀린 프레임(좌표 튐)."""
    by = {}
    for key, pts in tracks.items():
        for a, b in zip(pts, pts[1:]):
            if b[0] - a[0] == 1:
                by.setdefault(b[0], []).append((b[1] - a[1], b[2] - a[2]))
    out = set()
    for f, v in by.items():
        if len(v) >= SHIFT_MIN:
            mx = statistics.median(x for x, _ in v); my = statistics.median(y for _, y in v); mag = math.hypot(mx, my)
            if mag > SHIFT_M and statistics.median(math.hypot(x - mx, y - my) for x, y in v) < DRIFT_REL * mag:
                out.add(f)
    return out


def common_drift_frames(tracks, window=25):
    """평활 위치로 0.2초 이동 벡터를 만들고, 같은 프레임에 DRIFT_MIN명 이상의 이동 벡터 중앙값이 DRIFT_KMH를 넘으면 그 0.2초를 보정 흐름으로 본다."""
    by = {}
    for pts in tracks.values():
        for r in runs_of(pts)[0]:
            sm = {p[0]: (p[1], p[2]) for p in smooth(r, window)}
            for f, (x, y) in sm.items():
                q = sm.get(f + STEP)
                if q:
                    by.setdefault(f, []).append((q[0] - x, q[1] - y))
    out = set()
    lim = DRIFT_KMH / 3.6 * STEP / FPS
    for f, v in by.items():
        if len(v) >= DRIFT_MIN:
            mx = statistics.median(x for x, _ in v); my = statistics.median(y for _, y in v); mag = math.hypot(mx, my)
            if mag > lim and statistics.median(math.hypot(x - mx, y - my) for x, y in v) < DRIFT_REL * mag:
                out.update(range(f + 1, f + STEP + 1))
    return out


def step_flags(s, key, heights, zoom, jumps, cam, dims, far_m):
    """걸음 하나의 사유: 'jump' | 'idmix' | 'boxdepth' (버림) 또는 'far' (최고 속도·스프린트에서만 뺌) 또는 None."""
    f0, f1, xm, ym = s[5], s[6], s[7], s[8]
    if jumps and any(f in jumps for f in range(f0 + 1, f1 + 1)):
        return 'jump'
    h = heights.get(key) if heights else None
    if h and f0 in h and f1 in h and h[f0] > 0:
        rn = h[f1] / h[f0] / zoom.get((f0, f1), 1.0)
        if abs(rn - 1) >= IDMIX:
            return 'idmix'
        if cam:
            pts = {f: p for f, p in ((f0, h.get(('xy', f0))), (f1, h.get(('xy', f1)))) if p}
            if len(pts) == 2:
                d0 = math.dist((pts[f0][0], pts[f0][1], 0), (cam['X'], cam['Y'], cam['Z']))
                d1 = math.dist((pts[f1][0], pts[f1][1], 0), (cam['X'], cam['Y'], cam['Z']))
                if abs(math.log(rn / (d0 / d1))) > math.log(1 + BOXDEPTH):
                    return 'boxdepth'
    if cam and far_m and math.hypot(xm - cam['X'], ym - cam['Y']) > far_m:
        return 'far'
    if dims and (xm < -OUT_MARGIN or xm > dims['length'] + OUT_MARGIN or abs(ym) > dims['width'] / 2 + OUT_MARGIN):
        return 'far'
    return None


def zoom_ratios(heights, needed):
    """프레임 쌍 (f0, f1)마다 그 두 프레임에 모두 있는 다른 선수들의 상자 키 비 중앙값(화면 줌 변화). 3명 미만이면 없음(1로 봄)."""
    by_frame = {}
    for key, h in heights.items():
        for f, v in h.items():
            if not isinstance(f, tuple):
                by_frame.setdefault(f, {})[key] = v
    out = {}
    for f0, f1 in needed:
        a, b = by_frame.get(f0, {}), by_frame.get(f1, {})
        r = sorted(b[k] / a[k] for k in a.keys() & b.keys() if a[k] > 0)
        if len(r) >= 3:
            out[(f0, f1)] = r[len(r) // 2]
    return out


def compute(tracks, teams, window=25, heights=None, jumps=None, cam=None, dims=None, far_m=None):
    per, speed, stats = {}, {}, {'steps': 0, 'filtered': 0, 'teleport_breaks': 0, 'sus_steps': 0,
                                 'dropped': {'jump': 0, 'idmix': 0, 'boxdepth': 0}, 'far_steps': 0}
    by_team, dropped = {}, {}
    if heights:   # 상자 키 표본에 관측 위치(원 좌표)를 붙여 둔다(깊이 비 계산용)
        for key, pts in tracks.items():
            h = heights.get(key)
            if h:
                for f, x, y, _ in pts:
                    h[('xy', f)] = (x, y)
    raw = {}
    for key, pts in tracks.items():
        runs, tele = runs_of(pts); stats['teleport_breaks'] += tele
        raw[key] = [s for r in runs for s in steps_of(smooth(r, window))]
    zoom = zoom_ratios(heights, {(s[5], s[6]) for v in raw.values() for s in v}) if heights else {}
    for key, steps in raw.items():
        acc, peak = [], []
        bt = by_team.setdefault(teams.get(key, 'unknown'), {'steps': 0, 'filtered': 0, 'dropped': 0, 'far': 0})
        for s in steps:
            stats['steps'] += 1
            if s[3] > MAX_MS:
                stats['filtered'] += 1; bt['filtered'] += 1
                dropped.setdefault(key, []).append([s[0], 'over36', round(s[3] * 3.6, 1)])
                continue
            why = step_flags(s, key, heights, zoom, jumps, cam, dims, far_m)
            if why in ('jump', 'idmix', 'boxdepth'):
                stats['dropped'][why] += 1; bt['dropped'] += 1
                dropped.setdefault(key, []).append([s[0], why, round(s[3] * 3.6, 1)])
                continue
            bt['steps'] += 1
            stats['sus_steps'] += bool(s[4]); acc.append(s)
            if why == 'far':
                stats['far_steps'] += 1; bt['far'] += 1
            else:
                peak.append(s)
        if not acc:
            continue
        clean = [s for s in acc if not s[4]]
        cp = [s for s in peak if not s[4]]
        sc, sa = summarize(clean), summarize(acc)
        for sm, pk, al in ((sc, cp, clean), (sa, peak, acc)):   # 속도 지표: 먼 쪽·경기장 밖 걸음 제외, 거리·시간은 전체
            q = summarize(pk) if pk else None
            sm['mean_kmh'] = q['mean_kmh'] if q else None
            sm['max_kmh_1s'], sm['sprints'] = (q['max_kmh_1s'], q['sprints']) if q else (0.0, 0)
            sm['zones'] = q['zones'] if q else {k: {'m': 0.0, 's': 0.0} for _, _, k in ZONES}
            sm['far_distance_m'] = round(sum(x[1] for x in al) - sum(x[1] for x in pk), 1)
        per[key] = {'team': teams.get(key, 'unknown'), 'first_frame': tracks[key][0][0], 'last_frame': tracks[key][-1][0], 'clean': sc, 'all': sa}
        far_set = {id(s) for s in acc} - {id(s) for s in peak}
        speed[key] = [[s[0], round(s[3] * 3.6, 1), 1 if s[4] else 0, 1 if id(s) in far_set else 0] for s in acc]
    totals = {}
    for key, v in per.items():
        for mode in ('clean', 'all'):
            t = totals.setdefault(v['team'], {}).setdefault(mode, {'ids': 0, 'distance_m': 0.0, 'time_s': 0.0, 'far_distance_m': 0.0, 'near_time_s': 0.0})
            t['ids'] += 1; t['distance_m'] += v[mode]['distance_m']; t['time_s'] += v[mode]['time_s']; t['far_distance_m'] += v[mode]['far_distance_m']
            t['near_time_s'] += sum(z['s'] for z in v[mode]['zones'].values())
    for t in totals.values():
        for m in t.values():
            near_m = m['distance_m'] - m['far_distance_m']
            m['near_mean_kmh'] = round(near_m / m['near_time_s'] * 3.6, 1) if m['near_time_s'] else None
            for k in ('distance_m', 'time_s', 'far_distance_m', 'near_time_s'):
                m[k] = round(m[k], 1)
    for v in by_team.values():
        n = v['steps'] + v['filtered'] + v['dropped']
        v['filtered_pct'] = round(100 * (v['filtered'] + v['dropped']) / n, 2) if n else None
        v['far_pct'] = round(100 * v['far'] / v['steps'], 2) if v['steps'] else None
    n = stats['steps']
    stats['filtered_pct'] = round(100 * (stats['filtered'] + sum(stats['dropped'].values())) / n, 2) if n else None
    stats['far_pct'] = round(100 * stats['far_steps'] / n, 2) if n else None
    stats['reason_pct'] = {k: round(100 * v / n, 2) for k, v in {'over36': stats['filtered'], **stats['dropped']}.items()} if n else {}
    compute.dropped = dropped   # 걸음별 버림 사유(main이 결과에 넣는다; 반환 형식은 그대로)
    return per, speed, totals, stats, by_team


def box_heights(quarter):
    """key(구간:번호) → {frame: 상자 키 px}. team_colors.replay(기본 추적기, 경기장 좌표와 같은 키)를 쓴다."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from analysis.team_colors import replay
    tracks, _, _, _ = replay(quarter)
    return {f'{seg}:{tid}': {fi: b[3] - b[1] for fi, b, _ in dets} for (seg, tid), dets in tracks.items()}


def map_transitions(map_path):
    """기준 화면 번호나 골문 쪽 기준 프레임 사용 여부가 바뀐 프레임(그 프레임과 앞 프레임 사이에서 좌표가 튈 수 있음)."""
    fr = json.loads(Path(map_path).read_text(encoding='utf-8'))['frames']
    keys = sorted(fr, key=int); out = set()
    for a, b in zip(keys, keys[1:]):
        fa, fb = fr[a], fr[b]
        if fa.get('a') != fb.get('a') or ('kf' in (fa.get('how') or '')) != ('kf' in (fb.get('how') or '')) or (fb.get('how') == 'reloc'):
            out.add(int(b))
    return out


def team_map(teams_dir, quarter):
    p = Path(teams_dir) / f'teams-q{quarter}.json'
    if not p.exists():
        return {}
    return {k: v.get('team') or 'unknown' for k, v in json.loads(p.read_text(encoding='utf-8'))['teams'].items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--field', default='app/auto-v5'); ap.add_argument('--teams', default='app/auto')
    ap.add_argument('--quarter', type=int, required=True); ap.add_argument('--out')
    ap.add_argument('--window', type=int, default=25, help='평활 창(프레임, 25 = 1초; dev 1Q 900–960초에서 정함)')
    ap.add_argument('--range', default='', help='프레임 범위 a:b(창 정하기용, 보호 구간 금지)')
    ap.add_argument('--map', help='좌표 대응 파일(기준 화면 전환 프레임, 예: analysis/work/field/map-q1-v2.json = v5.1)')
    ap.add_argument('--no-filters', action='store_true', help='필터 끔(이전 결과 재현용)')
    ap.add_argument('--far-m', type=float, default=FAR_M)
    a = ap.parse_args()
    rng = tuple(int(v) for v in a.range.split(':')) if a.range else None
    if rng and any(rng[0] < b and rng[1] > c for c, b in ((7500, 7750), (15000, 15250))):
        raise SystemExit('보호 구간(300–310·600–610초)은 창 정하기에 쓰지 않는다')
    meta = {}
    tracks, version = load_tracks(a.field, a.quarter, rng, meta)
    kw = {}
    if not a.no_filters:
        jumps = common_shift_frames(tracks) | common_drift_frames(tracks, a.window) | (map_transitions(a.map) if a.map else set())
        kw = {'heights': box_heights(a.quarter), 'jumps': jumps, 'cam': meta.get('camera'), 'dims': meta.get('dims'), 'far_m': a.far_m}
    per, speed, totals, stats, by_team = compute(tracks, team_map(a.teams, a.quarter), a.window, **kw)
    if kw:
        stats['jump_frames'] = len(kw['jumps'])
    doc = {'schema': 'lollolfc-speed/1', 'quarter': a.quarter, 'source_data_version': version, 'window_frames': a.window,
           'label': 'APPROXIMATE automatic estimate per TRACK ID (not per player; IDs split when tracking breaks); observed frames only (interpolated positions are not in the field data); not human judgment',
           'method': f'moving-average {a.window} frames, 0.2 s steps, steps > 36 km/h dropped, max speed = best 1 s mean, sprint = >20 km/h for >= 1 s; clean = excluding calibration-suspect frames',
           'filters': 'none' if a.no_filters else (f'dropped: coordinate jumps (anchor/goal-side keyframe switch{" from " + Path(a.map).name if a.map else ""}, common shift > {SHIFT_M} m of >= {SHIFT_MIN} players in one frame, '
                                                   f'common drift: median 0.2 s motion of >= {DRIFT_MIN} players > {DRIFT_KMH:g} km/h), '
                                                   f'box height change >= {IDMIX:.0%} after zoom (id mix/occlusion), box height change unexplained by zoom and camera distance > {BOXDEPTH:.0%}; '
                                                   f'speed metrics (mean, max, sprints, zones) exclude far steps (> {a.far_m:g} m from camera horizontally) and steps outside the pitch (+{OUT_MARGIN:g} m); distance/time keep them (far_distance_m)'),
           'max_note': 'reference only (may be overestimated) until the filters are confirmed by review',
           'speed_row': '[frame, km/h, calibration-suspect, far]',
           'zones_kmh': {n: [lo, None if hi > 1e8 else hi] for lo, hi, n in ZONES},
           'stats': stats, 'filtered_by_team': by_team, 'team_totals': totals, 'ids': per, 'speed': speed,
           'dropped': getattr(compute, 'dropped', {}), 'dropped_row': '[middle frame, reason (over36|jump|idmix|boxdepth), km/h]'}
    if a.out:
        Path(a.out).write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(json.dumps({'quarter': a.quarter, 'version': version, 'ids': len(per), 'stats': stats, 'team_totals': totals,
                      'filtered_by_team': by_team}, ensure_ascii=False))


if __name__ == '__main__':
    main()
