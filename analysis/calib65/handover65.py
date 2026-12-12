# #65 빠진 점 채우기 판정용 자동 지표(사람 답 없이). 규칙·문턱은 docs/truth65-rules.md '빠진 점 채우기'(결과 전 고정).
# - 넘겨받는 틈: 같은 B 추적이 'B만 점'(A 화면 밖)이다가 A 점과 묶이거나 그 반대일 때(프레임 차 ≤ GAP_FR), B만 점 위치와 묶인 A 점의 A 위치(aX, aY) 사이 거리.
#   B만 점이 진짜 선수이고 자리가 맞으면 A가 보기 시작한 자리와 이어진다. 새 규칙 점(why 있음 또는 그 프레임 B 카메라가 bridge)과 옛 규칙 점을 따로 낸다.
# - 비율: A 화면 밖 B 점 중 미니맵에 들어간 비율(tintegrate stats의 loss).
# python3 -m analysis.calib65.handover65 --map app/auto/261206_01/v5t3 --stats analysis/work/m65d/tintegrate-stats.json [--out 파일]
import json, glob, math, argparse, statistics

GAP_FR, MIN_N = 12, 30
MED_M, P90_M, MED_SLACK, P90_SLACK = 2.5, 6.0, 0.5, 1.0   # 새 점: 중앙값 ≤ max(2.5, 옛 점 + 0.5), 90% 값 ≤ max(6.0, 옛 점 + 1.0)


def events(frames):
    """frames = [{'i', 'b', 'o'}]. 돌려줌: [(틈 m, 새 규칙 점인가)]."""
    tr = {}   # B 추적 → [(프레임, 종류, 위치, 새 규칙)]
    for fr in frames:
        for o in fr['o']:
            if o.get('k') != 'p' or 'bt' not in o: continue
            if o.get('via') == 'B': tr.setdefault(o['bt'], []).append((fr['i'], 'B', (o['X'], o['Y']), bool(o.get('why')) or fr.get('b') == 'bridge'))
            elif o.get('via') == 'AB': tr.setdefault(o['bt'], []).append((fr['i'], 'AB', (o['aX'], o['aY']), False))
    out = []
    for seq in tr.values():
        seq.sort(key=lambda x: (x[0], x[1]))
        for a, b in zip(seq, seq[1:]):
            if a[1] != b[1] and b[0] - a[0] <= GAP_FR:
                out.append((math.dist(a[2], b[2]), (a if a[1] == 'B' else b)[3]))
    return out


def summary(gaps):
    g = sorted(gaps)
    return {'n': len(g), 'median': round(statistics.median(g), 2), 'p90': round(g[min(len(g) - 1, int(0.9 * len(g)))], 2)} if g else {'n': 0, 'median': None, 'p90': None}


def judge(old, new):
    """새 점 틈이 문턱 안인가. 표본이 MIN_N 미만이면 None(판정 못 함)."""
    if new['n'] < MIN_N: return None
    med = max(MED_M, (old['median'] or 0) + MED_SLACK) if old['n'] >= MIN_N else MED_M
    p90 = max(P90_M, (old['p90'] or 0) + P90_SLACK) if old['n'] >= MIN_N else P90_M
    return new['median'] <= med and new['p90'] <= p90


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--map', required=True); ap.add_argument('--stats'); ap.add_argument('--out'); ap.add_argument('--kept', help="옛 질문 자료(verify65-*.json): 선수 질문의 점이 이 지도에도 있는지(같은 프레임 1 m 안 B만 점)"); a = ap.parse_args()
    frames = [fr for fn in sorted(glob.glob(a.map + '/field-q1-*.json')) for fr in json.load(open(fn, encoding='utf-8'))['frames']]
    ev = events(frames); old, new = summary([g for g, n in ev if not n]), summary([g for g, n in ev if n])
    res = {'map': a.map, 'handover': {'old_rule': old, 'new_rule': new, 'ok': judge(old, new)},
           'b_only': {'points': sum(o.get('via') == 'B' and o['k'] == 'p' for fr in frames for o in fr['o']), 'new_rule': sum(o.get('via') == 'B' and o['k'] == 'p' and (bool(o.get('why')) or fr.get('b') == 'bridge') for fr in frames for o in fr['o'])}}
    if a.kept:
        by = {fr['i']: fr for fr in frames}; qs = [q for q in json.load(open(a.kept, encoding='utf-8'))['questions'] if q['kind'] == 'p']
        res['old_points_kept'] = [sum(any(o.get('via') == 'B' and o['k'] == 'p' and math.dist((o['X'], o['Y']), (q['X'], q['Y'])) <= 1.0 for o in by[q['frame']]['o']) for q in qs), len(qs)]
    if a.stats:
        L = json.load(open(a.stats))['loss']; tot = sum(v for k, v in L.items() if k.startswith('out_'))
        res['out_of_a_view'] = {'b_points': tot, 'on_map': L.get('out_added', 0), 'share': round(L.get('out_added', 0) / tot, 4) if tot else None, 'b_frames_no_cam_persons': L.get('p_nocam', 0)}
    if a.out: json.dump(res, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == '__main__':
    main()
