# #65 검증 화면 질문 자료: 정답 순간에서 두 지도(A 단독, 통합)가 다른 곳만 뽑는다 → app/dev/verify65-<경기>.json
# 규칙은 docs/truth65-rules.md '사람 확인 줄임'(결과 전 고정). 화면은 app/dev/verify65.html?match=<경기>, 계산은 judge65.py.
# WSL python3(표준 라이브러리만), 프로젝트 폴더에서: python3 -m analysis.calib65.verify65 --match ID
import sys, os, json, math, random, hashlib, argparse
sys.path.insert(0, '.')
sys.path.insert(0, 'analysis/truth64')
import score as S, bonly as BO
from analysis import field_ptz as F

SAME_BALL_M, BOTH_M, HIT_M, CAP, SEED = 2.0, 10.0, 5.0, 20, 65
WINDOW = (0, -1, 1, -2, 2)


def ball_at(kind, i):
    for d in WINDOW:
        b = S.ball_of(S.frame(kind, i + d))
        if b:
            return b
    return None


def raw(cam, X, Y):
    """화면 밖이어도 화면 비율 좌표를 준다(가장자리 화살표·5 m 타원용). 카메라 뒤면 None."""
    q = F.project(cam, (X, Y, 0.0)) if cam else None
    return [round(q[0] / F.W, 4), round(q[1] / F.H, 4)] if q else None


def ring(cam, X, Y, r=HIT_M, n=24):
    pts = [raw(cam, X + r * math.cos(2 * math.pi * k / n), Y + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    return pts if all(pts) else None   # 일부가 카메라 뒤면 타원이 찢어지므로 그리지 않는다


def ga_is_a(match, mid):
    return random.Random(f'{match}:{mid}').random() < 0.5


def sample(P, B, cap=CAP, seed=SEED):
    """상한을 넘으면 고정 시드로 뽑는다. 선수·공 비율은 유지(사사오입)."""
    if len(P) + len(B) <= cap:
        return P, B
    n = len(P) + len(B); n_p = (2 * cap * len(P) + n) // (2 * n)
    rnd = random.Random(seed)
    ip = sorted(rnd.sample(range(len(P)), n_p)); ib = sorted(rnd.sample(range(len(B)), cap - n_p))
    return [P[i] for i in ip], [B[i] for i in ib]


def build(match, cfg):
    S.MAPS.update({'a': cfg['v5'].rstrip('/') + '/', 'ab': cfg['out'].rstrip('/') + '/'}); S._docs.clear()
    ms = json.load(open(cfg['moments'], encoding='utf-8'))['moments']
    teams = json.load(open(os.path.join(os.path.dirname(cfg['v5'].rstrip('/')), 'teams-q1.json'), encoding='utf-8'))['teams']
    cam_a = json.load(open(cfg['cam_a'], encoding='utf-8'))['cam']
    bt = json.load(open(cfg['btrack']))
    sync = json.load(open(cfg['sync'], encoding='utf-8'))
    segs = next(v for v in sync['quarter']['videos'] if v['id'] == 'B')['segments']
    dims = json.load(open(S.MAPS['a'] + 'field-q1-000000.json', encoding='utf-8'))['dims_assumed']
    P, B, removed = [], [], []
    for m in ms:
        i = m['frame']
        A = [o for o in S.frame('a', i)['o'] if o['k'] == 'p']; I = [o for o in S.frame('ab', i)['o'] if o['k'] == 'p']
        ka, ki = {str(o['key']) for o in A}, {str(o['key']) for o in I}
        removed += [(m['id'], k) for k in sorted(ka - ki)]
        j = BO.b_frame(i, segs); cb = bt['frames'].get(str(j)); cam_b = {**cb, 'C': bt['C']} if cb else None
        pa = lambda o: BO.px(cam_a, o.get('aX', o['X']), o.get('aY', o['Y']))
        pb = lambda o: BO.px(cam_b, o['X'], o['Y'])
        base = {'moment': m['id'], 'frame': i, 'match_t': m['match_t'], 'b_frame': j}
        both = [o for o in I if str(o['key']) in ka]
        others = [[o['X'], o['Y'], BO.team(teams, o, i), pa(o), pb(o)] for o in both]
        for o in sorted((o for o in I if str(o['key']) not in ka), key=lambda o: str(o['key'])):
            near = min(both, key=lambda q: math.hypot(q['X'] - o['X'], q['Y'] - o['Y']), default=None)
            P.append({**base, 'kind': 'p', 'key': o['key'], 'X': o['X'], 'Y': o['Y'], 'pa': pa(o), 'pb': pb(o), 'pa_raw': raw(cam_a, o['X'], o['Y']),
                      'near': near and {'X': near['X'], 'Y': near['Y'], 'pa': pa(near), 'pb': pb(near), 'd': round(math.hypot(near['X'] - o['X'], near['Y'] - o['Y']), 1)},
                      'others': [x for q, x in zip(both, others) if q is not near]})
        ba, bi = ball_at('a', i), ball_at('ab', i)
        if (ba or bi) and not (ba and bi and math.hypot(ba['X'] - bi['X'], ba['Y'] - bi['Y']) <= SAME_BALL_M):
            src = [k for k, b in (('a', ba), ('ab', bi)) if b]
            if len(src) == 2 and not ga_is_a(match, m['id']):
                src.reverse()
            cands = [{'X': b['X'], 'Y': b['Y'], 'pa': BO.px(cam_a, b['X'], b['Y']), 'pb': BO.px(cam_b, b['X'], b['Y']),
                      'ea': ring(cam_a, b['X'], b['Y']), 'eb': ring(cam_b, b['X'], b['Y'])} for b in ({'a': ba, 'ab': bi}[k] for k in src)]
            B.append({**base, 'kind': 'b', 'src': src, 'cands': cands, 'others': others,
                      'allow_both': len(cands) == 2 and math.hypot(cands[0]['X'] - cands[1]['X'], cands[0]['Y'] - cands[1]['Y']) <= BOTH_M})
    if removed:
        raise SystemExit(f'통합이 A 점을 뺐다(전제 깨짐, 판정 3·4를 답으로 낼 수 없다): {removed}')
    total = {'p': len(P), 'b': len(B)}
    P, B = sample(P, B)
    qs = [{'id': f'{q["kind"].upper()}{n:02d}', **q} for qq in (P, B) for n, q in enumerate(qq, 1)]
    doc = {'schema': 'lollolfc-verify65/1', 'match': match, 'sync': '/' + cfg['sync'], 'dims': dims, 'n_moments': len(ms), 'total': total,
           'asked': {'p': len(P), 'b': len(B)}, 'questions': qs}
    if cfg.get('app_match'):
        doc['app_match'] = cfg['app_match']   # 앱 경기 목록의 id(돌아가기 링크)
    doc['qid'] = hashlib.sha1(json.dumps(qs, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]
    return doc


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--match', default='261206_01'); ap.add_argument('--out')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'matches.json'), encoding='utf-8'))[a.match]
    doc = build(a.match, cfg)
    out = a.out or f'app/dev/verify65-{a.match}.json'
    json.dump(doc, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(out, doc['qid'], doc['total'], doc['asked'], [(q['id'], q['moment'], q.get('src')) for q in doc['questions']])


if __name__ == '__main__':
    main()
