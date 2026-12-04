"""#51 분석 품질 지표(사람 정답 없이). app/auto-v5 원 자료를 읽기만 한다.

  python3 -m analysis.quality_report [--out DIR] [--exclude-holdout]
  → DIR/quality.json, DIR/quality.md (기본 DIR = analysis/work/quality)

같은 자료면 출력이 바이트 단위로 같다(시각·경로 같은 실행 정보를 넣지 않는다).
지표 정의와 문턱은 docs/research/quality-baseline.md 1절에 있다. 바꾸면 그 문서와 함께 바꾼다.
"""
import argparse
import glob
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTO = ROOT / 'app/auto-v5'
FPS = 25
BIN_FRAMES = 5 * 60 * FPS        # 시간 구간 5분
EDGE_M = 2.0                     # 경기장 안 판정 여유(터치라인·골라인 밖 2 m)
VIEW_NEAR_M = 60.0               # 급변 판정에 쓰는 시야 테두리 점: 카메라에서 이 거리 안(먼 점은 반올림·왜곡이 커서 뺀다)
VIEW_JUMP_M = 2.0                # 이웃 프레임 사이 테두리 이동 중앙값 > 2 m(= 50 m/s)면 보정 급변
BALL_VMAX = 40.0                 # 공 튐: 이웃 표본 사이 속도 > 40 m/s
BALL_GAP_FRAMES = 5              # B2t 공은 5프레임 안에 다시 보일 때만 속도를 잰다
RELINK_S = 3.0                   # 잇기 후보: 끝난 뒤 3초 안에
RELINK_M = 5.0                   # 같은 자리(5 m 안)에서 새 추적이 시작
SURVIVE_FRAMES = 8 * FPS
SHOT_WIN_S = 1.0
PROTECTED = ((7500, 7750), (15000, 15250))
HOLDOUT_MARGIN = 250


def r4(x):
    return None if x is None else round(x, 4)


def ratio(a, b):
    return r4(a / b) if b else None


def quantiles(xs, ps=(0.1, 0.5, 0.9)):
    if not xs:
        return {}
    s = sorted(xs)
    return {f'p{int(p * 100)}': r4(s[min(len(s) - 1, int(p * len(s)))]) for p in ps}


def ground_y(yb, ym, shift=0.0):
    """판 Y → 지면 Y(app/topview_core.groundY와 같은 식)."""
    y = yb - shift
    if not ym:
        return y
    a, s = abs(y), (-1 if y < 0 else 1)
    bh, to, hw = ym['box_half'], ym['touch_obs'], ym['touch_board']
    if a <= bh:
        return y
    if a <= hw:
        return s * (bh + (a - bh) * (to - bh) / (hw - bh))
    return s * (to + (a - hw))


def longest_run(flags):
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best


def md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def load_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def excluded_frames(q, use_holdout):
    """--exclude-holdout일 때 뺄 프레임 판정 함수. holdout-v2 ±10초와 보호 구간."""
    if not use_holdout:
        return lambda i: False
    h = load_json(ROOT / 'analysis/work/labels/holdout-v2.json')
    marks = sorted(f['frame'] for f in h['frames'] if f['quarter'] == q)
    return lambda i: any(a <= i < b for a, b in PROTECTED) or any(abs(m - i) <= HOLDOUT_MARGIN for m in marks)


