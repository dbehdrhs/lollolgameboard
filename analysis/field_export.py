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
from analysis.team_colors import replay  # noqa: E402

SCHEMA = 'lollolfc-auto-board-field/1'
DROP_PX = 40.0          # 1초 흰 선 지표가 이보다 크면 그 초는 내보내지 않는다(틀린 위치를 흐리게라도 보이지 않게)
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
           'person_point': 'bbox bottom-center back-projected to the ground (approximation, not footpoint)',
           'ball_point': 'B2 selected ball center back-projected to the ground (wrong if the ball is in the air)',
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


def export_map(fit_p, map_p, series_p, out_dir, quarter=1, suspect_ranges=(), note='', extra_suspect=None):
    """1Q 전체: 프레임마다 (기준 화면 카메라, 현재 → 기준 화면 T). 보정 의심 = 1초 흰 선 지표 > SUSPECT_PX·측정 불가 + 검증 미달 구간."""
    fit = json.loads(Path(fit_p).read_text(encoding='utf-8'))
    mp = json.loads(Path(map_p).read_text(encoding='utf-8'))
    series = json.loads(Path(series_p).read_text(encoding='utf-8'))['series']
    anc = {int(k): (v['cam'] if 'cam' in v else {'Hg': v['Hg']}) for k, v in mp['anchors'].items()}
    fr = {int(k): v for k, v in mp['frames'].items() if v.get('a') is not None}
    lo, hi = min(fr), max(fr)
    suspect_sec = {s['sec'] for s in series if s['median_px'] is None or s['median_px'] > SUSPECT_PX}
    if extra_suspect:   # 골문이 보이는 초(독립 확인에서 골문 쪽 오차가 큼, 2026-11-18)
        suspect_sec |= {int(k) for k, v in json.loads(Path(extra_suspect).read_text()).items() if v}
    drop_sec = {s['sec'] for s in series if s['median_px'] is not None and s['median_px'] > DROP_PX}
    fr = {k: v for k, v in fr.items() if k // 25 not in drop_sec}
    tracks, _, _, _ = replay(quarter)
    per = {}
    for (seg, tid), dets in tracks.items():
        for fi, b, sc in dets:
            r = fr.get(fi)
            if r:
                g = ground(anc[r['a']], r['T'], ((b[0] + b[2]) / 2, b[3]))
                if g:
                    per.setdefault(fi, []).append({'k': 'p', 'key': f'{seg}:{tid}', 'id': tid, 'X': round(g[0], 2), 'Y': round(g[1], 2), 's': round(sc, 3)})
    for f in load_chunks(ROOT / f'analysis/work/full/q{quarter}/ball'):
        r = fr.get(f['index']); sel = f['modes']['sq420']['ball_selected']
        if r and sel is not None:
            b = f['modes']['sq420']['candidates'][sel]['bbox_px']
            g = ground(anc[r['a']], r['T'], ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
            if g:
                per.setdefault(f['index'], []).append({'k': 'b', 'X': round(g[0], 2), 'Y': round(g[1], 2)})
    frames = []
    for fi in range(lo, hi + 1):
        r = fr.get(fi)
        if r is None or any(a <= fi < b for a, b in PROTECTED):
            continue
        sus = 1 if (fi // 25 in suspect_sec or any(a <= fi <= b for a, b in suspect_ranges)) else 0
        frames.append({'i': fi, 'sus': sus, 'v': view_of(anc[r['a']], r['T'], n=4), 'o': per.get(fi, [])})
    cam0 = anc[0]
    L = fit['half_len']; W = round(2 * (cam0['C'][1] + 1.0), 1)
    d = {'goal_line_to_halfway': round(L, 2), 'length': round(2 * L, 1), 'width': W,
         'box_depth': round(16.5 * fit['box_scale'], 2), 'box_width': round(40.32 * fit.get('box_w_scale', 1.0), 2),
         'goal_area_depth': round(5.5 * fit['box_scale'], 2), 'goal_area_width': round(18.32 * fit.get('box_w_scale', 1.0), 2),
         'spot': round(11.0 * fit['box_scale'], 2), 'arc_r': round(9.15 * fit['box_scale'], 2), 'circle_r': round(fit['circle_r'], 2), 'goal_width': round(2 * fit['goal_half_w'], 2)}
    doc = {'schema': SCHEMA, 'data_version': 'auto-board-v5.1-field', 'quarter': quarter, 'start_frame': lo, 'end_frame': hi, 'generated': time.strftime('%Y-%m-%d'),
           'label': 'EXPERIMENT: pitch coordinates (meters) under ASSUMED dimensions; dev metric only, not human judgment',
           'coordinate': 'origin = center of the goal on the goal line of the goal at the right in 1Q 179s; X = toward the field, Y = toward the camera side touchline',
           'person_point': 'bbox bottom-center back-projected to the ground (approximation, not footpoint)',
           'ball_point': 'B2 selected ball center back-projected to the ground (wrong if the ball is in the air)',
           'dims_assumed': d, 'camera': {'X': round(cam0['C'][0], 2), 'Y': round(cam0['C'][1], 2), 'Z': round(cam0['C'][2], 2)},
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
    ranges[str(quarter)] = {'start_frame': lo, 'end_frame': hi, 'note': note}
    keep = [c for c in old.get('clips', []) if c.get('quarter') != quarter]
    ix_p.write_text(json.dumps({'schema': 'lollolfc-auto-board-field-index/3', 'ranges': ranges, 'protected': doc['protected'],
                                'clips': sorted(keep + clips, key=lambda c: (c['quarter'], c['start_frame']))}, ensure_ascii=False, indent=1), encoding='utf-8')
    print({'dropped_seconds': len(drop_sec), 'files': len(clips), 'frames': len(frames), 'objects': sum(len(f['o']) for f in frames), 'suspect_frames': sum(f['sus'] for f in frames), 'bytes': total})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fit', required=True)
    ap.add_argument('--homog')
    ap.add_argument('--map', help='1Q 전체 대응(analysis/work/field/q1map.py 결과)')
    ap.add_argument('--series', required=True)
    ap.add_argument('--suspect-ranges', default='', help='보정 의심 구간 프레임 범위 a-b,a-b')
    ap.add_argument('--note', default='')
    ap.add_argument('--quarter', type=int, default=1)
    ap.add_argument('--goal-suspect', help='골문이 보이는 초 JSON(goalvis.py) — 그 초를 보정 의심으로')
    ap.add_argument('--out', default=str(ROOT / 'app' / 'auto-v5'))
    a = ap.parse_args()
    if a.map:
        rng = [tuple(int(v) for v in r.split('-')) for r in a.suspect_ranges.split(',') if r]
        export_map(a.fit, a.map, a.series, a.out, quarter=a.quarter, suspect_ranges=rng, note=a.note, extra_suspect=a.goal_suspect)
    else:
        export(a.fit, a.homog, a.series, a.out)


if __name__ == '__main__':
    main()
