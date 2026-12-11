"""#55 보정 교체 전후 자동 지표(사람 정답 없이). 경기장 좌표 지도 폴더를 읽기만 한다.

  python3 analysis/r2_calibswap55.py 이름=폴더 [이름=폴더 …] [--out 파일]

경기장 밖 = 터치라인·골라인에서 2 m 넘게 나간 선수 점(#51 EDGE_M과 같음). 치수는 각 폴더 파일의 dims_assumed.
선수 속도 = 같은 key의 1초(25프레임) 사이 이동(m/s). 프레임 사이 값은 상자 떨림이 섞여 쓰지 않는다. 12 m/s 초과는 사람이 낼 수 없는 속도다.
"""
import glob
import json
import math
import statistics
import sys

FPS, EDGE, V_MAX, BALL_VMAX = 25, 2.0, 12.0, 40.0


def stats(folder):
    n = pts = out = behind = steps = fast = bsteps = bfast = bframes = 0
    per, speed, hist, pball, dims = [], [], {}, None, None
    for fn in sorted(glob.glob(folder.rstrip('/') + '/field-q1-*.json')):
        doc = json.load(open(fn, encoding='utf-8'))
        dims = doc['dims_assumed']
        L, hw = dims['length'], dims['width'] / 2
        for fr in doc['frames']:
            n += 1
            cur, ball = {}, None
            for o in fr['o']:
                if o['k'] == 'p':
                    pts += 1
                    out += o['X'] < -EDGE or o['X'] > L + EDGE or abs(o['Y']) > hw + EDGE
                    behind += o['X'] < -EDGE
                    if 'key' in o:
                        cur[o['key']] = (fr['i'], o['X'], o['Y'])
                elif o['k'] == 'b' and ball is None:
                    ball = (fr['i'], o['X'], o['Y'])
            per.append(len([o for o in fr['o'] if o['k'] == 'p']))
            for k, (i, x, y) in cur.items():
                p = hist.get((k, i - FPS))
                if p:
                    v = math.hypot(x - p[0], y - p[1])
                    steps += 1; fast += v > V_MAX; speed.append(v)
                hist[(k, i)] = (x, y)
            if ball:
                bframes += 1
                if pball and ball[0] - pball[0] == 1:
                    bsteps += 1; bfast += math.hypot(ball[1] - pball[1], ball[2] - pball[2]) * FPS > BALL_VMAX
            pball = ball
    speed.sort()
    q = lambda p: round(speed[min(len(speed) - 1, int(p * len(speed)))], 2)
    return {'dims': [dims['length'], dims['width']], 'frames': n, 'player_points': pts, 'players_per_frame_median': statistics.median(per),
            'off_pitch_rate': round(out / pts, 4), 'behind_goal_line_rate': round(behind / pts, 4),
            'speed_mps_p50_p90_p99': [q(.5), q(.9), q(.99)], 'speed_over_12_rate': round(fast / steps, 4),
            'ball_frames': bframes, 'ball_over_40_rate': round(bfast / max(bsteps, 1), 4)}


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if '=' in a]
    res = {a.split('=', 1)[0]: stats(a.split('=', 1)[1]) for a in args}
    if '--out' in sys.argv:
        json.dump(res, open(sys.argv[sys.argv.index('--out') + 1], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))
