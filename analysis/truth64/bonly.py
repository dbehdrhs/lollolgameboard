# #64 2단계(줄임) 자료: 정답 순간에서 통합(v5i)에만 있는 점(via B)과 그 순간의 나머지 점(팀 색) → app/dev/truth64-bonly.json
# 두 지도의 차이는 이 점들뿐이다(나머지는 같은 추적 key, 위치만 최대 2.3 m 다름). 그래서 사람은 이 점들만 판정한다(docs/truth64-rules.md).
# WSL python3(표준 라이브러리만): python3 analysis/truth64/bonly.py
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score as S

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


def main():
    ms = json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']
    teams = json.load(open(TEAMS, encoding='utf-8'))['teams']
    out, n_a = [], 0
    for m in ms:
        A = [o for o in S.frame('a', m['frame'])['o'] if o['k'] == 'p']; n_a += len(A)
        I = [o for o in S.frame('ab', m['frame'])['o'] if o['k'] == 'p']
        keys = {str(o['key']) for o in A}
        b = [o for o in I if str(o['key']) not in keys]
        if b:
            out.append({'id': m['id'], 'frame': m['frame'],
                        'others': [[o['X'], o['Y'], team(teams, o, m['frame'])] for o in I if str(o['key']) in keys],
                        'b': [{'key': o['key'], 'X': o['X'], 'Y': o['Y']} for o in sorted(b, key=lambda o: str(o['key']))]})
    doc = {'note': '통합에만 있는 점(B만). others = 같은 순간 통합 지도의 나머지 점(A와 같은 추적, 팀 색). a_points = 30순간 A 단독 점 수 합',
           'a_points': n_a, 'moments': out}
    json.dump(doc, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(n_a, [(x['id'], len(x['b'])) for x in out])


if __name__ == '__main__':
    main()
