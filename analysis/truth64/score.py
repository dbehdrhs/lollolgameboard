# #64 판정 채점(docs/truth64-rules.md): 사람 결과 글(truth64-json, truth64-p2b-json 줄)과 미니맵 자료(A 단독 v5, 통합 v5i, 2단계 점 truth64-bonly.json) → 지표·채택 여부.
# WSL python3(표준 라이브러리만): python3 analysis/truth64/score.py <결과 글 파일> [--out analysis/work/m64/score.json] [--ab <통합 쪽 지도 폴더>]
import sys, json, math, argparse, statistics

MAPS = {'a': 'app/auto/261206_01/v5/', 'ab': 'app/auto/261206_01/v5i/'}
HIT_M = 5.0
NO_MAX = 4   # 조건 5: B만 '선수 아님' 상한(중복·합침과 같은 1%p: (442 + 11) × 1% = 4.5)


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


def score(moments, t1, dims, ball_window=(0, -1, 1, -2, 2)):
    """공 지표(채택 조건 2). 두 방식 각각 공 맞춤·공 점 없음·오차."""
    res = {}
    for kind in ('a', 'ab'):
        r = {'ball_hit': 0, 'ball_den': 0, 'ball_err': [], 'ball_none': 0}
        for m in moments:
            b = (t1.get(m['id']) or {}).get('ball')
            if not (b and b.get('kind') == 'pos' and 0 <= b['X'] <= dims['length'] and abs(b['Y']) <= dims['width'] / 2):
                continue
            r['ball_den'] += 1
            p = None
            for d in ball_window:
                p = ball_of(frame(kind, m['frame'] + d))
                if p:
                    break
            if p is None:
                r['ball_none'] += 1
            else:
                e = math.hypot(p['X'] - b['X'], p['Y'] - b['Y']); r['ball_err'].append(round(e, 2)); r['ball_hit'] += e < HIT_M
        r['ball_rate'] = r['ball_hit'] / r['ball_den'] if r['ball_den'] else None
        r['ball_err_median'] = statistics.median(r['ball_err']) if r['ball_err'] else None
        res[kind] = r
    return {'A': res['a'], 'AB': res['ab'], 'ball': (res['ab']['ball_rate'] or 0) > (res['a']['ball_rate'] or 0)}


def players(t1, p2b, bonly):
    """선수 조건 1·3·4를 통합에만 있는 점(B만) 판정으로 정한다(docs/truth64-rules.md '2단계 줄임').
    두 지도의 나머지 점은 같은 추적이라 판정이 같다고 보고, 차이만 센다.
    - 조건 1: 순간마다 줄어든 빠진 선수 = min(새 선수 + 2×두 명 이상, max(0, 정답 선수 수 − A 점 수)). A 점이 저마다 한 명 이하를 대신한다고 본다(A 합침이 있으면 줄어든 수는 그보다 작을 수 있다).
    - 조건 5: '선수 아님' ≤ '새 선수' 그리고 ≤ NO_MAX.
    - 조건 3·4: A 단독의 중복·합침 수를 모르므로 가장 불리한 경우(A 0개)로 본다. 통합 비율 = B만 중복(합침) / (A 점 + B만 점) ≤ 1%p면 A 값이 무엇이든 만족한다."""
    n_a, cnt, per = bonly['a_points'], {'new': 0, 'dup': 0, 'merge': 0, 'no': 0, 'unlabelled': 0}, {}
    gain = 0
    for x in bonly['moments']:
        lab = p2b.get(x['id']) or {}
        c = {k: sum(lab.get(o['key']) == k for o in x['b']) for k in ('new', 'dup', 'merge', 'no')}
        c['unlabelled'] = sum(o['key'] not in lab for o in x['b'])
        for k in cnt: cnt[k] += c[k]
        n = (t1.get(x['id']) or {}).get('n')
        room = max(0, n - len(x['others'])) if n is not None else 0
        g = min(c['new'] + 2 * c['merge'], room); gain += g
        per[x['id']] = {**c, 'truth_n': n, 'a_points': len(x['others']), 'missing_reduced': g}
    n_b = sum(len(x['b']) for x in bonly['moments'])
    dup_rate, merge_rate = cnt['dup'] / (n_a + n_b), cnt['merge'] / (n_a + n_b)
    # 조건 5(PM 2026-12-09, 사용자 2단계 답 전): 더한 가짜 점이 되찾은 선수보다 많지 않고, 1%p(4개) 이하
    cond = None if cnt['unlabelled'] else {'missing': gain > 0, 'dup': dup_rate <= 0.01, 'merge': merge_rate <= 0.01,
                                           'not_player': cnt['no'] <= cnt['new'] and cnt['no'] <= NO_MAX}
    return {'b_points': n_b, 'a_points': n_a, **cnt, 'missing_reduced': gain, 'dup_rate_worst': dup_rate, 'merge_rate_worst': merge_rate,
            'per_moment': per, 'conditions': cond}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('result'); ap.add_argument('--out', default='analysis/work/m64/score.json')
    ap.add_argument('--ab', help="통합 쪽 지도 폴더(기본 v5i). 공만 통합 v5b의 공 지표를 잴 때 쓴다. 2단계 점(truth64-bonly.json)은 v5i 것이라 선수 조건은 v5i일 때만 뜻이 있다")
    a = ap.parse_args()
    if a.ab: MAPS['ab'] = a.ab.rstrip('/') + '/'
    text = open(a.result, encoding='utf-8').read()
    t1, p2b = tagged(text, 'truth64-json') or {}, tagged(text, 'truth64-p2b-json') or {}
    moments = json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']
    dims = json.load(open(MAPS['a'] + 'field-q1-000000.json', encoding='utf-8'))['dims_assumed']
    bonly = json.load(open('app/dev/truth64-bonly.json', encoding='utf-8'))
    ball = score(moments, t1, dims)
    # 공 표본 규칙(앞뒤 2프레임)은 통합 자료와 같은 커밋에 덧붙였다. 덧붙이기 전 규칙('그 프레임만')의 값도 함께 낸다
    fo = score(moments, t1, dims, ball_window=(0,))
    pl = players(t1, p2b, bonly) if p2b else None
    cond = {'ball': ball['ball'], **pl['conditions']} if pl and pl['conditions'] else None
    out = {'ball': ball, 'ball_frame_only': fo, 'players': pl, 'adopt_conditions': cond, 'adopt': all(cond.values()) if cond else None,
           'note': 'adopt = 통합 채택(docs/truth64-rules.md 채택 조건 1–5, 2단계 줄임). 2단계 판정이 없거나 덜 됐으면 공 지표만'}
    json.dump(out, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    brief = json.loads(json.dumps(out))
    for k in ('ball', 'ball_frame_only'):
        for kk in ('A', 'AB'): brief[k][kk].pop('ball_err', None)
    print(json.dumps(brief, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
