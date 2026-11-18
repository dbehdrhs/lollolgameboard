"""실험 5-2: 공 기준점 품질 표시(기본값 변경 없음). 정답 없이 표시 개수만 낸다.
- near_person_feet: 공 중심이 사람 후보(점수≥0.3) bbox 하단 발 영역(아래 25%~아래로 15%, 좌우 폭 25% 여유) 안.
  드리블 중인 실제 공도 해당하므로 오선택 판정이 아니다.
- world_static_long: 후보 위치를 카메라 움직임으로 앞뒤 12프레임(약 0.5초씩)에 옮겼을 때, 옮긴 위치 6px 안에 공 후보(점수≥0.05)가
  있는 프레임이 전체 이웃 중 80% 이상(이웃 20프레임 이상 확인 가능할 때). 6px = 카메라 움직임 추정 해상도(약 2px)의 3배.
  골문 안 공·고정 물체를 시사. 멈춘 실제 공(재개 대기)과, 카메라가 멈춘 구간의 화면 고정 물체도 해당한다.
  (처음에는 공 추적기 트랙 기반이었으나 골문 안 공 사례가 추적기에서 끊겨 표시되지 않아 경로 일치 방식으로 바꿨다.)
- off_turf: 실험 3 잔디 일치율<0.5.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import math  # noqa: E402
from analysis.track import load_motions, center, move_point, is_reset  # noqa: E402
from analysis.ball_temporal import unmove_point  # noqa: E402

WS_SPAN, WS_RADIUS, WS_RATIO, WS_MIN_CHECKED = 12, 6.0, 0.8, 20


def world_static(index, xy, centers_by_frame, motions):
    """앞뒤 WS_SPAN 프레임으로 옮긴 위치 근처 후보 존재 비율. 컷·모션 누락·프레임 없음에서 멈춘다."""
    checked = hit = 0
    for direction in (1, -1):
        p, f = xy, index
        for _ in range(WS_SPAN):
            nxt = f + direction
            if nxt not in centers_by_frame:
                break
            m = motions.get(max(f, nxt))
            if m is None or is_reset(m):
                break
            p = move_point(p, m) if direction == 1 else unmove_point(p, m)
            f = nxt
            checked += 1
            hit += any(math.hypot(c[0] - p[0], c[1] - p[1]) <= WS_RADIUS for c in centers_by_frame[f])
    return checked >= WS_MIN_CHECKED and hit / checked >= WS_RATIO, checked, hit


def near_feet(ball_box, persons):
    cx, cy = center(ball_box)
    for p in persons:
        x0, y0, x1, y1 = p['bbox_px']; w, h = x1 - x0, y1 - y0
        if x0 - .25 * w <= cx <= x1 + .25 * w and y1 - .25 * h <= cy <= y1 + .15 * h:
            return True
    return False


def score_bin(s):
    return '>=0.5' if s >= .5 else '0.3-0.5' if s >= .3 else '0.05-0.3'


def flag_clip(det_folder, motion_path, turf_items, turf_rows):
    d = json.loads((Path(det_folder) / 'detections.json').read_text(encoding='utf-8'))
    frames = sorted(d['frames'], key=lambda f: f['index'])
    motions = load_motions(motion_path)
    frac = {}
    rows = {r['index']: r for r in json.loads(Path(turf_rows).read_text(encoding='utf-8'))['rows'] if r['aligned']}
    for it in json.loads(Path(turf_items).read_text(encoding='utf-8')):
        r = rows.get(it['index'])
        if r:
            for p, v in zip(it['points'], r['fractions']):
                frac[(it['index'], p[0], p[1])] = v
    balls_by_frame = {f['index']: [dict(c, _i=i) for i, c in enumerate(f['modes']['sq420']['candidates']) if c['raw_class'] == 'sports_ball']
                      for f in frames}
    centers_by_frame = {k: [center(c['bbox_px']) for c in v] for k, v in balls_by_frame.items()}
    flags = {}
    for f in frames:
        persons = [c for c in f['modes']['full']['candidates'] if c['raw_class'] == 'person' and c['score'] >= .3]
        for c in balls_by_frame[f['index']]:
            b = c['bbox_px']; key = (f['index'], round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2))
            v = frac.get(key)
            wsf, chk, hit = world_static(f['index'], center(b), centers_by_frame, motions)
            flags[(f['index'], c['_i'])] = {'near_person_feet': near_feet(b, persons), 'world_static_long': wsf, 'ws_checked': chk, 'ws_hits': hit,
                                           'off_turf': None if v is None else v < 0.5, 'score': c['score'],
                                           'center': [round(x, 1) for x in center(b)]}
    return flags


def tally(rows):
    t = defaultdict(Counter)
    for r in rows:
        key = f"{r['source']}|{score_bin(r['score'])}"
        t[key]['n'] += 1
        for k in ('near_person_feet', 'world_static_long'):
            t[key][k] += r[k]
        t[key]['off_turf'] += bool(r['off_turf'])
        t[key]['off_turf_unmeasured'] += r['off_turf'] is None
        t[key]['any_flag'] += r['near_person_feet'] or r['world_static_long'] or bool(r['off_turf'])
    return {k: dict(v) for k, v in sorted(t.items())}


def main(cfg_path, out_folder):
    cfg = json.loads(Path(cfg_path).read_text(encoding='utf-8'))
    out = Path(out_folder); out.mkdir(parents=True, exist_ok=True)
    exp4 = Path(cfg['exp4_predictions'])
    tuning = json.loads((exp4 / 'exp4-summary.json').read_text(encoding='utf-8'))['tuning_pts']
    tuning_frames = {(v['clip'], v['frame']) for v in tuning.values()}
    report = {'definitions': __doc__, 'clips': {}, 'tuning_pts': {}, 'known_cases': {}}
    all_sel = {'B2': [], 'B2t': []}
    tun_sel = {'B2': [], 'B2t': []}
    per_clip_flags = {}
    for name, c in cfg['clips'].items():
        flags = flag_clip(c['detections'], c['motion'], c['turf_items'], c['turf'])
        per_clip_flags[name] = flags
        trace = json.loads((exp4 / f'selection-trace_{name}.json').read_text(encoding='utf-8'))['rows']
        cand_all = list(flags.values())
        report['clips'][name] = {'ball_candidates>=0.05': len(cand_all),
                                 'candidates_flagged': {k: sum(bool(v[k]) for v in cand_all) for k in ('near_person_feet', 'world_static_long', 'off_turf')}}
        sel = {'B2': [], 'B2t': []}
        for r in trace:
            fi = r['frame_index']
            if r['b2_base_selected_index'] is not None:
                fl = flags[(fi, r['b2_base_selected_index'])]
                sel['B2'].append({**fl, 'source': 'B2_score', 'frame': fi})
            if r['source'] in ('B2_score', 'track_lowscore_candidate') and r['candidate_index'] is not None:
                fl = flags[(fi, r['candidate_index'])]
                sel['B2t'].append({**fl, 'source': r['source'], 'frame': fi})
        for v in ('B2', 'B2t'):
            report['clips'][name][f'{v}_selected_flags'] = tally(sel[v])
            all_sel[v] += sel[v]
            tun_sel[v] += [x for x in sel[v] if (name, x['frame']) in tuning_frames]
        (out / f'flags_{name}.json').write_text(json.dumps([{'frame': k[0], 'candidate_index': k[1], **v} for k, v in sorted(flags.items())]), encoding='utf-8')
    report['all_clips'] = {v: tally(all_sel[v]) for v in all_sel}
    report['tuning_pts'] = {v: tally(tun_sel[v]) for v in tun_sel}
    # 알려진 사례
    q = per_clip_flags['q1_40_50']
    def at(frame, xy, r=8):
        hits = [dict(v, candidate_index=k[1]) for k, v in q.items() if k[0] == frame and abs(v['center'][0] - xy[0]) <= r and abs(v['center'][1] - xy[1]) <= r]
        return sorted(hits, key=lambda h: -h['score'])[:2]
    report['known_cases'] = {
        'shoe_1013(B2 선택)': at(1013, (988, 326)), 'shoe_1014(B2 선택)': at(1014, (984, 326)), 'shoe_1063': at(1063, (206, 306)),
        'goal_ball_1175(골문 안)': at(1175, (293, 274)), 'goal_ball_1200(골문 안)': at(1200, (357, 274)),
        'real_ball_1225(dev 관찰)': at(1225, (230, 336)), 'dribble_ball_1175(dev 관찰, 발과 겹침)': at(1175, (234, 304), 10),
        'dribble_ball_1189(sq420 0.64)': at(1189, (243, 310)),
    }
    (out / 'ball-flags-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('all_clips', 'tuning_pts', 'known_cases')}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