def field_metrics(q, n_frames, skip):
    docs = [load_json(Path(p)) for p in sorted(glob.glob(str(AUTO / f'field-q{q}-*.json')))]
    head = docs[0]
    dims, ym, shift, cam = head['dims_assumed'], head.get('y_map'), head.get('y_shift', 0.0), head['camera']
    frames = {fr['i']: fr for d in docs for fr in d['frames']}
    idx = [i for i in range(n_frames) if not skip(i)]
    have = [i in frames for i in idx]
    present = [frames[i] for i in idx if i in frames]
    jumps = 0
    for i in idx:
        a, b = frames.get(i), frames.get(i + 1)
        if not a or not b or skip(i + 1):
            continue
        moves = [math.dist(p, r) for p, r in zip(a['v'], b['v'])
                 if math.dist(p, (cam['X'], cam['Y'])) <= VIEW_NEAR_M and math.dist(r, (cam['X'], cam['Y'])) <= VIEW_NEAR_M]
        if moves and statistics.median(moves) > VIEW_JUMP_M:
            jumps += 1
    inside = outside = 0
    half_w, length = dims['width'] / 2 + EDGE_M, dims['length'] + EDGE_M
    b2t = {}
    for fr in present:
        for o in fr['o']:
            if o['k'] == 'p':
                ok = -EDGE_M <= o['X'] <= length and abs(ground_y(o['Y'], ym, shift)) <= half_w
                inside += ok
                outside += not ok
            elif o['k'] == 'b':
                b2t[fr['i']] = (o['X'], ground_y(o['Y'], ym, shift), o.get('conf'))
    bins = []
    for start in range(0, n_frames, BIN_FRAMES):
        ids = [i for i in range(start, min(n_frames, start + BIN_FRAMES)) if not skip(i)]
        got = [frames[i] for i in ids if i in frames]
        bins.append({'t0_s': start // FPS, 'calibrated': ratio(len(got), len(ids)), 'sus': ratio(sum(f.get('sus', 0) for f in got), len(got))})
    field = {
        'frames': len(idx),
        'calibrated': ratio(len(present), len(idx)),
        'sus_of_calibrated': ratio(sum(f.get('sus', 0) for f in present), len(present)),
        'longest_gap_s': r4(longest_run([not h for h in have]) / FPS),
        'view_jumps': jumps,
        'bins_5min': bins,
    }
    people = {'per_frame_on_pitch': ratio(inside, len(present)), 'off_pitch_detections': outside,
              'off_pitch_per_frame': ratio(outside, len(present))}
    return field, people, b2t, ym, shift, frames


def b2t_metrics(b2t, frames, skip):
    # B2t 공은 0.2초(5프레임) 표본에만 있다. 분모도 보정 있는 표본 프레임
    shown = len(b2t)
    sampled = sum(1 for i in frames if i % BALL_GAP_FRAMES == 0 and not skip(i))
    conf = {}
    for _, _, c in b2t.values():
        conf[c] = conf.get(c, 0) + 1
    jumps, prev = 0, None
    for i in sorted(b2t):
        if prev is not None and 0 < i - prev <= BALL_GAP_FRAMES:
            v = math.dist(b2t[i][:2], b2t[prev][:2]) / ((i - prev) / FPS)
            jumps += v > BALL_VMAX
        prev = i
    return {'shown_of_sampled': ratio(shown, sampled), 'conf': dict(sorted(conf.items(), key=lambda kv: str(kv[0]))), 'jumps_over_40': jumps}


def track_rows_metrics(path, ym, shift, skip):
    rows = [r for r in load_json(path)['rows'] if not skip(r[0])]
    n = len(rows)
    states = [r[1] for r in rows]
    jumps = []
    for a, b in zip(rows, rows[1:]):
        if a[1] == 2 or b[1] == 2 or b[0] <= a[0]:
            continue
        pa, pb = (a[2], ground_y(a[3], ym, shift)), (b[2], ground_y(b[3], ym, shift))
        if math.dist(pa, pb) / ((b[0] - a[0]) / FPS) > BALL_VMAX:
            jumps.append(b[0])
    step = rows[1][0] - rows[0][0] if n > 1 else 5
    bins = {}
    for r in rows:
        k = r[0] // BIN_FRAMES * BIN_FRAMES // FPS
        tot, unk = bins.get(k, (0, 0))
        bins[k] = (tot + 1, unk + (r[1] == 2))
    return {
        'rows': n,
        'obs': ratio(states.count(0), n), 'est': ratio(states.count(1), n), 'unknown': ratio(states.count(2), n),
        'jumps_over_40': len(jumps),
        'longest_unknown_s': r4(longest_run([s == 2 for s in states]) * step / FPS),
        'bins_5min_unknown': [{'t0_s': k, 'unknown': ratio(u, t)} for k, (t, u) in sorted(bins.items())],
    }, jumps


def player_metrics(q, skip):
    p = load_json(AUTO / f'players-q{q}.json')
    cols = p['columns']
    gx, gy = cols.index('ground_X_m'), cols.index('ground_Y_m')
    tracks = [t for t in p['tracks'] if not skip(t['start'])]
    lens = [(t['end'] - t['start']) / FPS for t in tracks]
    # 지면 좌표가 빈 표본(보정 없음)이 있어 좌표가 있는 처음·마지막 표본을 쓴다
    first = {t['key']: next(((r[gx], r[gy]) for r in t['s'] if r[gx] is not None), None) for t in tracks}
    last = {t['key']: next(((r[gx], r[gy]) for r in reversed(t['s']) if r[gx] is not None), None) for t in tracks}
    by_start = sorted(tracks, key=lambda t: t['start'])
    relink = 0
    for a in tracks:
        end_pos = last[a['key']]
        if end_pos is None:
            continue
        for b in by_start:
            if b['start'] <= a['end']:
                continue
            if b['start'] - a['end'] > RELINK_S * FPS:
                break
            if first[b['key']] and math.dist(end_pos, first[b['key']]) <= RELINK_M:
                relink += 1
                break
    teams = {}
    for t in tracks:
        teams[t['team']] = teams.get(t['team'], 0) + 1
    conf = [t['team_conf'] for t in tracks if t.get('team_conf') is not None]
    numbered = [t for t in tracks if t.get('number') is not None]
    clashes = 0
    for i, a in enumerate(numbered):
        for b in numbered[i + 1:]:
            if a['team'] == b['team'] and a['number'] == b['number'] and a['start'] <= b['end'] and b['start'] <= a['end']:
                clashes += 1
    return {
        'tracks': len(tracks),
        'length_s': quantiles(lens),
        'survive_8s': ratio(sum(1 for t in tracks if t['end'] - t['start'] >= SURVIVE_FRAMES), len(tracks)),
        'relink_candidates': relink,
        'relink_candidates_share': ratio(relink, len(tracks)),
        'team_counts': dict(sorted(teams.items())),
        'team_conf': quantiles(conf),
        'team_conf_below_0_6': ratio(sum(1 for c in conf if c < 0.6), len(conf)),
    }, {'numbered_tracks': len(numbered), 'number_clashes': clashes}


def event_metrics(q, ball_jumps, skip):
    e = load_json(AUTO / f'events-q{q}.json')
    evs = [x for x in e['events'] if not skip(int(x['t'] * FPS))]
    counts = {}
    for x in evs:
        counts[x['type']] = counts.get(x['type'], 0) + 1
    shots = [x for x in evs if x['type'] == 'shot']
    near = sum(1 for s in shots if any(abs(f / FPS - s['t']) <= SHOT_WIN_S for f in ball_jumps))
    return {'counts': dict(sorted(counts.items())), 'shots_with_ball_jump': near, 'shots_with_ball_jump_share': ratio(near, len(shots))}


def quarter_report(q, n_frames, use_holdout):
    skip = excluded_frames(q, use_holdout)
    field, people, b2t, ym, shift, frames = field_metrics(q, n_frames, skip)
    players, numbers = player_metrics(q, skip)
    players.update(people)
    base, base_jumps = track_rows_metrics(AUTO / f'balltrack-q{q}.json', ym, shift, skip)
    ft, _ = track_rows_metrics(AUTO / f'balltrack-ft-q{q}.json', ym, shift, skip)
    return {'field': field, 'players': players,
            'ball': {'b2t': b2t_metrics(b2t, frames, skip), 'track_22': base, 'track_ft_25': ft},
            'events': event_metrics(q, base_jumps, skip), 'numbers': numbers}


def inputs_md5():
    names = sorted(glob.glob(str(AUTO / 'field-q*.json'))) + [str(AUTO / n) for n in ['index.json']]
    for q in (1, 2, 3, 4):
        names += [str(AUTO / f'{k}-q{q}.json') for k in ('players', 'balltrack', 'balltrack-ft', 'events')]
    joined = ''.join(f'{Path(n).name}:{md5(Path(n))}\n' for n in names)
    return hashlib.md5(joined.encode()).hexdigest()


def pct(x):
    return '—' if x is None else f'{x * 100:.1f}%'


def markdown(rep):
    qs = sorted(rep['quarters'])
    Q = rep['quarters']
    rows = [
        ('보정 있는 프레임', lambda d: pct(d['field']['calibrated'])),
        ('보정 의심(sus)', lambda d: pct(d['field']['sus_of_calibrated'])),
        ('가장 긴 보정 빈 구간', lambda d: f"{d['field']['longest_gap_s']:.1f}초"),
        ('보정 급변(프레임)', lambda d: str(d['field']['view_jumps'])),
        ('경기장 안 사람/프레임', lambda d: f"{d['players']['per_frame_on_pitch']:.2f}"),
        ('경기장 밖 검출/프레임', lambda d: f"{d['players']['off_pitch_per_frame']:.3f}"),
        ('추적 수', lambda d: str(d['players']['tracks'])),
        ('추적 길이 중앙값', lambda d: f"{d['players']['length_s']['p50']:.1f}초"),
        ('8초 생존율', lambda d: pct(d['players']['survive_8s'])),
        ('잇기 후보(3초·5 m)', lambda d: f"{d['players']['relink_candidates']} ({pct(d['players']['relink_candidates_share'])})"),
        ('팀 신뢰도 중앙값 / < 0.6', lambda d: f"{d['players']['team_conf']['p50']:.2f} / {pct(d['players']['team_conf_below_0_6'])}"),
        ('공 #22 실측/추정/모름', lambda d: '/'.join(pct(d['ball']['track_22'][k]) for k in ('obs', 'est', 'unknown'))),
        ('공 #22 튐(> 40 m/s)', lambda d: str(d['ball']['track_22']['jumps_over_40'])),
        ('공 #22 가장 긴 모름', lambda d: f"{d['ball']['track_22']['longest_unknown_s']:.1f}초"),
        ('공 #25 ft 모름 / 튐', lambda d: f"{pct(d['ball']['track_ft_25']['unknown'])} / {d['ball']['track_ft_25']['jumps_over_40']}"),
        ('공 B2t 표시 / 튐', lambda d: f"{pct(d['ball']['b2t']['shown_of_sampled'])} / {d['ball']['b2t']['jumps_over_40']}"),
        ('이벤트 패스/뺏김/슛', lambda d: '/'.join(str(d['events']['counts'].get(k, 0)) for k in ('pass', 'turnover', 'shot'))),
        ('튐 낀 슛(±1초)', lambda d: f"{d['events']['shots_with_ball_jump']} ({pct(d['events']['shots_with_ball_jump_share'])})"),
        ('번호 붙은 추적 / 충돌', lambda d: f"{d['numbers']['numbered_tracks']} / {d['numbers']['number_clashes']}"),
    ]
    out = [f"입력 md5 `{rep['inputs_md5']}` · holdout 제외 {'예' if rep['exclude_holdout'] else '아니오'}", '',
           '| 지표 | ' + ' | '.join(f'{q}Q' for q in qs) + ' |', '|---|' + '---|' * len(qs)]
    out += [f'| {name} | ' + ' | '.join(fn(Q[q]) for q in qs) + ' |' for name, fn in rows]
    return '\n'.join(out) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--out', default=str(ROOT / 'analysis/work/quality'))
    ap.add_argument('--exclude-holdout', action='store_true', help='holdout-v2 ±10초와 보호 구간을 뺀다(#52–#54 조정용)')
    a = ap.parse_args(argv)
    ranges = load_json(AUTO / 'index.json')['ranges']
    rep = {'schema': 'lollolfc-quality/1', 'inputs_md5': inputs_md5(), 'exclude_holdout': a.exclude_holdout,
           'quarters': {str(q): quarter_report(q, ranges[str(q)]['end_frame'] + 1, a.exclude_holdout) for q in (1, 2, 3, 4)}}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'quality.json').write_text(json.dumps(rep, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    (out / 'quality.md').write_text(markdown(rep), encoding='utf-8')
    sys.stdout.write(markdown(rep))


if __name__ == '__main__':
    main()
