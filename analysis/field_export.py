"""경기장 좌표 작전판 실험 자료(auto-board-v5-field) 내보내기 — 작업 qitem-20261117150642-0e27f12a6ee05c30.

입력: 공동 맞춤 결과(기준 카메라·추정 치수), 프레임 → 기준 화면 호모그래피 누적, 1초 단위 흰 선 지표(보정 의심 표시).
선수 점 = 박스 하단 중앙(근사, 발 접점 아님)을 '현재 화면 → 기준 화면 → 지면'으로 역투영. 공 = B2 선택 중심을 지면으로(높이 무시, 공중이면 틀림).
좌표는 미터, **가정 치수 기준**(실제 치수 모름). 기존 app/auto/* 는 바꾸지 않고 app/auto-v5/ 에 따로 쓴다. 표준 라이브러리만 쓴다.
사용: python3 analysis/field_export.py --fit analysis/work/field/fit-J.json --homog analysis/work/field/H-150-260.json --series analysis/work/field/val-J.json --out app/auto-v5
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.board_export import load_chunks  # noqa: E402
from analysis.field_ptz import CX, CY, W as IW, H as IH, backproject, view_polygon  # noqa: E402
from analysis import team_colors as TC  # noqa: E402
from analysis.team_colors import replay  # noqa: E402

SCHEMA = 'lollolfc-auto-board-field/1'
DROP_PX = 40.0          # 1초 흰 선 지표가 이보다 크면 그 초는 내보내지 않는다(틀린 위치를 흐리게라도 보이지 않게)
FAR_PULL_OVER = 2.0   # 먼 터치라인 밖 이 거리(m)를 넘으면 깊이 보정
SUSPECT_PX = 12.0        # 1초 흰 선 지표 중앙값이 이보다 크거나 측정 불가면 '보정 의심'
MAX_DIST = 90.0
PROTECTED = ((7500, 7750), (15000, 15250))


def apply(H, p):
    x = H[0][0] * p[0] + H[0][1] * p[1] + H[0][2]
    y = H[1][0] * p[0] + H[1][1] * p[1] + H[1][2]
    w = H[2][0] * p[0] + H[2][1] * p[1] + H[2][2]
    return (x / w, y / w)


def ground(cam, H, p):
    if 'Hg' in cam:   # 사용자 재보정: 화면 → 지면 호모그래피(analysis/field_recalib.py)
        g = apply(cam['Hg'], apply(H, p))
        return g if abs(g[0]) < 150 and abs(g[1]) < 100 else None
    g = backproject(cam, apply(H, p))
    if g is None or ((g[0] - cam['C'][0]) ** 2 + (g[1] - cam['C'][1]) ** 2) ** .5 > MAX_DIST:
        return None
    return g


def view_of(cam, H, n=6):
    """현재 화면 테두리 → 기준 화면 → 지면. 지평선 너머는 view_polygon과 같이 먼 거리에서 자른다."""
    import math
    from analysis.field_ptz import axes, undistort
    pts = []
    border = ([(IW * k / n, IH) for k in range(n + 1)] + [(IW, IH - IH * k / n) for k in range(1, n + 1)]
              + [(IW - IW * k / n, 0) for k in range(1, n + 1)] + [(0, IH * k / n) for k in range(1, n)])
    if 'Hg' in cam:
        out = []
        for p in border:
            g = apply(cam['Hg'], apply(H, p)) if p[1] > IH * 0.3 else None
            if g is not None and abs(g[0]) < 150 and abs(g[1]) < 100:
                out.append([round(g[0], 1), round(g[1], 1)])
        return out or None
    for p in border:
        q = apply(H, p)
        g = backproject(cam, q)
        if g is None or math.hypot(g[0] - cam['C'][0], g[1] - cam['C'][1]) > MAX_DIST:
            xc, yc, zc = axes(cam['pan'], cam['tilt'], cam['roll'])
            a, b = undistort(cam, q)
            ray = [zc[k] + a * xc[k] + b * yc[k] for k in range(2)]
            r = math.hypot(*ray) or 1e-9
            g = (cam['C'][0] + MAX_DIST * ray[0] / r, cam['C'][1] + MAX_DIST * ray[1] / r)
        pts.append([round(g[0], 1), round(g[1], 1)])
    return pts


def export(fit_p, homog_p, series_p, out_dir, quarter=1):
    fit = json.loads(Path(fit_p).read_text(encoding='utf-8'))
    hd = json.loads(Path(homog_p).read_text(encoding='utf-8'))
    series = json.loads(Path(series_p).read_text(encoding='utf-8'))['series']
    ref = str(hd['ref'])
    cam = fit['cams'][ref]
    Hs = {int(k): v for k, v in hd['H_to_ref'].items()}
    lo, hi = min(Hs), max(Hs)
    suspect_sec = {int(s['sec']) for s in series if s['median_px'] is None or s['median_px'] > SUSPECT_PX}
    tracks, _, _, _ = replay(quarter)
    per = {}
    for (seg, tid), dets in tracks.items():
        for fi, b, s in dets:
            if lo <= fi <= hi:
                g = ground(cam, Hs[fi], ((b[0] + b[2]) / 2, b[3]))
                if g:
                    per.setdefault(fi, []).append({'k': 'p', 'key': f'{seg}:{tid}', 'id': tid, 'X': round(g[0], 2), 'Y': round(g[1], 2), 's': round(s, 3)})
    for f in load_chunks(ROOT / f'analysis/work/full/q{quarter}/ball'):
        fi = f['index']
        if lo <= fi <= hi:
            sel = f['modes']['sq420']['ball_selected']
            if sel is not None:
                b = f['modes']['sq420']['candidates'][sel]['bbox_px']
                g = ground(cam, Hs[fi], ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
                if g:
                    per.setdefault(fi, []).append({'k': 'b', 'X': round(g[0], 2), 'Y': round(g[1], 2)})
    frames = []
    for fi in range(lo, hi + 1):
        if any(a <= fi < b for a, b in PROTECTED):
            continue
        frames.append({'i': fi, 'sus': 1 if int(fi / 25) in suspect_sec else 0, 'v': view_of(cam, Hs[fi]), 'o': per.get(fi, [])})
    L = fit['half_len']
    W = round(2 * (cam['C'][1] + 1.0), 1)
    d = {'goal_line_to_halfway': round(L, 2), 'length': round(2 * L, 1), 'width': W,
         'box_depth': round(16.5 * fit['box_scale'], 2), 'box_width': round(40.32 * fit.get('box_w_scale', 1.0), 2),
         'goal_area_depth': round(5.5 * fit['box_scale'], 2), 'goal_area_width': round(18.32 * fit.get('box_w_scale', 1.0), 2),
         'spot': round(11.0 * fit['box_scale'], 2), 'arc_r': round(9.15 * fit['box_scale'], 2), 'circle_r': round(fit['circle_r'], 2), 'goal_width': round(2 * fit['goal_half_w'], 2)}
    doc = {'schema': SCHEMA, 'data_version': 'auto-board-v5-field-spike', 'quarter': quarter, 'start_frame': lo, 'end_frame': hi,
           'generated': time.strftime('%Y-%m-%d'),
           'label': 'EXPERIMENT: pitch coordinates (meters) under ASSUMED dimensions; dev metric only, not human judgment',
           'coordinate': 'origin = center of the goal on the goal line of the goal at the right in 1Q 179s; X = toward the field (halfway at goal_line_to_halfway), Y = toward the camera side touchline',
           'person_point': 'bbox bottom-center back-projected to the ground (approximation, not footpoint)', 'far_depth': 'adj=far_depth: player point more than 2 m beyond the far touchline was pulled along the camera ray to 0.5 m inside it (depth error near the horizon); raw = original', 
           'ball_point': 'B2t (2nd version) selected ball center back-projected to the ground (wrong if the ball is in the air); conf obs = score >= 0.3, low = low-score candidate',
           'dims_assumed': d, 'dims_note': 'goal width fixed at 7.32 m (scale); box depth/width, circle radius and goal-line-to-halfway estimated by joint fit; width = 2 x (camera Y + 1 m) assumption',
           'camera': {'X': round(cam['C'][0], 2), 'Y': round(cam['C'][1], 2), 'Z': round(cam['C'][2], 2), 'note': 'estimated fixed camera position'},
           'error_note': 'independent validation median about 0.8 m (frames not used in fitting); goal line far side 2-5 m; see docs/live-board-overlay.md section 17-3',
           'suspect': f'sus=1: 1-second white-line residual median > {SUSPECT_PX:g}px or not measurable (calibration doubtful)',
           'teams_key': 'key = coord_seg:id of auto-board-v4 baseline tracker (same as app/auto/teams-qN.json)',
           'frames': frames}
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    name = f'field-q{quarter}-{lo:06d}-{hi:06d}.json'
    (out / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    (out / 'index.json').write_text(json.dumps({'schema': 'lollolfc-auto-board-field-index/1', 'clips': [{'quarter': quarter, 'file': name, 'start_frame': lo, 'end_frame': hi}]}, ensure_ascii=False, indent=1), encoding='utf-8')
    n = sum(len(f['o']) for f in frames)
    print({'file': name, 'frames': len(frames), 'objects': n, 'suspect_frames': sum(f['sus'] for f in frames), 'bytes': (out / name).stat().st_size, 'dims': d})


def ball_picks(quarter):
    """공 표본 프레임 → (bbox, conf). analysis/board_export.py의 B2t 2판과 같은 선택(구조 규칙·픽셀 특징·골대 거리 파일이 있으면 사용).
    TC.MATCH(#64 다른 경기)면 그 경기 검출을 읽고, 원스FC 경기장 대응·특징 파일은 쓰지 않는다(board_export match와 같음)."""
    from analysis import board_export as BE
    d = TC.full_dir(quarter)
    frames = load_chunks(d / 'persons')
    motions = {f['index']: {**f['motion'], 'histL1': f['motion'].get('histL1', 0)} for f in frames if f.get('motion')}
    ball_frames = load_chunks(d / 'ball')
    tag = f'{TC.MATCH}-q{quarter}' if TC.MATCH else f'q{quarter}'
    fp, gp = ROOT / f'analysis/work/board/ballfeat-{tag}.json', ROOT / f'analysis/work/board/goaldist-{tag}.json'
    feats = json.loads(fp.read_text(encoding='utf-8')) if fp.exists() else None
    goal = json.loads(gp.read_text(encoding='utf-8')) if gp.exists() else None
    map_p = None if TC.MATCH else ROOT / f'analysis/work/field/map-q{quarter}-v2.json'
    sel, cands_of = BE.b2t_full(frames, ball_frames, motions, map_p, ROOT / 'analysis/work/field/fit-J.json', {}, feats, goal)
    out = {}
    for i, v in sel.items():
        if v['source'] in ('B2_score', 'track_lowscore_candidate'):
            out[i] = (cands_of(i)[v['candidate_index']]['bbox_px'], 'obs' if v['source'] == 'B2_score' else 'low')
    return out


WIDTH_REF_OUT, WIDTH_SEC_OUT, WIDTH_MARGIN = 0.10, 0.20, 2.0


def width_gate(fr, per, length, width, manual=frozenset()):
    """폭 지표(2026-11-18, qitem-20261118155217): 기준 화면(맵의 a: 앵커 또는 골문 쪽 기준 프레임)마다,
    그 기준 화면을 쓰는 프레임의 선수 점(먼 쪽 보정 전 원래 위치) 중 경기장 밖(+2m) 비율이 10%를 넘으면 그 기준 화면 전체를,
    그리고 1초 안 선수 점의 20% 이상이 경기장 밖이면 그 초를 '위치 없음'으로 둔다(폭이 무너진 대응을 보여 주지 않으려고).
    반환: (뺄 프레임 집합, 설명)"""
    hw = width / 2
    out = lambda o: (lambda X, Y: X < -WIDTH_MARGIN or X > length + WIDTH_MARGIN or abs(Y) > hw + WIDTH_MARGIN)(*(o.get('raw') or (o['X'], o['Y'])))
    ref, sec = {}, {}
    for fi, r in fr.items():
        ps = [o for o in per.get(fi, []) if o['k'] == 'p']
        if not ps:
            continue
        k = sum(out(o) for o in ps)
        a = ref.setdefault(r['a'], [0, 0]); a[0] += k; a[1] += len(ps)
        b = sec.setdefault(fi // 25, [0, 0]); b[0] += k; b[1] += len(ps)
    bad_ref = {a for a, (k, n) in ref.items() if n >= 50 and k / n > WIDTH_REF_OUT and a not in manual}   # dev 수동 표시로 폭 근거를 확인한 기준 화면은 기준 화면 단위로 막지 않음(초 단위는 그대로)
    bad_sec = {s for s, (k, n) in sec.items() if n >= 10 and k / n >= WIDTH_SEC_OUT}
    drop = {fi for fi, r in fr.items() if r['a'] in bad_ref or fi // 25 in bad_sec}
    info = {'bad_refs': {str(a): round(ref[a][0] / ref[a][1], 3) for a in sorted(bad_ref)}, 'bad_seconds': len(bad_sec), 'frames_dropped': len(drop)}
    return drop, info


def export_map(fit_p, map_p, series_p, out_dir, quarter=1, suspect_ranges=(), note='', extra_suspect=None, width=None, dims_label=None, data_version='auto-board-v5.1-field', y_shift=0.0, touch_obs=None, goal_depth_gate=False, goal_res=None):
    """1Q 전체: 프레임마다 (기준 화면 카메라, 현재 → 기준 화면 T). 보정 의심 = 1초 흰 선 지표 > SUSPECT_PX·측정 불가 + 검증 미달 구간."""
    fit = json.loads(Path(fit_p).read_text(encoding='utf-8'))
    mp = json.loads(Path(map_p).read_text(encoding='utf-8'))
    series = json.loads(Path(series_p).read_text(encoding='utf-8'))['series']
    # y_shift: 판 좌표 = 맞춤 좌표 + (0, y_shift). 경기장 폭 중심이 골문 중심선과 어긋날 때(영상의 카메라 쪽 터치라인 위치 근거) 판의 터치라인을 ±폭/2에 맞춘다.
    # touch_obs(3라운드, 2026-11-19): 흰 선 기준 폭 정규화(구간별 선형, 좌우 대칭). 박스 폭 안(|Y| ≤ 박스 반폭)은 그대로(서클·박스·골 에어리어가 판의 같은 선에 놓임),
    # 박스 옆선 ~ 관측 터치라인(맞춤 ±touch_obs)은 판의 박스 옆선 ~ 판 터치라인(±폭/2)으로 늘리고, 터치라인 밖은 기울기 1로 잇는다. 판 Y = 이 값 + y_shift.
    _bw = 20.16 * fit.get('box_w_scale', 1.0)
    def by(y):
        if not touch_obs or not width:
            return y + y_shift
        a, sg, hw_ = abs(y), (1 if y >= 0 else -1), width / 2
        if a <= _bw:
            m = a
        elif a <= touch_obs:
            m = _bw + (a - _bw) * (hw_ - _bw) / (touch_obs - _bw)
        else:
            m = hw_ + (a - touch_obs)
        return sg * m + y_shift
    gsh = lambda c, T, pt: (lambda g: None if g is None else (g[0], by(g[1])))(ground(c, T, pt))
    anc = {int(k): (v['cam'] if 'cam' in v else {'Hg': v['Hg']}) for k, v in mp['anchors'].items()}
    fr = {int(k): v for k, v in mp['frames'].items() if v.get('a') is not None}
    lo, hi = min(fr), max(fr)
    far_pull = None
    if width:   # 먼 쪽 깊이 보정(2026-11-18, qitem-20261118124139): 먼 터치라인보다 2m 넘게 나간 선수 점을 카메라 광선을 따라(방향 유지) 터치라인 안 0.5m로 당기고 표시한다.
        C0 = list(fit['cams'][next(iter(fit['cams']))]['C']); C0[1] = by(C0[1]); hw = width / 2

        def far_pull(o):
            if o['Y'] < -hw - FAR_PULL_OVER and o['Y'] < C0[1]:
                t = (-hw + 0.5 - C0[1]) / (o['Y'] - C0[1])
                o['raw'] = [o['X'], o['Y']]; o['X'] = round(C0[0] + (o['X'] - C0[0]) * t, 2); o['Y'] = round(-hw + 0.5, 2); o['adj'] = 'far_depth'
    suspect_sec = {s['sec'] for s in series if s['median_px'] is None or s['median_px'] > SUSPECT_PX}
    if extra_suspect:   # 골문이 보이는 초(독립 확인에서 골문 쪽 오차가 큼, 2026-11-18)
        suspect_sec |= {int(k) for k, v in json.loads(Path(extra_suspect).read_text()).items() if v}
    drop_sec = {s['sec'] for s in series if s['median_px'] is not None and s['median_px'] > DROP_PX}
    fr = {k: v for k, v in fr.items() if k // 25 not in drop_sec}
    # 흰 선으로 확인되지 않은 기준 화면(다시 맞춤 뒤 흰 선 잔차 ≥10px 또는 맞은 점 <150)만 쓰는 프레임은 '위치 없음'(2026-11-18, 정확도 우선: 근사로 채우지 않음)
    bad_anchor = {int(k) for k, v in mp['anchors'].items() if k != '0' and 'v53_refit' in v and (v['v53_refit'].get('after_px', 99) >= 10 or v['v53_refit'].get('n', 0) < 150)}
    n0 = len(fr)
    hard_bad = {int(k) for k, v in mp['anchors'].items() if v.get('r4_unverified')}   # 4라운드: dev가 '확인 못 함'으로 표시한 기준 화면은 kf여도 제외
    fr = {k: v for k, v in fr.items() if not ((v['a'] in bad_anchor and 'kf' not in (v.get('how') or '')) or v['a'] in hard_bad)}
    unverified_frames = n0 - len(fr)
    tracks, _, _, _ = replay(quarter)
    per = {}
    for (seg, tid), dets in tracks.items():
        for fi, b, sc in dets:
            r = fr.get(fi)
            if r:
                g = gsh(anc[r['a']], r['T'], ((b[0] + b[2]) / 2, b[3]))
                if g:
                    o = {'k': 'p', 'key': f'{seg}:{tid}', 'id': tid, 'X': round(g[0], 2), 'Y': round(g[1], 2), 's': round(sc, 3)}
                    if far_pull is not None:
                        far_pull(o)
                    per.setdefault(fi, []).append(o)
    for i, (b, conf) in ball_picks(quarter).items():   # 공: B2t 2판(앱 기본, 2026-11-18 PM 결정) — 관측(obs)·낮은 신뢰(low). 보간은 넣지 않음
        r = fr.get(i)
        if r:
            g = gsh(anc[r['a']], r['T'], ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
            if g:
                per.setdefault(i, []).append({'k': 'b', 'X': round(g[0], 2), 'Y': round(g[1], 2), 'conf': conf})
    manual = {int(k) for k, v in mp['anchors'].items() if 'v54_manual' in v}
    width_drop, width_info = width_gate(fr, per, 2 * fit['half_len'], width, manual) if width else (set(), {})
    goal_drop = set(); goal_hidden = {}
    if goal_depth_gate:   # 5라운드 c(2026-11-19, reviewer 5라운드): 골라인 뒤 5 m를 넘은 선수 점만 숨기고(프레임에 gh = 숨긴 수), 초 전체 '위치 없음'은
        # (1) 그 초 선수 점의 30% 이상이 골 뒤이거나 (2) 골 뒤 점 3개 이상 + 길이 척도 확인 불가·어긋남(1초 흰 선 지표 없음/>15 px 또는 골문 쪽 잔차 >15 px)일 때만
        gl = 2 * fit['half_len']; per_sec = {}
        gres = {}
        if goal_res:
            for x in json.loads(Path(goal_res).read_text(encoding='utf-8'))['series']:
                gres[x['sec']] = max([v for k, v in x.items() if k != 'sec' and v is not None] or [0])
        wl = {x['sec']: x.get('median_px') for x in series}
        behind = lambda o: (lambda X: X < -5 or X > gl + 5)((o.get('raw') or [o['X']])[0])
        for fi, os_ in per.items():
            for o in os_:
                if o['k'] == 'p':
                    c = per_sec.setdefault(fi // 25, [0, 0, set()]); c[0] += 1
                    if behind(o): c[1] += 1; c[2].add(o['key'])
        # v5.5d(2026-11-20, reviewer 6라운드): (b)의 '3개 이상'은 점 수가 아니라 서로 다른 선수(추적 key) 3명 이상. 골키퍼 1명이 3프레임 찍혀도 지우지 않는다.
        for sec, (n, b, keys) in per_sec.items():
            m = wl.get(sec)
            if b >= 0.3 * n or (len(keys) >= 3 and (m is None or m > 15 or gres.get(sec, 0) > 15)):
                goal_drop.add(sec)
        for fi in list(per):
            if fi // 25 in goal_drop: continue
            keep = [o for o in per[fi] if not (o['k'] == 'p' and behind(o))]
            if len(keep) != len(per[fi]):
                goal_hidden[fi] = len(per[fi]) - len(keep); per[fi] = keep
        width_info = {**width_info, 'goal_depth_seconds': len(goal_drop), 'goal_hidden_points': sum(goal_hidden.values())}   # goal_depth_seconds는 다른 이유로 이미 빠진 초도 포함
    frames = []; goal_only = set()   # 골 검사가 아니었으면 내보냈을 프레임이 있는 초(앱의 제외 이유 문구용)
    for fi in range(lo, hi + 1):
        r = fr.get(fi)
        if r is None or any(a <= fi < b for a, b in PROTECTED) or fi in width_drop:
            continue
        if fi // 25 in goal_drop:
            goal_only.add(fi // 25); continue
        sus = 1 if (fi // 25 in suspect_sec or any(a <= fi <= b for a, b in suspect_ranges)) else 0
        vv = view_of(anc[r['a']], r['T'], n=4)
        frames.append({'i': fi, 'sus': sus, 'v': [[x, round(by(y), 1)] for x, y in vv] if vv else vv, 'o': per.get(fi, []), **({'gh': goal_hidden[fi]} if fi in goal_hidden else {})})
    cam0 = anc[0]
    L = fit['half_len']; W = round(width, 1) if width else round(2 * (cam0['C'][1] + 1.0), 1)
    d = {'goal_line_to_halfway': round(L, 2), 'length': round(2 * L, 1), 'width': W,
         'box_depth': round(16.5 * fit['box_scale'], 2), 'box_width': round(40.32 * fit.get('box_w_scale', 1.0), 2),
         'goal_area_depth': round(5.5 * fit['box_scale'], 2), 'goal_area_width': round(18.32 * fit.get('box_w_scale', 1.0), 2),
         'spot': round(11.0 * fit['box_scale'], 2), 'arc_r': round(9.15 * fit['box_scale'], 2), 'circle_r': round(fit['circle_r'], 2), 'goal_width': round(2 * fit['goal_half_w'], 2)}
    doc = {'schema': SCHEMA, 'data_version': data_version, 'quarter': quarter, 'start_frame': lo, 'end_frame': hi, 'generated': time.strftime('%Y-%m-%d'),
           'label': 'EXPERIMENT: pitch coordinates (meters) under ASSUMED dimensions; dev metric only, not human judgment',
           'coordinate': 'origin = center of the goal on the goal line of the goal at the right in 1Q 179s; X = toward the field, Y = toward the camera side touchline',
           'person_point': 'bbox bottom-center back-projected to the ground (approximation, not footpoint)',
           'ball_point': 'B2t (2nd version) selected ball center back-projected to the ground (wrong if the ball is in the air); conf obs = score >= 0.3, low = low-score candidate',
           'dims_assumed': d, **({'dims_label_ko': dims_label} if dims_label else {}), 'camera': {'X': round(cam0['C'][0], 2), 'Y': round(by(cam0['C'][1]), 2), 'Z': round(cam0['C'][2], 2)}, 'y_shift': y_shift, **({'y_map': {'kind': 'white-line piecewise', 'box_half': round(_bw, 2), 'touch_obs': touch_obs, 'touch_board': width / 2}} if touch_obs and width else {}),
           'error_note': note, 'suspect': f'sus=1: 1-second white-line residual > {SUSPECT_PX:g}px or unmeasurable, or a segment whose independent check exceeded about 1 m / was not checked, or a goal is in view (goal side can be off by several meters)',
           'dropped_note': f'seconds with white-line residual > {DROP_PX:g}px are not exported (calibration failed; the app falls back to the screen view)',
           'protected': [[7500, 7749], [15000, 15249]], 'frames': frames}
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    for old in out.glob(f'field-q{quarter}-*.json'):
        old.unlink()                     # 이 쿼터의 이전 v5 파일만 정리(app/auto-v5 안)
    clips, total = [], 0
    for fs in range(lo - lo % 1500, hi + 1, 1500):
        part = [f for f in frames if fs <= f['i'] < fs + 1500]
        if not part:
            continue
        name = f'field-q{quarter}-{fs:06d}.json'
        (out / name).write_text(json.dumps({**doc, 'start_frame': part[0]['i'], 'end_frame': part[-1]['i'], 'frames': part}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        size = (out / name).stat().st_size; total += size
        clips.append({'quarter': quarter, 'file': name, 'start_frame': part[0]['i'], 'end_frame': part[-1]['i'], 'bytes': size})
    ix_p = out / 'index.json'
    old = json.loads(ix_p.read_text(encoding='utf-8')) if ix_p.exists() else {}
    ranges = {str(k): v for k, v in (old.get('ranges') or ({str(old['quarter']): {'start_frame': old['start_frame'], 'end_frame': old['end_frame']}} if old.get('quarter') else {})).items()}
    ranges[str(quarter)] = {'start_frame': lo, 'end_frame': hi, 'note': note, **({'goal_excluded_sec': sorted(goal_only)} if goal_depth_gate else {})}
    keep = [c for c in old.get('clips', []) if c.get('quarter') != quarter]
    ix_p.write_text(json.dumps({'schema': 'lollolfc-auto-board-field-index/3', 'ranges': ranges, 'protected': doc['protected'],
                                'clips': sorted(keep + clips, key=lambda c: (c['quarter'], c['start_frame']))}, ensure_ascii=False, indent=1), encoding='utf-8')
    print({'dropped_seconds': len(drop_sec), 'unverified_anchor_frames': unverified_frames, 'width_gate': width_info, 'goal_only_seconds': len(goal_only), 'files': len(clips), 'frames': len(frames), 'objects': sum(len(f['o']) for f in frames), 'suspect_frames': sum(f['sus'] for f in frames), 'bytes': total})


def camera_foot(Hg):
    """화면 세로선(x=200, x=1080)의 지면 상(직선) 두 개의 교점 ≈ 카메라 바로 아래 지점(기울기 없는 카메라 근사). 작전판 그림용."""
    def line(x):
        a, b = apply(Hg, (x, IH * 0.6)), apply(Hg, (x, IH))
        return a, (b[0] - a[0], b[1] - a[1])
    (p, u), (q, v) = line(200), line(IW - 200)
    den = u[0] * v[1] - u[1] * v[0]
    if abs(den) < 1e-9:
        return None
    t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
    return p[0] + t * u[0], p[1] + t * u[1]


def export_fixed(calib_p, out_dir, quarter, match):
    """#64 고정 카메라 경기: 보정 하나를 모든 프레임에 쓴다(카메라가 움직이지 않음은 검출 움직임 측정으로 확인).
    calib의 cam = field_ptz 카메라(위치·방향·초점·k1, 광각 휨 포함) 또는 Hg = 화면(1280x720) → 지면 호모그래피.
    선수 = 추적(team_colors replay, 작전판 v4와 같은 ID), 공 = B2t 2판 관측·낮은 신뢰. 원스FC PTZ 대응·폭/골 검사는 쓰지 않는다(그 대응의 실패를 거르는 장치라).
    좌표·문서 모양은 export_map과 같다(앱 field_view가 그대로 읽음)."""
    TC.MATCH = match
    cal = json.loads(Path(calib_p).read_text(encoding='utf-8'))
    cam = cal['cam'] if 'cam' in cal else {'Hg': cal['Hg']}
    I = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    d = cal['dims']
    hw = d['width'] / 2
    keep = lambda g: g is not None and -15 <= g[0] <= d['length'] + 15 and abs(g[1]) <= hw + 15
    tracks, _, _, _ = replay(quarter)
    per = {}
    for (seg, tid), dets in tracks.items():
        for fi, b, sc in dets:
            g = ground(cam, I, ((b[0] + b[2]) / 2, b[3]))
            if keep(g):
                per.setdefault(fi, []).append({'k': 'p', 'key': f'{seg}:{tid}', 'id': tid, 'X': round(g[0], 2), 'Y': round(g[1], 2), 's': round(sc, 3)})
    for i, (b, conf) in ball_picks(quarter).items():
        g = ground(cam, I, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
        if keep(g):
            per.setdefault(i, []).append({'k': 'b', 'X': round(g[0], 2), 'Y': round(g[1], 2), 'conf': conf})
    idx = sorted(f['index'] for f in load_chunks(TC.full_dir(quarter) / 'persons'))
    lo, hi = idx[0], idx[-1]
    vv = view_of(cam, I, n=4)
    frames = [{'i': fi, 'sus': 0, 'v': vv, 'o': per.get(fi, [])} for fi in idx]
    foot = cam['C'][:2] if 'C' in cam else camera_foot(cal['Hg']) or (d['length'] / 2, hw + 5)
    doc = {'schema': SCHEMA, 'data_version': 'auto-board-v5-fixed', 'match': match, 'quarter': quarter, 'start_frame': lo, 'end_frame': hi, 'generated': time.strftime('%Y-%m-%d'),
           'label': 'EXPERIMENT: pitch coordinates (meters) under ASSUMED dimensions; dev metric only, not human judgment',
           'coordinate': cal['coordinate'],
           'person_point': 'bbox bottom-center projected to the ground with one fixed-camera homography (approximation, not footpoint)',
           'ball_point': 'B2t (2nd version) selected ball center projected to the ground (wrong if the ball is in the air); conf obs = score >= 0.3, low = low-score candidate',
           'calibration': {k: cal[k] for k in ('method', 'residual_px', 'landmarks_used') if k in cal},
           'dims_assumed': d, 'dims_label_ko': cal.get('dims_label_ko', '추정 치수'), 'camera': {'X': round(foot[0], 2), 'Y': round(foot[1], 2), 'Z': round(cam['C'][2], 2) if 'C' in cam else None},
           'error_note': cal.get('note', ''), 'suspect': 'none: one calibration for the whole video (fixed camera)', 'protected': [], 'frames': frames}
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    for old in out.glob(f'field-q{quarter}-*.json'):
        old.unlink()
    clips = []
    for fs in range(lo - lo % 1500, hi + 1, 1500):
        part = [f for f in frames if fs <= f['i'] < fs + 1500]
        if not part:
            continue
        name = f'field-q{quarter}-{fs:06d}.json'
        (out / name).write_text(json.dumps({**doc, 'start_frame': part[0]['i'], 'end_frame': part[-1]['i'], 'frames': part}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        clips.append({'quarter': quarter, 'file': name, 'start_frame': part[0]['i'], 'end_frame': part[-1]['i'], 'bytes': (out / name).stat().st_size})
    (out / 'index.json').write_text(json.dumps({'schema': 'lollolfc-auto-board-field-index/3', 'match': match,
                                                'ranges': {str(quarter): {'start_frame': lo, 'end_frame': hi, 'note': cal.get('note', '')}},
                                                'protected': [], 'clips': clips}, ensure_ascii=False, indent=1), encoding='utf-8')
    n_p = [sum(1 for o in f['o'] if o['k'] == 'p') for f in frames]
    print(json.dumps({'files': len(clips), 'frames': len(frames), 'persons_per_frame_median': sorted(n_p)[len(n_p) // 2],
                      'ball_frames': sum(1 for f in frames if any(o['k'] == 'b' for o in f['o'])), 'camera_foot': [round(v, 1) for v in foot]}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fixed', help='#64 고정 카메라 보정 JSON(Hg·dims·coordinate). --match·--out과 함께')
    ap.add_argument('--match', help='#64 경기 id(analysis/work/full/<id>)')
    ap.add_argument('--fit')
    ap.add_argument('--homog')
    ap.add_argument('--map', help='1Q 전체 대응(analysis/work/field/q1map.py 결과)')
    ap.add_argument('--series')
    ap.add_argument('--suspect-ranges', default='', help='보정 의심 구간 프레임 범위 a-b,a-b')
    ap.add_argument('--note', default='')
    ap.add_argument('--quarter', type=int, default=1)
    ap.add_argument('--goal-suspect', help='골문이 보이는 초 JSON(goalvis.py) — 그 초를 보정 의심으로')
    ap.add_argument('--out', default=str(ROOT / 'app' / 'auto-v5'))
    ap.add_argument('--width', type=float, help='경기장 폭(m) 지정(사용자 제공 치수). 없으면 카메라 Y + 1m 가정')
    ap.add_argument('--goal-depth-gate', action='store_true', help='골라인 뒤 5 m 넘는 선수 점은 숨기고(gh), 그 초 점의 30%% 이상이거나 서로 다른 선수 3명 이상 + 길이 척도 어긋남이면 초 전체를 위치 없음으로(3·4Q v5.5d)')
    ap.add_argument('--goal-res', default=None, help='v52_goalres 출력(골문 쪽 잔차 px, 초별) — goal-depth-gate의 길이 척도 판정용')
    ap.add_argument('--touch-obs', type=float, default=None, help='관측 터치라인 |Y|(맞춤 좌표). 주면 박스 옆선~이 값을 판의 박스 옆선~폭/2로 늘리는 흰 선 기준 폭 정규화(박스 안은 그대로)')
    ap.add_argument('--y-shift', type=float, default=0.0, help='판 Y = 맞춤 Y + 이 값(경기장 폭 중심이 골문 중심선과 어긋날 때)')
    ap.add_argument('--dims-label', help='앱 표기용 치수 출처(예: 사용자 제공 치수(대략 95×56m))')
    ap.add_argument('--data-version', default='auto-board-v5.1-field')
    a = ap.parse_args()
    if a.fixed:
        if not a.match or a.out == ap.get_default('out'):
            raise SystemExit('--fixed에는 --match와 --out(경기 폴더)이 필요하다')
        export_fixed(a.fixed, a.out, a.quarter, a.match)
    elif a.map:
        rng = [tuple(int(v) for v in r.split('-')) for r in a.suspect_ranges.split(',') if r]
        export_map(a.fit, a.map, a.series, a.out, quarter=a.quarter, suspect_ranges=rng, note=a.note, extra_suspect=a.goal_suspect,
                   width=a.width, dims_label=a.dims_label, data_version=a.data_version, y_shift=a.y_shift, touch_obs=a.touch_obs, goal_depth_gate=a.goal_depth_gate, goal_res=a.goal_res)
    else:
        export(a.fit, a.homog, a.series, a.out)


if __name__ == '__main__':
    main()
