"""#23 실제 영상 파생 시점: 1Q 영상(한 시점)을 읽을 때 좌우 반전·잘라내기·시간 오프셋·fps 재표본을 적용해 '가상의 두 번째 시점' B를 만든다.
원본은 읽기만 한다(변환본을 파일로 저장하지 않는다).

검사(이슈 완료 기준 '실제 영상 파생 시점'):
1. 정렬: A와 B의 화면 움직임 신호(0.2초 전 화면과의 차이)를 상관시켜 B의 시작 오프셋을 찾는다. 정답(알고 있는 오프셋)과 1프레임
   (두 fps 중 낮은 쪽) 안이면 맞음. 반전·잘라내기에도 크게 바뀌지 않는 전역 신호다.
2. 좌우 통일: B의 검출은 A의 자동 분석(app/auto/auto-q1-full-*.json) 검출을 B의 프레임 시각에 맞춰 가져와, 반전이면 보드 x를 1−x로 둔다
   (B 화면에서 보정하면 거울상 좌표가 나온다). 후보 {그대로, x 반전, y 반전, 180°}마다 A와 같은 시각 같은 대상의 거리로 고른다.
3. 통합 = 단일: 고른 변환으로 B를 A 좌표에 놓고 같은 시각에 묶는다(같은 종류, MERGE_D 안). 같은 원본 프레임을 보여 준 짝에서
   통합 점 수·대상이 A 단독과 같아야 한다(중복 0). fps 재표본으로 B가 A와 한 프레임 다른 화면을 보여 준 짝은 따로 센다.
한계: B의 검출은 A 검출을 옮긴 것이다(검출기를 다시 돌리지 않았다). 잘라내기는 정렬 신호에만 적용했다(보드 좌표에는 화면 위치가 없다).

    python -m analysis.derive23 run --out analysis/work/sync23/derive-q1.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

VIDEO = 'video/롤롤F.C VS 원스F.C 1Q (26.11.1).mp4'
A_SPAN = 300.0           # A에서 읽는 길이(초): 오프셋 최대 120초 + B 길이 120초 + 여유
B_LEN = 120.0
SMALL = (160, 90)        # 신호용 축소 크기
DIFF_S = 0.2
# (B 시작 = A 시각, B fps, 좌우 반전, 잘라내기 [x0, y0, x1, y1] 비율) — 측정 전에 고정
CASES = [
    (12.34, 30, True, (0.10, 0.05, 0.90, 0.95)),
    (37.28, 20, True, (0.00, 0.00, 1.00, 1.00)),
    (81.90, 30, False, (0.20, 0.10, 0.80, 0.90)),
    (55.55, 50, True, (0.15, 0.00, 0.85, 1.00)),
    (100.01, 25, True, (0.05, 0.10, 0.95, 0.90)),
    (3.70, 20, False, (0.25, 0.20, 0.75, 0.80)),
]
MERGE_D = 0.03           # 보드 좌표에서 같은 대상으로 묶는 거리(한 프레임 움직임 + 여유)
TRANSFORMS = {'same': (1, 1), 'flip_x': (-1, 1), 'flip_y': (1, -1), 'rot180': (-1, -1)}


def read_a(path, span):
    """A의 프레임: (시각, 축소 회색 160×90 원본 비율). 원본만 읽는다."""
    import av
    out_t, out_f = [], []
    with av.open(str(path)) as c:
        st = c.streams.video[0]; st.thread_type = 'AUTO'
        for fr in c.decode(st):
            t = float(fr.pts * st.time_base)
            if t > span:
                break
            g = fr.to_ndarray(format='gray', width=SMALL[0] * 2, height=SMALL[1] * 2)
            out_t.append(t); out_f.append(g)
    return np.array(out_t), np.stack(out_f)


def view_b(a_t, a_f, start, fps, flip, crop, length=B_LEN):
    """B 프레임: B 시각 j/fps에 A의 가장 가까운 프레임을 잘라내고(비율) 반전해 축소한다. 반환 (B 시각, 프레임, 쓴 A 번호)."""
    h, w = a_f.shape[1:]
    x0, y0, x1, y1 = int(crop[0] * w), int(crop[1] * h), int(crop[2] * w), int(crop[3] * h)
    n = int(length * fps)
    bt = np.arange(n) / fps
    idx = np.clip(np.searchsorted(a_t, start + bt), 1, len(a_t) - 1)
    idx = np.where(np.abs(a_t[idx - 1] - (start + bt)) <= np.abs(a_t[idx] - (start + bt)), idx - 1, idx)
    frames = []
    for i in idx:
        g = a_f[i, y0:y1, x0:x1]
        if flip:
            g = g[:, ::-1]
        ys = np.linspace(0, g.shape[0] - 1, SMALL[1]).astype(int); xs = np.linspace(0, g.shape[1] - 1, SMALL[0]).astype(int)
        frames.append(g[np.ix_(ys, xs)].astype(np.float32))
    return bt, np.stack(frames), idx


def motion_signal(t, frames):
    """시각마다 DIFF_S초 전 화면(가장 가까운 프레임)과의 평균 절대 차. 영상마다 0 평균·1 표준편차로 맞춘다."""
    j = np.clip(np.searchsorted(t, t - DIFF_S), 0, len(t) - 1)
    s = np.abs(frames - frames[j]).mean(axis=(1, 2))
    ok = t >= DIFF_S
    s = s[ok]; tt = t[ok]
    return tt, (s - s.mean()) / (s.std() or 1)


def align(a_sig, b_sig, lo=-5.0, hi=A_SPAN - B_LEN + 5, step=0.01):
    """B 시각 τ ↔ A 시각 τ + off. 10 ms 간격으로 정규 상관, 최고점 앞뒤로 포물선 보정. 두 번째 봉우리(±1초 밖)와의 비도 낸다."""
    at, av_ = a_sig; bt, bv = b_sig
    grid = np.arange(lo, hi, step)
    scores = np.full(len(grid), -np.inf)
    for k, off in enumerate(grid):
        q = bt + off
        ok = (q >= at[0]) & (q <= at[-1])
        if ok.sum() < len(bt) * 0.9:
            continue
        a = np.interp(q[ok], at, av_); b = bv[ok]
        scores[k] = float(np.mean((a - a.mean()) * (b - b.mean())) / ((a.std() * b.std()) or 1))
    k = int(np.argmax(scores))
    off = grid[k]
    if 0 < k < len(grid) - 1 and np.isfinite(scores[k - 1]) and np.isfinite(scores[k + 1]):
        y0, y1, y2 = scores[k - 1], scores[k], scores[k + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            off = grid[k] + step * 0.5 * (y0 - y2) / den
    second = np.max(np.where(np.abs(grid - grid[k]) > 1.0, scores, -np.inf))
    return float(off), float(scores[k]), float(second)


def load_objects():
    """A 자동 분석의 프레임별 대상: {프레임 번호: (좌표 구간, [(종류, id, x, y)])}. 관측(det)만 쓴다."""
    out = {}
    for p in sorted((ROOT / 'app/auto').glob('auto-q1-full-*.json')):
        d = json.loads(p.read_text(encoding='utf-8'))
        for seg in d['segments']:
            for fr in seg['frames']:
                objs, nb = [], 0
                for o in fr.get('o', []):
                    if o.get('src') != 'det' or o.get('x') is None:
                        continue
                    oid = o.get('id')
                    if oid is None:            # 공 후보는 id가 없고 한 프레임에 둘일 때가 있다(그 프레임 안 순서로 구별)
                        oid = f'n{nb}'; nb += 1
                    objs.append((o['k'], oid, o['x'], o['y']))
                out[fr['i']] = (seg['coord_seg'], objs)
    return out


def objects_b(objs, a_idx, flip):
    """B 프레임마다 A의 같은 프레임 대상. B 화면에서 보정하면 반전된 영상은 x가 거울상이 된다(B 자신의 좌표)."""
    out = []
    for i in a_idx:
        seg, o = objs.get(int(i), (None, []))
        out.append((int(i), seg, [(k, oid, (1 - x) if flip else x, y) for k, oid, x, y in o]))
    return out


def unify_and_fuse(objs, a_t, b_t, b_objs, off, fps_a=25.0):
    """좌우 통일(4 후보 중 A와 가장 가까운 것) → 같은 시각에 묶기 → A 단독과 비교."""
    pairs = []
    for tb, (ai, seg, ob) in zip(b_t, b_objs):
        ja = int(round((tb + off) * fps_a))          # 같은 경기 시각의 A 프레임(A가 기준)
        if ja not in objs:
            continue
        sa, oa = objs[ja]
        if sa != seg:
            continue
        pairs.append((ja, oa, ob, ai == ja))
    res = {}
    for name, (sx, sy) in TRANSFORMS.items():
        ds = []
        for ja, oa, ob, _ in pairs:
            A = {(k, i): (x, y) for k, i, x, y in oa}
            for k, i, x, y in ob:
                xx = x if sx == 1 else 1 - x
                yy = y if sy == 1 else 1 - y
                if (k, i) in A:
                    ds.append(np.hypot(xx - A[(k, i)][0], yy - A[(k, i)][1]))
        res[name] = float(np.median(ds)) if ds else None
    best = min((v, k) for k, v in res.items() if v is not None)[1]
    sx, sy = TRANSFORMS[best]
    same_count = dup = extra = 0
    q = {'frames': 0, 'equal': 0, 'dup': 0}       # A·B가 서로 다른 원본 프레임을 보여 준 짝(fps 재표본의 시간 양자화)
    pos_err = []
    for ja, oa, ob, same_src in pairs:
        # 같은 경기 시각이라도 fps가 다르면 A·B가 서로 한 프레임 다른 화면을 보여 준다(그 사이 움직임만큼 어긋난다)
        fused = [{'xy': (x, y), 'who': {(k, i)}, 'cams': {'A'}} for k, i, x, y in oa]
        for k, i, x, y in ob:
            p = (x if sx == 1 else 1 - x, y if sy == 1 else 1 - y)
            near = [f for f in fused if 'B' not in f['cams'] and f['who'] and next(iter(f['who']))[0] == k
                    and np.hypot(p[0] - f['xy'][0], p[1] - f['xy'][1]) < MERGE_D]
            if near:
                f = min(near, key=lambda f: np.hypot(p[0] - f['xy'][0], p[1] - f['xy'][1]))
                f['who'].add((k, i)); f['cams'].add('B'); pos_err.append(np.hypot(p[0] - f['xy'][0], p[1] - f['xy'][1]))
            else:
                fused.append({'xy': p, 'who': {(k, i)}, 'cams': {'B'}})
        # 중복: 같은 대상(id)이 통합 점 둘 이상에 있음. 엇묶임: 한 점에 다른 대상 둘
        whos = [w for f in fused for w in f['who']]
        is_dup = len(whos) != len(set(whos)) or any(len(f['who']) > 1 for f in fused)
        if not same_src:
            q['frames'] += 1; q['equal'] += len(fused) == len(oa); q['dup'] += is_dup
            continue
        dup += is_dup
        same_count += len(fused) == len(oa)
        extra += max(0, len(fused) - len(oa))
    return {'orientation': best, 'orientation_median_dist': res, 'frames': len(pairs) - q['frames'], 'fused_equals_single': same_count,
            'other_source_frames': q,
            'dup_frames': dup, 'extra_points': extra, 'pos_err_median': float(np.median(pos_err)) if pos_err else None}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['run'])
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    a_t, a_f = read_a(ROOT / VIDEO, A_SPAN)
    sig_a = motion_signal(a_t, a_f[:, ::2, ::2].astype(np.float32))
    objs = load_objects()
    rows = []
    for start, fps, flip, crop in CASES:
        bt, bf, idx = view_b(a_t, a_f, start, fps, flip, crop)
        off, sc, second = align(sig_a, motion_signal(bt, bf))
        frame_ms = 1000 / min(25, fps)
        u = unify_and_fuse(objs, a_t, bt, objects_b(objs, idx, flip), off)
        rows.append({'start': start, 'fps': fps, 'flip': flip, 'crop': crop, 'offset': round(off, 4), 'err_ms': round((off - start) * 1000, 1),
                     'frame_ms': frame_ms, 'ok': abs(off - start) * 1000 <= frame_ms, 'score': round(sc, 3), 'second': round(second, 3),
                     'orientation_ok': u['orientation'] == ('flip_x' if flip else 'same'), **u})
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    out = {'video': VIDEO, 'cases': rows,
           'summary': {'aligned_ok': sum(r['ok'] for r in rows), 'orientation_ok': sum(r['orientation_ok'] for r in rows), 'n': len(rows),
                       'frames': sum(r['frames'] for r in rows), 'fused_equals_single': sum(r['fused_equals_single'] for r in rows),
                       'dup_frames': sum(r['dup_frames'] for r in rows),
                       'other_source': {k: sum(r['other_source_frames'][k] for r in rows) for k in ('frames', 'equal', 'dup')}}}
    print(json.dumps(out['summary'], ensure_ascii=False))
    if a.out:
        p = ROOT / a.out; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
