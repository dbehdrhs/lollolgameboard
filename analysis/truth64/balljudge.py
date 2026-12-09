# #64 공만 통합 판정 지표(docs/truth64-ball-rules.md). 프레임 절반은 pairjudge.py와 같다(정답 30순간 앞뒤 50프레임 뺌, 묶음 번호 짝수 = 조정, 홀수 = 판정).
# WSL python3(표준 라이브러리만), 프로젝트 폴더에서: python3 analysis/truth64/balljudge.py --half judge --map app/auto/261206_01/v5b [--out F]
import sys, os, json, math, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, '.')
import pairjudge as J, dupgate as D, score as S

GAP, MAX_SPEED, NEAR_M, FPS = 10, 40.0, 3.0, 25   # GAP·MAX_SPEED = 앱 field_view.mjs MOTION.ballGap·ballMaxSpeed


def series(frames):
    return [(i, b['X'], b['Y'], b.get('via', 'A')) for i in sorted(frames) for b in [S.ball_of(frames[i])] if b]


def breaks(ser):
    """앱이 잇는 간격(GAP프레임 안)의 이웃 표본 쌍 수, 그중 초속 MAX_SPEED를 넘어 앱이 끊는 쌍 수."""
    n = k = 0
    for a, b in zip(ser, ser[1:]):
        d = b[0] - a[0]
        if d <= GAP:
            n += 1; k += math.hypot(b[1] - a[1], b[2] - a[2]) / (d / FPS) > MAX_SPEED
    return n, k


def shown(ser):
    """공이 보이는 프레임 수: 표본 프레임 + 앱이 보간하는 사이 프레임(간격 ≤ GAP, 속도 ≤ MAX_SPEED)."""
    n = len(ser)
    for a, b in zip(ser, ser[1:]):
        d = b[0] - a[0]
        if 1 < d <= GAP and math.hypot(b[1] - a[1], b[2] - a[2]) / (d / FPS) <= MAX_SPEED:
            n += d - 1
    return n


def near_share(ser, players, shift=0):
    """공 표본 중 가장 가까운 A 선수가 NEAR_M 안인 비율. shift ≠ 0이면 그만큼 뒤(없으면 앞) 프레임의 선수(우연)."""
    n = k = 0
    for i, x, y, _ in ser:
        P = players.get(i + shift) or players.get(i - shift) if shift else players.get(i)
        if P:
            n += 1; k += min(math.hypot(px - x, py - y) for px, py in P) <= NEAR_M
    return (round(k / n, 4) if n else None), n


def stats(frames, players):
    ser = series(frames)
    added = [s for s in ser if s[3] == 'B']
    n, k = breaks(ser)
    return {'ball_frames': len(ser), 'b_added': len(added), 'shown_frames': shown(ser), 'pairs': n, 'breaks': k, 'break_rate': round(k / n, 4) if n else None,
            'near': near_share(ser, players), 'b_near': near_share(added, players), 'b_near_null': near_share(added, players, D.SHIFT)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--half', choices=('tune', 'judge'), required=True); ap.add_argument('--map', required=True); ap.add_argument('--out')
    a = ap.parse_args()
    truth = [m['frame'] for m in json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']]
    A = {fr['i']: fr for fr in J.frames(J.V5, a.half, truth)}
    M = {fr['i']: fr for fr in J.frames(a.map, a.half, truth)}
    players = {i: [(o['X'], o['Y']) for o in fr['o'] if o['k'] == 'p'] for i, fr in A.items()}
    same = sum(1 for i in A if [o for o in A[i]['o'] if o['k'] == 'p'] == [o for o in M[i]['o'] if o['k'] == 'p']
               and [o for o in A[i]['o'] if o['k'] == 'b'] == [o for o in M[i]['o'] if o['k'] == 'b' and o.get('via') != 'B'])
    out = {'half': a.half, 'frames': len(A), 'same_players_and_a_ball': same, 'A': stats(A, players), 'map': stats(M, players)}
    if a.out: json.dump(out, open(a.out, 'w', encoding='utf-8'), indent=1)
    print(json.dumps(out))


if __name__ == '__main__':
    main()
