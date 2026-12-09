# #64 A+B 통합 경기장 좌표: A 고정본 보드(v5)에 B 프레임별 카메라(btrack.json)로 B 선수·공을 더한다 → app/auto/261206_01/v5i/
# 프레임 격자 = A 25fps(v5와 같음). A 프레임 i의 B 프레임 = sync23 구간 offset으로 (i/25 - offset)*25 반올림.
# - B 카메라를 받은 프레임(how = seed·line·players)만 쓴다. 나머지는 A 그대로, 프레임에 b='불확실'(카메라 못 맞춤) 또는 'none'(B 영상 없음).
# - 선수: A 점과 B 발 점(경기장 ±2 m 안)을 R m 안에서 헝가리안 짝. 짝 = B 위치(via AB), B만 = 추가(via B, 프레임 사이 1.5 m 안이면 같은 key), A만 = 그대로(via A).
#   B 카메라는 A 선수에 맞춘 것이라 짝지은 B 위치는 A와 독립이 아니다. 통합의 이득은 A에 없는 B 선수·공이다.
# - 공: B 공(점수 ≥ BALL_MIN, 경기장 안 가장 높은 점수)이 있으면 B(via B), 없으면 A 공.
# 프로젝트 폴더에서 Windows Python: integrate.py [--r 2.0] [--out app/auto/261206_01/v5i]
import sys, os, json, glob, argparse
import numpy as np
from scipy.optimize import linear_sum_assignment
sys.path.insert(0, '.')
from analysis.board_export import load_chunks
from analysis.calib64 import btrack as T
from analysis import field_ptz as F

V5 = 'app/auto/261206_01/v5'
B_DIR = 'analysis/work/full/261206_01_B/q1'
OK = ('seed', 'line', 'players')
PITCH_PAD, BALL_MIN, KEEP_M = 2.0, 0.3, 1.5
# B만 점 규칙(정답 순간을 보기 전, v1 통합 분포로 정함 2026-12-09): v1에서 B만 점이 B 확정 프레임당 7.2개, 그중 18%가 A 점 2 m 안(중복), 22%가 10 m 밖(외삽 오차).
# - A 점 어디서든 B_FAR m 넘게 떨어져야 새 선수로 본다(가까우면 같은 선수를 두 번 찍은 것).
# - 그 프레임 B 카메라가 흰 선 확정(seed·line)이거나, A 선수 짝 STRONG_PAIRS개 이상이고 점이 짝 범위(+HULL_PAD m) 안: 짝 밖으로 외삽하면 수 m 틀린다(검증 최대 2.4–6 m).
# - 같은 key로 B_MIN_RUN프레임(0.5초) 이상 이어져야 한다(한 프레임 오검출·튐 제외).
B_FAR, STRONG_PAIRS, HULL_PAD, B_MIN_RUN = 3.0, 8, 3.0, 13
# A 영상 기준 짝(--g, 2026-12-09 중복 회차 뒤): A 카메라는 높이 3.26 m라 먼 쪽에서 세로 1 px이 깊이 약 1 m다. A 점의 깊이가 5–12 m 틀려 r m 짝을 놓치고 같은 선수가 B만 점으로 또 들어갔다.
# 그래서 경기장 거리 r m 안이거나 A 영상에서 키의 g배 안이면 짝으로 본다(비용 = 둘 중 작은 비율). g = 0이면 예전과 같다.
HEIGHT = 1.7


def b_frame(i, segs):
    t = i / 25
    for s in segs:
        bt = t - s['offset']
        if s['src_start'] <= bt < s['src_end']:
            return round(bt * 25)
    return None


def px_ratio(cam_a, Pa, P):
    """A 영상 기준 거리(len(Pa) × len(P)): B 점을 A 영상에 투영한 자리 ↔ A 점 발 자리 px / 그 A 점의 1.7 m 키 px. 화면 밖·투영 불가는 inf."""
    R = np.full((len(Pa), len(P)), np.inf)
    q = [F.project(cam_a, (float(x), float(y), 0.0)) for x, y in P]
    for i, (x, y) in enumerate(Pa):
        f, t = F.project(cam_a, (float(x), float(y), 0.0)), F.project(cam_a, (float(x), float(y), HEIGHT))
        if not f or not t or abs(f[1] - t[1]) < 1e-6: continue
        for j, u in enumerate(q):
            if u and 0 <= u[0] <= F.W and 0 <= u[1] <= F.H:
                R[i, j] = np.hypot(f[0] - u[0], f[1] - u[1]) / abs(f[1] - t[1])
    return R


