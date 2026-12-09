# #66 경기 서랍(대시보드) 자료: 흩어진 지표 파일을 app/auto/dashboard.json 하나로 모은다. 화면(app/match_drawer.mjs)은 이 파일만 읽는다.
# analysis/work/는 서버가 내보내지 않아서 화면이 직접 읽을 수 없다. 자료가 없는 지표는 null로 두고 화면이 '안 잼'으로 보인다(0이나 빈칸으로 두지 않는다).
# 경기마다 잰 방법이 다른 지표는 섞지 않는다(docs/design/page-structure-66.md 3절).
# WSL python3(표준 라이브러리만), 프로젝트 폴더에서: python3 analysis/dashboard_export.py [--out app/auto/dashboard.json]
import os, json, glob, time, argparse

DEFAULT = {'id': 'lollolfc-wons-2026-11-01', 'title': '원스FC 경기 · 2026.11.01', 'v5': 'app/auto-v5', 'quality': 'analysis/work/quality/quality.json'}
EMPTY = {'players_on_pitch': None, 'ball_pos': None, 'ball_jumps': None, 'field_calibrated': None, 'player_jump': None, 'ball_shown': None, 'ball_truth': None}


def load(path):
    try:
        return json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return None


def day(path):
    return time.strftime('%Y-%m-%d', time.localtime(os.path.getmtime(path))) if path and os.path.exists(path) else None


def generated(folder):
    fs = sorted(glob.glob(folder + '/field-q*-*.json'))
    return (load(fs[0]) or {}).get('generated') if fs else None


def span(vals):
    return [min(vals), max(vals)] if vals else None


def default_match():
    q = load(DEFAULT['quality']); qs = list((q or {}).get('quarters', {}).values())
    m = dict(EMPTY)
    if qs:
        m.update(players_on_pitch=span([x['players']['per_frame_on_pitch'] for x in qs]),
                 ball_pos=span([x['ball']['track_22']['obs'] + x['ball']['track_22']['est'] for x in qs]),
                 ball_jumps=span([x['ball']['track_22']['jumps_over_40'] for x in qs]),
                 field_calibrated=span([x['field']['calibrated'] for x in qs]))
    has = bool(glob.glob(DEFAULT['v5'] + '/field-q*-*.json'))
    return {'id': DEFAULT['id'], 'title': DEFAULT['title'], 'quarters': len(qs) or 4, 'views': 1, 'state': 'done' if has else 'none', 'metrics': m,
            'updated': {'data': generated(DEFAULT['v5']), 'metrics': day(DEFAULT['quality'])}, 'sources': [DEFAULT['quality']] if qs else []}


def two_view(m, cfg):
    """카메라 2대 경기: 통합 판정 실행기(judge65) 출력에서 A 단독 대 통합 값을 가져온다."""
    path = os.path.join(cfg['work'], f"judge65-{m['id']}-all.json") if cfg else None
    j = load(path) if path else None
    out = dict(EMPTY); state = 'done' if m.get('data') else 'none'
    if j:
        g, bt = j['judgments'], j.get('ball_truth')
        out.update(player_jump={'a': g['1_jump']['ref'], 'map': g['1_jump']['value']}, ball_shown={'a': g['6_ball_shown']['ref'], 'map': g['6_ball_shown']['value']},
                   ball_truth=bt and {'a': bt['A']['ball_hit'], 'map': bt['AB']['ball_hit'], 'den': bt['AB']['ball_den']})
        state = {True: 'merged', False: 'a_only', None: 'wait'}[j['adopt']]
    return state, out, path if j else None, bool(j and j.get('note'))


def build():
    ms = (load('app/auto/matches.json') or {}).get('matches', [])
    cfgs = load('analysis/calib65/matches.json') or {}
    rows = [default_match()]
    for m in ms:
        views = max((q.get('views', 1) for q in m['quarters']), default=1)
        state, metrics, src, pre = two_view(m, cfgs.get(m['id'])) if views > 1 else ('done' if m.get('data') else 'none', dict(EMPTY), None, False)
        folder = cfgs.get(m['id'], {}).get('out') or f"app/auto/{m['id']}/v5"
        rows.append({'id': m['id'], 'title': m.get('title', m['id']), 'quarters': len(m['quarters']), 'views': views, 'state': state, 'metrics': metrics,
                     'pre_judgment': pre, 'updated': {'data': generated(folder), 'metrics': day(src)}, 'sources': [src] if src else []})
    return {'schema': 'lollolfc-dashboard/1', 'generated': time.strftime('%Y-%m-%d'), 'matches': rows}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default='app/auto/dashboard.json')
    a = ap.parse_args()
    doc = build()
    json.dump(doc, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(a.out, [(r['id'], r['state'], {k: v for k, v in r['metrics'].items() if v is not None}) for r in doc['matches']])


if __name__ == '__main__':
    main()
