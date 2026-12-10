# #65 판정 실행기: 경기 하나(analysis/calib65/matches.json)를 통합하고 판정 1–8(docs/truth65-rules.md, 문턱 그대로)을 한 번에 낸다.
# 정답 글(cfg truth)이 없으면 판정 3·4·8은 '정답 필요'로 남긴다. 새 경기는 --half all(조정·판정으로 나누지 않음, 정답 순간 앞뒤 50프레임만 뺌).
# 검증 화면 답(--answers, truth65-json 줄)이 있으면 판정 3·4·8을 그 답으로 계산한다(센 수가 필요 없다).
# 프로젝트 폴더에서 Windows Python: python -m analysis.calib65.judge65 --match ID [--half all|judge|tune] [--skip-build] [--answers 결과 글 파일]
import sys, os, json, glob, argparse
sys.path.insert(0, '.')
sys.path.insert(0, 'analysis/truth64')
import pairjudge as J, balljudge as B, dupgate as D, score as S, counts as CN

JUMP_PP, CHANCE_MAX, BREAK_PP, SHOWN_X, NEAR_X = 0.005, 0.25, 0.02, 1.10, 2.0
# 넘친 점 문턱 = 정답 선수 수 합의 0.9%(사사오입, verdict에서 계산). 26.12.26 1Q는 557명이라 5다


UNKNOWN_MAX, EX_PER_30 = 0.25, 3   # 답으로 계산할 때(docs/truth65-rules.md '사람 확인 줄임')
BALL_OK = {'yes': (0,), 'ga': (0,), 'na': (1,), 'both': (0, 1)}   # 답 → 맞은 후보 번호


def from_answers(qdoc, ans, none):
    """검증 화면 답(truth65-json) → 판정 3·4·8 (값, 기준, 만족). none = 공 점 없는 정답 순간 수 {'a', 'map'}.
    모르겠음은 안전한 쪽(A 단독)으로 센다: 판정 4에서는 넘친 점, 판정 8에서는 A 단독 후보만 맞음.
    답하지 않은 질문이 있거나 모르겠음이 25%를 넘으면 만족 = None."""
    qs, got = qdoc['questions'], ans['answers']
    if ans.get('qid') != qdoc['qid']:
        raise SystemExit(f"답의 질문 번호({ans.get('qid')})가 질문 자료({qdoc['qid']})와 다르다")
    unknown = sum(got.get(q['id']) == 'unknown' for q in qs)
    valid = all(q['id'] in got for q in qs) and unknown <= UNKNOWN_MAX * len(qs)
    c = {k: sum(got.get(q['id']) == k for q in qs if q['kind'] == 'p') for k in ('new', 'dup', 'no', 'unknown')}
    ex, ex_max = c['dup'] + c['no'] + c['unknown'], (EX_PER_30 * qdoc['n_moments'] + 15) // 30
    hit = {'a': 0, 'ab': 0}
    for q in qs:
        if q['kind'] == 'b':
            for k in BALL_OK.get(got.get(q['id']), ()):
                hit[q['src'][k]] += 1
            hit['a'] += got.get(q['id']) == 'unknown' and 'a' in q['src']
    ok = lambda x: x if valid else None
    # 일부만 뽑았으면 센 수 × 전체/뽑은 수를 문턱과 견준다(정수로 계산)
    return {'3_missing': (c['new'], 1, ok(c['new'] >= 1)),
            '4_excess': (ex, ex_max, ok(ex * qdoc['total']['p'] <= ex_max * qdoc['asked']['p'])),
            '8_ball_truth': ((hit['ab'], none['map']), (hit['a'], none['a']), ok(hit['ab'] > hit['a'] and none['map'] < none['a']))}, \
           {'questions': len(qs), 'answered': sum(q['id'] in got for q in qs), 'unknown': unknown, 'players': c, 'ball_hit': hit, 'ball_none': none,
            'total': qdoc['total'], 'asked': qdoc['asked'], 'elapsed_s': ans.get('elapsed_s')}