def b_dets(sub, cls):
    out = {}
    for f in load_chunks(os.path.join(B_DIR, sub)):
        cands = [c for m in f['modes'].values() for c in m['candidates'] if c['raw_class'] == cls]
        out[f['index']] = [(c['bbox_px'], c['score']) for c in cands]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--r', type=float, default=2.5); ap.add_argument('--g', type=float, default=0.0); ap.add_argument('--shift', type=int, default=0); ap.add_argument('--out', default='app/auto/261206_01/v5i')
    ap.add_argument('--btrack', default='analysis/work/m64/btrack.json'); ap.add_argument('--stats', default='analysis/work/m64/integrate-stats.json'); a = ap.parse_args()
    bt = json.load(open(a.btrack)); C = bt['C']; cams = bt['frames']
    cam_a = json.load(open('analysis/calib64/calib-A-export.json', encoding='utf-8'))['cam']
    segs = json.load(open('app/auto/sync23-261206_01.json', encoding='utf-8'))['quarter']['videos'][1]['segments']
    persons = b_dets('persons', 'person')
    balls = b_dets('ball', 'sports_ball') if os.path.isdir(os.path.join(B_DIR, 'ball')) else {}
    os.makedirs(a.out, exist_ok=True)
    st = {'frames': 0, 'b_ok': 0, 'b_uncertain': 0, 'b_none': 0, 'A': 0, 'AB': 0, 'B': 0, 'ball_A': 0, 'ball_B': 0, 'AB_px': 0}
    prevB, next_id, docs, runs = [], 0, [], {}
    files = sorted(glob.glob(V5 + '/field-q1-*.json'))
    # --shift N(우연 짝 표본, 판정용): 선수 점을 N프레임 뒤(없으면 앞) A 점으로 바꿔 통합한다. 미니맵으로 쓰지 않는다
    later = {fr['i']: [o for o in fr['o'] if o['k'] == 'p'] for fn in files for fr in json.load(open(fn, encoding='utf-8'))['frames']} if a.shift else {}
    for fn in files:
        doc = json.load(open(fn, encoding='utf-8')); docs.append((fn, doc))
        hw, L = doc['dims_assumed']['width'] / 2, doc['dims_assumed']['length']
        for fr in doc['frames']:
            st['frames'] += 1
            i = fr['i']; j = b_frame(i, segs); cam = cams.get(str(j)) if j is not None else None
            Ao = [o for o in fr['o'] if o['k'] == 'p']; rest = [o for o in fr['o'] if o['k'] != 'p']
            if a.shift: Ao = [dict(o) for o in later.get(i + a.shift) or later.get(i - a.shift) or []]; fr['o'] = Ao + rest
            if j is None or cam is None or cam['how'] not in OK:
                fr['b'] = 'none' if j is None else '불확실'
                st['b_none' if j is None else 'b_uncertain'] += 1
                for o in Ao: o['via'] = 'A'
                prevB = []
                continue
            st['b_ok'] += 1; fr['b'] = cam['how']
            cam = {**cam, 'C': C}
            bx = [(b, s) for b, s in persons.get(j, []) if s >= .3]
            P = T.back(cam, np.array([[(b[0] + b[2]) / 2, b[3]] for b, _ in bx]).reshape(-1, 2))
            inside = np.isfinite(P).all(1) & (P[:, 0] > -PITCH_PAD) & (P[:, 0] < L + PITCH_PAD) & (np.abs(P[:, 1]) < hw + PITCH_PAD)
            P = P[inside]
            Pa = np.array([[o['X'], o['Y']] for o in Ao]).reshape(-1, 2)
            used_a, used_b = set(), set()
            if len(Pa) and len(P):
                D = np.linalg.norm(Pa[:, None] - P[None], axis=2)
                cost = D / a.r
                if a.g > 0: cost = np.minimum(cost, px_ratio(cam_a, Pa, P) / a.g)
                r, c = linear_sum_assignment(np.minimum(cost, 1e6))
                for ra, cb in zip(r, c):
                    if cost[ra, cb] < 1:
                        o = Ao[ra]; o['aX'], o['aY'] = o['X'], o['Y']; o['X'], o['Y'] = round(float(P[cb, 0]), 2), round(float(P[cb, 1]), 2)
                        o['via'] = 'AB'; used_a.add(ra); used_b.add(cb)
                        if D[ra, cb] >= a.r: o['pm'] = 'px'; st['AB_px'] += 1
            for k, o in enumerate(Ao):
                if k not in used_a: o['via'] = 'A'
            newB = []
            strong = cam['how'] in ('seed', 'line')
            Pm = P[sorted(used_b)] if used_b else np.zeros((0, 2))
            if not strong and cam.get('pairs', 0) >= STRONG_PAIRS and len(Pm):
                lo, hi = Pm.min(0) - HULL_PAD, Pm.max(0) + HULL_PAD
            else:
                lo = hi = None
            for cb in range(len(P)):
                if cb in used_b: continue
                p = P[cb]; key = None
                if len(Pa) and np.min(np.linalg.norm(Pa - p, axis=1)) <= B_FAR: continue
                if not strong and (lo is None or not ((p >= lo).all() and (p <= hi).all())): continue
                if prevB:
                    d = [np.hypot(*(p - q)) for q, _ in prevB]; m = int(np.argmin(d))
                    if d[m] < KEEP_M: key = prevB.pop(m)[1]
                if key is None: key = f'B:{next_id}'; next_id += 1
                newB.append((p, key)); runs[key] = runs.get(key, 0) + 1
                Ao.append({'k': 'p', 'key': key, 'X': round(float(p[0]), 2), 'Y': round(float(p[1]), 2), 'via': 'B'})
            prevB = newB
            bb = [(b, s) for b, s in balls.get(j, []) if s >= BALL_MIN]
            if bb:
                Q = T.back(cam, np.array([[(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] for b, _ in bb]))
                ok = [k for k in range(len(bb)) if np.isfinite(Q[k]).all() and -PITCH_PAD < Q[k, 0] < L + PITCH_PAD and abs(Q[k, 1]) < hw + PITCH_PAD]
                if ok:
                    k = max(ok, key=lambda k: bb[k][1])
                    rest = [o for o in rest if o['k'] != 'b'] + [{'k': 'b', 'X': round(float(Q[k, 0]), 2), 'Y': round(float(Q[k, 1]), 2), 'conf': 'obs', 'via': 'B'}]
            st['ball_B'] += sum(1 for o in rest if o['k'] == 'b' and o.get('via') == 'B')
            st['ball_A'] += sum(1 for o in rest if o['k'] == 'b' and o.get('via') != 'B')
            fr['o'] = Ao + rest
    for fn, doc in docs:
        for fr in doc['frames']:
            fr['o'] = [o for o in fr['o'] if o.get('via') != 'B' or o['k'] != 'p' or runs.get(o['key'], 0) >= B_MIN_RUN]
            for o in fr['o']:
                if o['k'] == 'p': st[o['via']] += 1
        doc['data_version'] = 'auto-board-v5i-AB'
        doc['label'] = 'EXPERIMENT: A fixed camera + B (auto-tracking) per-frame camera fitted to A players; dev metric only'
        doc['integration'] = {'r_m': a.r, 'g_height': a.g, 'b_only': {'far_m': B_FAR, 'strong_pairs': STRONG_PAIRS, 'hull_pad_m': HULL_PAD, 'min_run': B_MIN_RUN}, 'b_ok_how': list(OK), 'note': 'via A = A only, AB = matched (B position, A position in aX/aY), B = B only. b = B camera status per frame; 불확실 = B camera not fitted (A only).'}
        json.dump(doc, open(os.path.join(a.out, os.path.basename(fn)), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    ix = json.load(open(V5 + '/index.json', encoding='utf-8')); ix['integration'] = 'A+B (#64)'
    json.dump(ix, open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(st, open(a.stats, 'w'), indent=1)
    print(st)


if __name__ == '__main__':
    main()
