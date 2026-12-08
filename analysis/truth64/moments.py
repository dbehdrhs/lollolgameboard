"""#64 통합 미니맵 판정용 사람 정답 순간 목록(결과를 보기 전에 고정).

B가 덮는 경기 시각(sync23 구간, 경계 ±2초 제외)에서 순간 30개를 고른다.
- 구간 길이에 비례해 나누고 구간마다 최소 1개, 구간 안에서는 seed 64 무작위, 서로 15초 이상 떨어짐.
- 검출·보정 결과는 읽지 않는다. 입력은 app/auto/sync23-261206_01.json뿐이다.
출력: app/dev/truth64-moments.json (python3 analysis/truth64/moments.py)
"""
import json, random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYNC = ROOT / 'app/auto/sync23-261206_01.json'
OUT = ROOT / 'app/dev/truth64-moments.json'
N, EDGE, GAP, SEED, FPS = 30, 2.0, 15.0, 64, 25


def main():
    q = json.loads(SYNC.read_text(encoding='utf-8'))['quarter']
    b = next(v for v in q['videos'] if v['id'] == 'B')
    segs = [{'k': i + 1, 'm0': s['src_start'] + s['offset'] + EDGE, 'm1': s['src_end'] + s['offset'] - EDGE, 'offset': s['offset']}
            for i, s in enumerate(b['segments'])]
    total = sum(s['m1'] - s['m0'] for s in segs)
    want = {s['k']: max(1, round(N * (s['m1'] - s['m0']) / total)) for s in segs}
    while sum(want.values()) > N:   # 반올림으로 넘치면 가장 많이 받은 구간에서 뺀다
        want[max(want, key=want.get)] -= 1
    while sum(want.values()) < N:
        want[max(segs, key=lambda s: (s['m1'] - s['m0']) / want[s['k']])['k']] += 1
    rnd = random.Random(SEED)
    out = []
    for s in segs:
        picked, tries = [], 0
        while len(picked) < want[s['k']] and tries < 10000:
            tries += 1
            t = round(rnd.uniform(s['m0'], s['m1']) * FPS) / FPS   # 25fps 격자 프레임에 맞춤
            if all(abs(t - p) >= GAP for p in picked):
                picked.append(t)
        for t in sorted(picked):
            out.append({'match_t': round(t, 2), 'frame': round(t * FPS), 'b_seg': s['k'], 'b_t': round(t - s['offset'], 3)})
    out.sort(key=lambda m: m['match_t'])
    for i, m in enumerate(out, 1):
        m['id'] = f'M{i:02d}'
    doc = {'schema': 'lollolfc-truth64-moments/1', 'match': '261206_01', 'quarter': 1, 'seed': SEED, 'n': len(out),
           'rule': f'B가 덮는 경기 시각(구간 경계 ±{EDGE:g}초 제외), 구간 길이 비례·구간당 최소 1개, 서로 {GAP:g}초 이상, seed {SEED}. 결과를 보기 전에 고정',
           'source': 'app/auto/sync23-261206_01.json', 'moments': out}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(len(out), {k: v for k, v in want.items()})


if __name__ == '__main__':
    main()
