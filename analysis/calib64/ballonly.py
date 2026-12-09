# #64 공만 통합: 선수 점은 A 단독(v5) 그대로, 공만 B를 더한다 → app/auto/261206_01/v5b/
# - A 공이 있는 프레임은 A 공 그대로다. B 공(통합 v5i의 via B)은 앞뒤 NEAR프레임 안에 A 공이 없을 때만 넣는다.
#   A·B 공을 한 프레임 간격으로 섞으면 보정 차이(중앙값 0.8 m)가 초속 40 m 넘는 이동으로 잡혀 앱이 다른 공으로 보고 끊는다(조정용 절반: 끊김 8.4% → 17.5%).
#   NEAR 기본 10 = 앱이 공을 잇는 간격(field_view.mjs MOTION.ballGap). 그 안에서는 앱이 이미 A 공을 보이거나 잇는다.
# WSL python3(표준 라이브러리만), 프로젝트 폴더에서: python3 analysis/calib64/ballonly.py [--near 10] [--out app/auto/261206_01/v5b]
import os, json, glob, argparse

V5, V5I = 'app/auto/261206_01/v5', 'app/auto/261206_01/v5i'


def merge(a_frames, i_frames, near):
    """A 프레임 목록(그대로 고쳐 씀)에 B 공을 더한다. 더한 수를 돌려준다."""
    has_a = {fr['i'] for fr in a_frames if any(o['k'] == 'b' for o in fr['o'])}
    b_ball = {fr['i']: o for fr in i_frames for o in fr['o'] if o['k'] == 'b' and o.get('via') == 'B'}
    status = {fr['i']: fr.get('b') for fr in i_frames}
    n = 0
    for fr in a_frames:
        i = fr['i']
        if status.get(i): fr['b'] = status[i]
        if i in b_ball and not any(i + d in has_a for d in range(-near, near + 1)):
            fr['o'].append(dict(b_ball[i])); n += 1
    return n


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--near', type=int, default=10); ap.add_argument('--out', default='app/auto/261206_01/v5b'); a = ap.parse_args()
    files = sorted(glob.glob(V5 + '/field-q1-*.json'))
    docs = [json.load(open(fn, encoding='utf-8')) for fn in files]
    i_frames = [fr for fn in files for fr in json.load(open(os.path.join(V5I, os.path.basename(fn)), encoding='utf-8'))['frames']]
    n = merge([fr for d in docs for fr in d['frames']], i_frames, a.near)
    os.makedirs(a.out, exist_ok=True)
    for fn, doc in zip(files, docs):
        doc['data_version'] = 'auto-board-v5b-ball'
        doc['label'] = 'EXPERIMENT: A fixed camera players + ball from B (auto-tracking) where A has no ball nearby'
        doc['integration'] = {'ball_only': True, 'near_frames': a.near, 'note': 'players = A only (v5). ball via B = B ball added when no A ball within near_frames. b = B camera status per frame.'}
        json.dump(doc, open(os.path.join(a.out, os.path.basename(fn)), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    ix = json.load(open(V5 + '/index.json', encoding='utf-8')); ix['integration'] = 'A + B ball (#64)'
    json.dump(ix, open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print({'b_ball_added': n, 'near': a.near, 'out': a.out})


if __name__ == '__main__':
    main()
