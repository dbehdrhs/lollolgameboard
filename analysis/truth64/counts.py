# #65 정답 30순간 선수 수 지표: 사람이 센 선수 수 n(1단계 정답)과 지도의 선수 점 수를 비교한다.
# 빠진 선수 = Σ max(0, n − 점 수), 넘친 점 = Σ max(0, 점 수 − n). 넘친 점은 중복이나 선수 아닌 점이다.
# WSL python3(표준 라이브러리만), 프로젝트 폴더에서: python3 analysis/truth64/counts.py <정답 글 파일> --map <지도 폴더>
import sys, os, json, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score as S


def counts(t1, moments, kind):
    miss = exc = pts = 0
    for m in moments:
        n = t1[m['id']]['n']; p = sum(1 for o in (S.frame(kind, m['frame']) or {'o': []})['o'] if o['k'] == 'p')
        miss += max(0, n - p); exc += max(0, p - n); pts += p
    return {'missing': miss, 'excess': exc, 'points': pts}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('result'); ap.add_argument('--map', required=True); a = ap.parse_args()
    S.MAPS['ab'] = a.map.rstrip('/') + '/'
    t1 = S.tagged(open(a.result, encoding='utf-8').read(), 'truth64-json')
    moments = json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']
    print(json.dumps({'truth_players': sum(t1[m['id']]['n'] for m in moments), 'A': counts(t1, moments, 'a'), 'map': counts(t1, moments, 'ab')}))


if __name__ == '__main__':
    main()