def verdict(pair, ball, cnt, sc, ans=None):
    """판정 1–8. 값이 없으면(정답 없음) ok = None. ans = from_answers의 판정 3·4·8(있으면 센 수 식 대신 쓴다)."""
    a, m, n = pair['a'], pair['map'], pair['null']
    bn, bn0 = ball['map']['b_near'][0], ball['map']['b_near_null'][0]
    # 사사오입(0.5는 올림). round()는 짝수 쪽으로 가서 500명이면 4.5 → 4가 된다. 0.009 = 9/1000이라 정수로 계산한다
    ex_max = (9 * cnt['truth_players'] + 500) // 1000 if cnt else None
    v = {'1_jump': (m['jump_rate'], a['jump_rate'], m['jump_rate'] <= a['jump_rate'] + JUMP_PP),
         '2_chance': (n['AB_px'], m['AB_px'], m['AB_px'] > 0 and n['AB_px'] / m['AB_px'] <= CHANCE_MAX),
         '3_missing': (cnt['map']['missing'], cnt['A']['missing'], cnt['map']['missing'] < cnt['A']['missing']) if cnt else (None, None, None),
         '4_excess': (cnt['map']['excess'], ex_max, cnt['map']['excess'] <= ex_max) if cnt else (None, None, None),
         '5_ball_break': (ball['map']['break_rate'], ball['A']['break_rate'], ball['map']['break_rate'] <= ball['A']['break_rate'] + BREAK_PP),
         '6_ball_shown': (ball['map']['shown_frames'], ball['A']['shown_frames'], ball['map']['shown_frames'] >= SHOWN_X * ball['A']['shown_frames']),
         '7_ball_near': (bn, bn0, bn is not None and bn0 is not None and bn >= NEAR_X * bn0),
         '8_ball_truth': ((sc['AB']['ball_hit'], sc['AB']['ball_none']), (sc['A']['ball_hit'], sc['A']['ball_none']),
                          sc['AB']['ball_hit'] > sc['A']['ball_hit'] and sc['AB']['ball_none'] < sc['A']['ball_none']) if sc else (None, None, None)}
    if ans:
        v.update(ans)
    oks = [x[2] for x in v.values()]
    return {'judgments': {k: {'value': x[0], 'ref': x[1], 'ok': x[2]} for k, x in v.items()},
            'adopt': None if any(o is None for o in oks) and all(o is not False for o in oks) else all(oks)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--match', default='261206_01'); ap.add_argument('--half', choices=('all', 'judge', 'tune'), default='all')
    ap.add_argument('--skip-build', action='store_true'); ap.add_argument('--out')
    ap.add_argument('--answers', help='검증 화면 결과 글 파일(truth65-json 줄). 주면 판정 3·4·8을 답으로 계산한다')
    ap.add_argument('--questions', help='질문 자료(기본 app/dev/verify65-<경기>.json)')
    a, extra = ap.parse_known_args()   # 나머지 옵션은 tintegrate로 넘긴다(예: --b-far 3 --in-view)
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'matches.json'), encoding='utf-8'))[a.match]
    out, null = cfg['out'], os.path.join(cfg['work'], 'null')
    if not a.skip_build:
        from analysis.calib65 import tintegrate as T
        T.main(['--match', a.match] + extra)
        T.main(['--match', a.match, '--out', null, '--shift', str(D.SHIFT), '--stats', os.path.join(cfg['work'], 'null-stats.json')] + extra)
    cam = json.load(open(cfg['cam_a'], encoding='utf-8'))['cam']
    moments = json.load(open(cfg['moments'], encoding='utf-8'))['moments'] if cfg.get('moments') and os.path.exists(cfg['moments']) else []
    truth = [m['frame'] for m in moments]
    a_only = {fr['i']: [(o['X'], o['Y']) for o in fr['o'] if o['k'] == 'p'] for fn in sorted(glob.glob(cfg['v5'] + '/field-q1-*.json')) for fr in json.load(open(fn, encoding='utf-8'))['frames']}
    status = {fr['i']: fr.get('b') for fr in J.frames(out, a.half, truth)}
    pair = {'a': J.stats(cfg['v5'], a.half, truth, cam, a_only, status), 'map': J.stats(out, a.half, truth, cam, a_only), 'null': J.stats(null, a.half, truth, cam, a_only)}
    A = {fr['i']: fr for fr in J.frames(cfg['v5'], a.half, truth)}; M = {fr['i']: fr for fr in J.frames(out, a.half, truth)}
    players = {i: [(o['X'], o['Y']) for o in fr['o'] if o['k'] == 'p'] for i, fr in A.items()}
    ball = {'A': B.stats(A, players), 'map': B.stats(M, players)}
    cnt = sc = None
    if moments and cfg.get('truth') and os.path.exists(cfg['truth']):
        S.MAPS.update({'a': cfg['v5'].rstrip('/') + '/', 'ab': out.rstrip('/') + '/'}); S._docs.clear()
        t1 = S.tagged(open(cfg['truth'], encoding='utf-8').read(), 'truth64-json')
        dims = json.load(open(sorted(glob.glob(cfg['v5'] + '/field-q1-*.json'))[0], encoding='utf-8'))['dims_assumed']
        cnt = {'truth_players': sum(t1[m['id']]['n'] for m in moments), 'A': CN.counts(t1, moments, 'a'), 'map': CN.counts(t1, moments, 'ab')}; sc = S.score(moments, t1, dims)
        for k in ('A', 'AB'): sc[k].pop('ball_err', None)
    ans = info = None
    if a.answers:
        from analysis.calib65 import verify65 as V
        S.MAPS.update({'a': cfg['v5'].rstrip('/') + '/', 'ab': out.rstrip('/') + '/'}); S._docs.clear()
        none = {k: sum(V.ball_at(kind, f) is None for f in truth) for k, kind in (('a', 'a'), ('map', 'ab'))}
        ans, info = from_answers(json.load(open(a.questions or f'app/dev/verify65-{a.match}.json', encoding='utf-8')),
                                 S.tagged(open(a.answers, encoding='utf-8').read(), 'truth65-json'), none)
    res = {'match': a.match, 'half': a.half, 'map': out, **verdict(pair, ball, cnt, sc, ans), 'answers': info, 'pair': pair, 'ball': ball, 'counts': cnt, 'ball_truth': sc}
    if cfg.get('limit'):
        res['limit'] = cfg['limit']
    if cfg.get('tuning_data'):   # 규칙을 이 경기에 맞춰 고쳤다. 판정 값은 참고이고 채택 근거가 아니다
        res['would_pass'], res['adopt'] = res['adopt'], None
        res['note'] = '조정에 쓴 경기라 채택 판정이 아니다(docs/truth65-rules.md). 채택은 새 2시점 경기에서 정한다'
    json.dump(res, open(a.out or os.path.join(cfg['work'], f'judge65-{a.match}-{a.half}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: res.get(k) for k in ('match', 'half', 'adopt', 'would_pass', 'note', 'judgments')}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
