# #64 판정 채점(docs/truth64-rules.md): 사람 결과 글(truth64-json, truth64-p2-json 줄)과 미니맵 자료(A 단독 v5, 통합 v5i) → 지표·채택 여부.
# WSL python3(표준 라이브러리만): python3 analysis/truth64/score.py <결과 글 파일> [--out analysis/work/m64/score.json]
import sys, json, math, argparse, statistics

MAPS = {'a': 'app/auto/261206_01/v5/', 'ab': 'app/auto/261206_01/v5i/'}
HIT_M = 5.0


def tagged(text, tag):
    for line in text.splitlines():
        if line.startswith(tag + ' '):
            return json.loads(line[len(tag) + 1:])
    return None


_docs = {}


def frame(kind, i):
    k = (kind, i // 1500 * 1500)
    if k not in _docs:
        try:
            _docs[k] = {f['i']: f for f in json.load(open(f'{MAPS[kind]}field-q1-{k[1]:06d}.json', encoding='utf-8'))['frames']}
        except FileNotFoundError:
            _docs[k] = {}
    return _docs[k].get(i)


def ball_of(f):
    bs = [o for o in (f or {}).get('o', []) if o['k'] == 'b']
    for conf in ('obs', 'low'):
        b = [o for o in bs if o.get('conf') == conf]
        if b:
            return b[0]
    return None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('result'); ap.add_argument('--out', default='analysis/work/m64/score.json'); a = ap.parse_args()
    text = open(a.result, encoding='utf-8').read()
    t1, t2 = tagged(text, 'truth64-json') or {}, tagged(text, 'truth64-p2-json') or {}
    moments = json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']
    dims = json.load(open(MAPS['a'] + 'field-q1-000000.json', encoding='utf-8'))['dims_assumed']
    res = {}
    for kind in ('a', 'ab'):
        r = {'missing': 0, 'points': 0, 'ok': 0, 'dup': 0, 'merge': 0, 'no': 0, 'unlabelled': 0, 'p2_moments': 0,
             'ball_hit': 0, 'ball_den': 0, 'ball_err': [], 'ball_none': 0}
        for m in moments:
            ans = t1.get(m['id']) or {}
            b = ans.get('ball')
            if b and b.get('kind') == 'pos' and 0 <= b['X'] <= dims['length'] and abs(b['Y']) <= dims['width'] / 2:
                r['ball_den'] += 1
                # 공 검출은 5프레임마다 표본(0.2초)이라 앱처럼 앞뒤 2프레임 안 가장 가까운 표본을 그 순간의 공 점으로 쓴다
                p = next((b for d in (0, -1, 1, -2, 2) if (b := ball_of(frame(kind, m['frame'] + d)))), None)
                if p is None:
                    r['ball_none'] += 1
                else:
                    d = math.hypot(p['X'] - b['X'], p['Y'] - b['Y']); r['ball_err'].append(round(d, 2)); r['ball_hit'] += d < HIT_M
            x = t2.get(m['id'])
            if not x:
                continue
            n = 'n1' if (x['o'] == 1) == (kind == 'ab') else 'n2'
            lab = x['m' + n[1]]
            r['p2_moments'] += 1; r['points'] += x[n] or 0
            for l in lab.values():
                r[l] += 1
            r['unlabelled'] += (x[n] or 0) - len(lab)
            if ans.get('n') is not None:
                r['missing'] += max(0, ans['n'] - sum(l == 'ok' for l in lab.values()) - 2 * sum(l == 'merge' for l in lab.values()))
        r['dup_rate'] = r['dup'] / r['points'] if r['points'] else None
        r['merge_rate'] = r['merge'] / r['points'] if r['points'] else None
        r['ball_rate'] = r['ball_hit'] / r['ball_den'] if r['ball_den'] else None
        r['ball_err_median'] = statistics.median(r['ball_err']) if r['ball_err'] else None
        res[kind] = r
    A, I = res['a'], res['ab']
    cond = None
    if A['points'] and I['points']:
        cond = {'missing': I['missing'] < A['missing'], 'ball': (I['ball_rate'] or 0) > (A['ball_rate'] or 0),
                'dup': I['dup_rate'] <= A['dup_rate'] + 0.01, 'merge': I['merge_rate'] <= A['merge_rate'] + 0.01}
    out = {'A': A, 'AB': I, 'adopt_conditions': cond, 'adopt': all(cond.values()) if cond else None,
           'note': 'adopt = 통합 채택(docs/truth64-rules.md 채택 조건 1–4 모두). 2단계 판정이 없으면 공 지표만 계산'}
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: {kk: v for kk, v in out[k].items() if kk != 'ball_err'} if isinstance(out[k], dict) and k in ('A', 'AB') else out[k] for k in out}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
