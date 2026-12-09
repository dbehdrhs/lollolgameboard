# #64 A 영상 기준 짝 맞추기 지표(결과 docs/truth64-result.md 'A 영상 기준 짝 맞추기 회차', 판정 규칙은 커밋하지 않았다). 정답 30순간 앞뒤 50프레임은 뺀다.
# 프레임 절반: 1,500프레임 묶음 번호가 짝수 = 조정(tune), 홀수 = 판정(judge).
# WSL python3(표준 라이브러리만), 프로젝트 폴더에서: python3 analysis/truth64/pairjudge.py --half judge --map <통합 폴더> --null <우연 통합 폴더> [--out F]
import sys, os, json, math, glob, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, '.')
import dupgate as D
from analysis import field_ptz as F

V5 = 'app/auto/261206_01/v5/'
R_DUP, JUMP_M = 0.5, 2.0


def frames(d, half, truth):
    for fn in sorted(glob.glob(os.path.join(d, 'field-q1-*.json'))):
        for fr in json.load(open(fn, encoding='utf-8'))['frames']:
            i = fr['i']
            if (half == 'all' or (i // 1500) % 2 == (0 if half == 'tune' else 1)) and not any(abs(i - t) <= D.GUARD for t in truth):
                yield fr


def stats(d, half, truth, cam, a_only, status=None):   # half = tune·judge·all(새 경기는 나누지 않는다)
    """지도 폴더 하나의 지표. B 확정 프레임만 센다. status({프레임: B 상태})를 주면 그것으로 B 확정을 가린다(A 단독 v5에는 b 필드가 없다)."""
    st = {'frames': 0, 'A': 0, 'AB': 0, 'AB_px': 0, 'B': 0, 'B_in_a': 0, 'dup_obs': 0, 'dup_null': 0.0, 'steps': 0, 'jumps': 0}
    n_obs = n_null = raw_null = 0
    prev, prev_i = {}, None
    for fr in frames(d, half, truth):
        if (status.get(fr['i']) if status is not None else fr.get('b')) not in D.OK:
            prev, prev_i = {}, None
            continue
        st['frames'] += 1
        P = [o for o in fr['o'] if o['k'] == 'p']
        cur = {str(o['key']): (o['X'], o['Y']) for o in P}
        if prev_i == fr['i'] - 1:   # 같은 key가 한 프레임에 JUMP_M 넘게 움직이면 튐(선수는 초당 50 m로 못 뛴다)
            for k, p in cur.items():
                if k in prev:
                    st['steps'] += 1
                    st['jumps'] += math.hypot(p[0] - prev[k][0], p[1] - prev[k][1]) > JUMP_M
        prev, prev_i = cur, fr['i']
        A = [D.a_xy(o) for o in P if o.get('via', 'A') != 'B']
        other = a_only.get(fr['i'] + D.SHIFT) or a_only.get(fr['i'] - D.SHIFT) or []
        for o in P:
            st[o.get('via', 'A')] += 1
            st['AB_px'] += o.get('pm') == 'px'
            if o.get('via', 'A') != 'B':
                continue
            q = D.foot(cam, o['X'], o['Y'])
            if not q or not (0 <= q[0] <= F.W and 0 <= q[1] <= F.H):
                continue
            st['B_in_a'] += 1
            r = D.ratio(cam, q, A)
            if r is not None:
                n_obs += 1; st['dup_obs'] += r < R_DUP
            if other and all(math.hypot(X - o['X'], Y - o['Y']) > D.B_FAR for X, Y in other):
                r0 = D.ratio(cam, q, other)
                if r0 is not None:
                    n_null += 1; raw_null += r0 < R_DUP
    st['dup_null'] = round(raw_null * n_obs / n_null, 2) if n_null else 0.0
    st['dup_excess'] = round(st['dup_obs'] - st['dup_null'], 2)
    st['jump_rate'] = round(st['jumps'] / st['steps'], 6) if st['steps'] else None
    return st


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--half', choices=('tune', 'judge'), required=True)
    ap.add_argument('--map', required=True); ap.add_argument('--null'); ap.add_argument('--base', default='app/auto/261206_01/v5i'); ap.add_argument('--out')
    a = ap.parse_args()
    cam = json.load(open('analysis/calib64/calib-A-export.json', encoding='utf-8'))['cam']
    truth = [m['frame'] for m in json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']]
    a_only = {}
    for fn in sorted(glob.glob(V5 + 'field-q1-*.json')):
        for fr in json.load(open(fn, encoding='utf-8'))['frames']:
            a_only[fr['i']] = [(o['X'], o['Y']) for o in fr['o'] if o['k'] == 'p']
    # A 단독(v5)은 --map의 B 상태로 같은 프레임을 센다(판정의 튐 기준값)
    status = {fr['i']: fr.get('b') for fr in frames(a.map, a.half, truth)}
    out = {'half': a.half, 'a': stats(V5, a.half, truth, cam, a_only, status), 'base': stats(a.base, a.half, truth, cam, a_only), 'map': stats(a.map, a.half, truth, cam, a_only)}
    if a.null:
        out['null'] = stats(a.null, a.half, truth, cam, a_only)
        out['chance_share'] = round(out['null']['AB_px'] / out['map']['AB_px'], 4) if out['map']['AB_px'] else None
    if a.out: json.dump(out, open(a.out, 'w', encoding='utf-8'), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
