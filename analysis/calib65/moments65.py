# #65 같은 쿼터 새 정답 순간(docs/truth65-rules.md '같은 쿼터 새 순간'): 검출·통합 결과는 읽지 않고 싱크 구간과 옛 순간 목록만 읽는다.
# 프로젝트 폴더에서: python3 -m analysis.calib65.moments65 --match 261206_01b
import os, json, random, argparse

N, EDGE, GAP, OLD_GAP, SEED, FPS = 30, 2.0, 15.0, 5.0, 65, 25


def pick(segments, old, n=N, seed=SEED):
    """B 구간 길이에 비례(구간마다 최소 1개)해 고른다. 새 순간끼리 GAP초, 옛 순간과 OLD_GAP초 이상 떨어진다."""
    segs = [{'k': i + 1, 'm0': s['src_start'] + s['offset'] + EDGE, 'm1': s['src_end'] + s['offset'] - EDGE, 'offset': s['offset']} for i, s in enumerate(segments)]
    total = sum(s['m1'] - s['m0'] for s in segs)
    want = {s['k']: max(1, round(n * (s['m1'] - s['m0']) / total)) for s in segs}
    while sum(want.values()) > n:
        want[max(want, key=want.get)] -= 1
    while sum(want.values()) < n:
        want[max(segs, key=lambda s: (s['m1'] - s['m0']) / want[s['k']])['k']] += 1
    rnd, out = random.Random(seed), []
    for s in segs:
        picked = []
        for _ in range(10000):
            if len(picked) == want[s['k']]:
                break
            t = round(rnd.uniform(s['m0'], s['m1']) * FPS) / FPS
            if all(abs(t - p) >= GAP for p in picked) and all(abs(t - o) >= OLD_GAP for o in old):
                picked.append(t)
        if len(picked) < want[s['k']]:
            raise SystemExit(f'구간 {s["k"]}에서 {want[s["k"]]}개를 고르지 못했다')
        out += [{'match_t': round(t, 2), 'frame': round(t * FPS), 'b_seg': s['k'], 'b_t': round(t - s['offset'], 3)} for t in picked]
    out.sort(key=lambda m: m['match_t'])
    return [{**m, 'id': f'N{i:02d}'} for i, m in enumerate(out, 1)]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--match', required=True)
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'matches.json'), encoding='utf-8'))[a.match]
    segs = next(v for v in json.load(open(cfg['sync'], encoding='utf-8'))['quarter']['videos'] if v['id'] == 'B')['segments']
    old = [m['match_t'] for m in json.load(open(cfg['moments_exclude'], encoding='utf-8'))['moments']]
    ms = pick(segs, old)
    doc = {'schema': 'lollolfc-truth64-moments/1', 'match': a.match, 'quarter': 1, 'seed': SEED, 'n': len(ms),
           'rule': f'B가 덮는 경기 시각(구간 경계 ±{EDGE:g}초 제외), 구간 길이 비례·구간당 최소 1개, 서로 {GAP:g}초 이상, 옛 순간({cfg["moments_exclude"]})과 {OLD_GAP:g}초 이상, seed {SEED}. 결과를 보기 전에 고정',
           'source': cfg['sync'], 'moments': ms}
    json.dump(doc, open(cfg['moments'], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(cfg['moments'], len(ms), [m['frame'] for m in ms])


if __name__ == '__main__':
    main()
