# #64 2단계(줄임) 자료: 정답 순간에서 통합(v5i)에만 있는 점(via B)과 그 순간의 나머지 점(팀 색) → app/dev/truth64-bonly.json
# 두 지도의 차이는 이 점들뿐이다(나머지는 같은 추적 key, 위치만 최대 2.3 m 다름). 그래서 사람은 이 점들만 판정한다(docs/truth64-rules.md).
# 점마다 A·B 영상 위 발 위치(px = 화면 비율 0–1)도 넣는다. 정답 화면이 영상 위 링으로 보이고 누르게 한다(앱의 선수 선택처럼).
# - A 영상: A 고정 카메라(analysis/calib64/calib-A-export.json)로 투영. 짝지은 점은 A가 본 위치(aX, aY)를 쓴다.
# - B 영상: 그 B 프레임 카메라(analysis/work/m64/btrack.json)로 투영. 화면 밖이면 null.
# WSL python3(표준 라이브러리만): python3 analysis/truth64/bonly.py
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, '.')
import score as S
from analysis import field_ptz as F

TEAMS = 'app/auto/261206_01/teams-q1.json'
OUT = 'app/dev/truth64-bonly.json'


def team(teams, o, frame):
    a = teams.get(str(o['key']))
    if not a:
        return 'unknown'
    if a['team'] == 'split':
        s = next((x for x in a.get('segments', []) if x['from'] <= frame <= x['to']), None)
        return s['team'] if s else 'unknown'
    return a['team']


def b_frame(i, segs):   # analysis/calib64/integrate.py와 같은 식
    t = i / 25
    for s in segs:
        bt = t - s['offset']
        if s['src_start'] <= bt < s['src_end']:
            return round(bt * 25)
    return None


def px(cam, X, Y):
    q = F.project(cam, (X, Y, 0.0)) if cam else None
    return [round(q[0] / F.W, 4), round(q[1] / F.H, 4)] if q and 0 <= q[0] <= F.W and 0 <= q[1] <= F.H else None


def main():
    ms = json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']
    teams = json.load(open(TEAMS, encoding='utf-8'))['teams']
    cam_a = json.load(open('analysis/calib64/calib-A-export.json', encoding='utf-8'))['cam']
    bt = json.load(open('analysis/work/m64/btrack.json'))
    segs = json.load(open('app/auto/sync23-261206_01.json', encoding='utf-8'))['quarter']['videos'][1]['segments']
    out, n_a = [], 0
    for m in ms:
        A = [o for o in S.frame('a', m['frame'])['o'] if o['k'] == 'p']; n_a += len(A)
        I = [o for o in S.frame('ab', m['frame'])['o'] if o['k'] == 'p']
        keys = {str(o['key']) for o in A}
        b = [o for o in I if str(o['key']) not in keys]
        if b:
            j = b_frame(m['frame'], segs); cb = bt['frames'].get(str(j))
            cam_b = {**cb, 'C': bt['C']} if cb else None
            pa = lambda o: px(cam_a, o.get('aX', o['X']), o.get('aY', o['Y']))
            out.append({'id': m['id'], 'frame': m['frame'], 'b_frame': j,
                        'others': [[o['X'], o['Y'], team(teams, o, m['frame']), pa(o), px(cam_b, o['X'], o['Y'])] for o in I if str(o['key']) in keys],
                        'b': [{'key': o['key'], 'X': o['X'], 'Y': o['Y'], 'pa': pa(o), 'pb': px(cam_b, o['X'], o['Y'])} for o in sorted(b, key=lambda o: str(o['key']))]})
    doc = {'note': '통합에만 있는 점(B만). others = 같은 순간 통합 지도의 나머지 점 [X, Y, 팀, A 영상 px, B 영상 px](A와 같은 추적). pa·pb = 영상 위 발 위치(화면 비율). a_points = 30순간 A 단독 점 수 합',
           'a_points': n_a, 'moments': out}
    json.dump(doc, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(n_a, [(x['id'], len(x['b'])) for x in out])


if __name__ == '__main__':
    main()
