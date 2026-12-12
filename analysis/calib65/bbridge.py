# #65 안 1: B 카메라 미확정(chain) 구간 중 양 끝이 확정 프레임으로 닫힌 구간을 확정으로 올린다 → btrack-bridged.json (how = 'bridge')
# btrack은 확정 프레임에서 특징점으로 이어 붙이다가(chain) 다음 확정 프레임을 만나면 그 값으로 바꾼다. 이어 붙인 마지막 값과 다음 확정 값의 차이(닫힘 오차)가
# 작으면 그 사이 프레임도 맞게 이어진 것이다. 닫힘 오차를 구간에 고르게 나눠 고친다(이어 붙이기 오차는 프레임마다 쌓인다).
# - 받는 조건: 구간이 모두 chain, 편집 컷이 없음, 길이 ≤ MAX_RUN, 닫힘 오차 ≤ MAX_CLOSE px. 값은 결과 전 고정(docs/truth65-rules.md '빠진 점 채우기').
# - 닫힘 오차: 이어 붙인 마지막 두 프레임의 움직임을 한 프레임 더 이어 예측한 값과 확정 값의 차이. pan·tilt는 × f, 줌은 log 비 × 640(화면 가장자리 px).
# - 방향: btrack은 출발 프레임에서 앞·뒤로 나간다. 출발보다 앞쪽 구간은 뒤에서 앞으로 이어 붙였으므로 닫히는 쪽이 구간의 앞 끝이다.
# 영상은 읽지 않는다(숫자만). python3 -m analysis.calib65.bbridge [--in analysis/work/m64/btrack.json] [--out analysis/work/m65/btrack-bridged.json]
import json, math, argparse

OK = ('seed', 'line', 'players')
MAX_RUN, MAX_CLOSE = 250, 12.0   # 250 = btrack BLOCK(10초), 12 px = btrack MAX_SHIFT(선으로 다듬을 때 예측에서 옮겨도 되는 거리)
KEYS = ('pan', 'tilt', 'roll', 'f')


def vec(c):
    return [c['pan'], c['tilt'], c['roll'], math.log(c['f'])]


def closure(seq, end):
    """seq = 이어 붙인 순서의 chain 카메라 목록, end = 닫는 확정 카메라. 돌려줌: (닫힘 오차 px, 고칠 양 [pan, tilt, roll, log f])."""
    last = vec(seq[-1]); prev = vec(seq[-2]) if len(seq) > 1 else last
    d = [e - (2 * l - p) for e, l, p in zip(vec(end), last, prev)]
    f = end['f']
    return math.hypot(d[0] * f, d[1] * f, d[3] * 640), d


def bridge(frames, seed, cuts, max_run=MAX_RUN, max_close=MAX_CLOSE):
    """frames = {프레임: 카메라}(btrack), cuts = 컷 프레임 번호(그 프레임과 앞 프레임 사이가 컷). 돌려줌: (새 frames, 통계)."""
    out = dict(frames); n = max(int(k) for k in frames) + 1
    how = [frames.get(str(i), {}).get('how') for i in range(n)]
    st = {'runs': 0, 'frames': 0, 'bridged_runs': 0, 'bridged': 0, 'open_end': 0, 'not_chain': 0, 'cut': 0, 'long': 0, 'far': 0}
    i = 0
    while i < n:
        if how[i] in OK: i += 1; continue
        s = i
        while i < n and how[i] not in OK: i += 1
        e = i; st['runs'] += 1; st['frames'] += e - s   # 구간 [s, e)
        fwd = s > seed                                   # 이어 붙인 방향
        start, end = (s - 1, e) if fwd else (e, s - 1)   # 출발 확정 프레임, 닫는 확정 프레임
        if not (0 <= start < n and 0 <= end < n): st['open_end'] += e - s; continue
        if any(how[k] != 'chain' for k in range(s, e)): st['not_chain'] += e - s; continue
        if any(c in cuts for c in range(s, e + 1)): st['cut'] += e - s; continue
        if e - s > max_run: st['long'] += e - s; continue
        order = list(range(s, e)) if fwd else list(range(e - 1, s - 1, -1))
        px, d = closure([frames[str(k)] for k in order], frames[str(end)])
        if px > max_close: st['far'] += e - s; continue
        for n_th, k in enumerate(order, 1):
            w = n_th / (len(order) + 1); c = dict(frames[str(k)]); v = [x + w * dx for x, dx in zip(vec(c), d)]
            c.update(pan=round(v[0], 6), tilt=round(v[1], 6), roll=round(v[2], 6), f=round(math.exp(v[3]), 2), how='bridge', close_px=round(px, 2))
            out[str(k)] = c
        st['bridged_runs'] += 1; st['bridged'] += e - s
    return out, st


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--in', dest='src', default='analysis/work/m64/btrack.json'); ap.add_argument('--out', default='analysis/work/m65/btrack-bridged.json')
    ap.add_argument('--sync', default='app/auto/sync23-261206_01.json'); a = ap.parse_args()
    bt = json.load(open(a.src)); segs = json.load(open(a.sync, encoding='utf-8'))['quarter']['videos'][1]['segments']
    bt['frames'], st = bridge(bt['frames'], bt['seed_frame'], {round(s['src_start'] * 25) for s in segs[1:]})
    bt['bridge'] = {'max_run': MAX_RUN, 'max_close_px': MAX_CLOSE, **st}
    json.dump(bt, open(a.out, 'w')); print(st)


if __name__ == '__main__':
    main()
