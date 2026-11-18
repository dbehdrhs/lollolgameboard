"""경기장 좌표 작전판 자료(보정 spike) — 작업 qitem-20261117103119-e4fbb358fc929750.

선수 점 = 박스 하단 중앙(근사, 발 접점 아님)을 지면(z=0)에 역투영한 경기장 좌표(미터, **가정 치수 기준**).
팀 = app/auto/teams-q{n}.json(자동 추정) 키 '좌표 구간:ID'. 표준 라이브러리만 쓴다.
사용: python3 analysis/field_board.py frames --fit analysis/work/field/fit-ref2.json --frames 4475,4650 --out ...json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.field_ptz import backproject, chain, view_polygon  # noqa: E402
from analysis.team_colors import replay  # noqa: E402

MAX_DIST = 90.0   # 카메라에서 이보다 먼 역투영 점은 버린다(지평선 근처, 오차 큼)


def to_pitch(cam, bbox):
    """박스 하단 중앙 → 경기장 (X, Y). 지평선 위·너무 멀면 None."""
    g = backproject(cam, ((bbox[0] + bbox[2]) / 2, bbox[3]))
    if g is None or ((g[0] - cam['C'][0]) ** 2 + (g[1] - cam['C'][1]) ** 2) ** .5 > MAX_DIST:
        return None
    return g


def frame_players(quarter, frames, cams):
    """프레임별 [(key, X, Y, score)] — 작전판(auto-board-v4)과 같은 기본 추적 키."""
    tracks, _, _, _ = replay(quarter)
    want = set(frames)
    out = {f: [] for f in frames}
    for (seg, tid), dets in tracks.items():
        for fi, b, s in dets:
            if fi in want and fi in cams:
                g = to_pitch(cams[fi], b)
                if g:
                    out[fi].append({'key': f'{seg}:{tid}', 'X': round(g[0], 2), 'Y': round(g[1], 2), 's': round(s, 3), 'bbox': b})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['frames'])
    ap.add_argument('--fit', required=True)
    ap.add_argument('--frames', required=True)
    ap.add_argument('--quarter', type=int, default=1)
    ap.add_argument('--ref', type=int, default=4475)
    ap.add_argument('--seg', default='0,7499', help='기준 프레임이 속한 좌표 구간 범위(체인 범위)')
    ap.add_argument('--use-fit-cams', action='store_true', help='맞춘 카메라가 있는 프레임은 그것을 쓴다(없으면 체인)')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    from analysis.board_export import load_chunks
    fit = json.loads(Path(a.fit).read_text(encoding='utf-8'))
    frames = [int(v) for v in a.frames.split(',')]
    lo, hi = (int(v) for v in a.seg.split(','))
    fr = load_chunks(ROOT / f'analysis/work/full/q{a.quarter}/persons')
    mot = {f['index']: f['motion'] for f in fr if f.get('motion')}
    cams = chain(fit['cams'][str(a.ref)], a.ref, mot, lo, hi)
    src = {i: 'chain' for i in cams}
    if a.use_fit_cams:
        for k, c in fit['cams'].items():
            cams[int(k)] = c; src[int(k)] = 'fit'
    players = frame_players(a.quarter, frames, cams)
    teams = json.loads((ROOT / f'app/auto/teams-q{a.quarter}.json').read_text(encoding='utf-8'))['teams']
    out = {'fit': a.fit, 'half_len': fit['half_len'], 'goal_half_w': fit['goal_half_w'], 'camera': fit['cams'][str(a.ref)]['C'], 'frames': {}}
    for f in frames:
        cam = cams.get(f)
        out['frames'][f] = {'cam_source': src.get(f), 'cam': cam, 'view': [list(p) for p in view_polygon(cam)] if cam else None,
                            'players': [{**p, 'team': teams.get(p['key'], {}).get('team', 'unknown')} for p in players[f]]}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False), encoding='utf-8')
    print({f: (out['frames'][f]['cam_source'], len(out['frames'][f]['players'])) for f in frames})


if __name__ == '__main__':
    main()
