"""#23 실제 2시점(261206_01) 정렬: 편집본 컷 후보와 구간별 오디오 offset, 고정본 흔들림.

  python.exe -u -m analysis.sync23 probe        # 두 영상 스트림 정보 → work/sync23/probe.json
  python.exe -u -m analysis.sync23 video        # 편집본 프레임 차이, 고정본 흔들림 → work/sync23/video-*.npz
  python.exe -u -m analysis.sync23 segments     # 컷 후보 + 구간별 offset → work/sync23/segments.json
  python.exe -u -m analysis.sync23 cutcheck     # 화면 컷과 소리 offset이 바뀌는 시각 비교 → work/sync23/cut-check.json
  python.exe -m analysis.sync23 export         # 확인 화면 자료 → app/auto/sync23-261206_01.json
  python.exe -m analysis.sync23 matches        # app/auto/sync23-*.json → 경기 목록 app/auto/matches.json(메인 화면 여러 경기, 개발 설정)

경기 시간 = 기준(고정본 WIZZ6811) 영상 시각. 편집본 시각 s의 경기 시간 = s + offset(그 구간).
원본은 읽기만 하고, 오디오·프레임은 메모리에서만 다룬다. 디스크에는 작은 특징값과 표만 남는다.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
VID = ROOT / 'video/261206_01'
REF = VID / 'WIZZ6811.MOV'
EDT = VID / '롤롤F.C VS 양천구 30대 상비군 1Q (26.12.26).mp4'
OUT = ROOT / 'analysis/work/sync23'
SR = 8000                 # 오디오 분석 표본률
ENV_HZ = 200              # 거친 탐색용 소리 세기 변화 표본률(5 ms)


def _streams(path):
    import av
    with av.open(str(path)) as c:
        v = c.streams.video[0]
        a = c.streams.audio[0] if c.streams.audio else None
        info = {
            'file': str(path.relative_to(ROOT)), 'bytes': path.stat().st_size,
            'container_duration_s': c.duration / 1e6 if c.duration else None,
            'video': {'codec': v.codec_context.name, 'w': v.width, 'h': v.height,
                      'avg_fps': float(v.average_rate) if v.average_rate else None,
                      'frames': v.frames, 'start_s': float(v.start_time * v.time_base) if v.start_time is not None else None,
                      'time_base': str(v.time_base)},
        }
        if a:
            info['audio'] = {'codec': a.codec_context.name, 'rate': a.rate, 'channels': a.channels,
                             'start_s': float(a.start_time * a.time_base) if a.start_time is not None else None}
    return info


def probe():
    OUT.mkdir(parents=True, exist_ok=True)
    res = {'ref': _streams(REF), 'edt': _streams(EDT)}
    (OUT / 'probe.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False, indent=1))


def load_audio(path):
    """mono SR Hz float32 파형과 첫 표본의 시각(초, 영상과 같은 시계)."""
    import av
    with av.open(str(path)) as c:
        st = c.streams.audio[0]
        rs = av.AudioResampler(format='flt', layout='mono', rate=SR)
        parts, t0 = [], None
        for fr in c.decode(st):
            if t0 is None:
                t0 = float(fr.pts * fr.time_base)
            for o in rs.resample(fr):
                parts.append(o.to_ndarray().reshape(-1))
        for o in rs.resample(None):
            parts.append(o.to_ndarray().reshape(-1))
    return np.concatenate(parts).astype(np.float32), t0


def envelope(x):
    """5 ms 칸의 로그 에너지 증가분(소리 시작). 정규화해 상관에 쓴다."""
    n = SR // ENV_HZ
    m = len(x) // n
    e = np.log1p(1e4 * (x[:m * n].reshape(m, n) ** 2).mean(1))
    d = np.maximum(np.diff(e, prepend=e[0]), 0)
    return d.astype(np.float32)


def ncc_full(ref, q):
    """q를 ref 전체에 미끄러뜨린 정규화 상관(FFT). 길이 len(ref)-len(q)+1."""
    from scipy.signal import fftconvolve
    q = (q - q.mean()) / (q.std() + 1e-9)
    num = fftconvolve(ref, q[::-1], mode='valid')
    L = len(q)
    c1 = np.convolve(ref, np.ones(L), mode='valid')
    c2 = np.convolve(ref * ref, np.ones(L), mode='valid')
    sd = np.sqrt(np.maximum(c2 / L - (c1 / L) ** 2, 1e-12))
    return num / (L * sd)


def video():
    """편집본: 64x36 회색 프레임 차이(컷 후보). 고정본: 2초마다 160x90 위상상관 이동(흔들림)."""
    import av
    import cv2
    OUT.mkdir(parents=True, exist_ok=True)
    with av.open(str(EDT)) as c:
        st = c.streams.video[0]
        st.thread_type = 'AUTO'
        ts, diff, hist, prev, ph = [], [], [], None, None
        for fr in c.decode(st):
            g = fr.to_ndarray(width=64, height=36, format='gray').astype(np.float32)
            h = cv2.calcHist([g.astype(np.uint8)], [0], None, [32], [0, 256]).ravel()
            h /= h.sum() + 1e-9
            ts.append(float(fr.pts * fr.time_base))
            diff.append(0.0 if prev is None else float(np.abs(g - prev).mean()))
            hist.append(0.0 if ph is None else float(0.5 * np.abs(h - ph).sum()))
            prev, ph = g, h
            if len(ts) % 5000 == 0:
                print('edt', len(ts), ts[-1], flush=True)
    np.savez(OUT / 'video-edt.npz', t=np.array(ts), diff=np.array(diff), hist=np.array(hist))
    print('edt frames', len(ts))
    with av.open(str(REF)) as c:
        st = c.streams.video[0]
        st.thread_type = 'AUTO'
        ts, sh, resp, d1, base, prev = [], [], [], [], None, None
        win = cv2.createHanningWindow((160, 90), cv2.CV_32F)
        n = 0
        for fr in c.decode(st):
            t = float(fr.pts * fr.time_base)
            g = fr.to_ndarray(width=160, height=90, format='gray').astype(np.float32)
            d1.append(0.0 if prev is None else float(np.abs(g - prev).mean()))
            prev = g
            if n % 60 == 0:
                if base is None:
                    base = g
                (dx, dy), r = cv2.phaseCorrelate(base, g, win)
                ts.append(t)
                sh.append((dx, dy))
                resp.append(r)
            n += 1
            if n % 5000 == 0:
                print('ref', n, t, flush=True)
    np.savez(OUT / 'video-ref.npz', t=np.array(ts), shift=np.array(sh), resp=np.array(resp), diff=np.array(d1))
    print('ref frames', n)


CUT_RATIO, CUT_DIFF = 3.0, 6.0   # 프레임 차이 / 주변 25프레임 중앙값, 절대 차이(0–255)
WIN2_S = 4.0            # 구간 안 창(겹치지 않음). 겹치면 같은 소리가 여러 창에 들어가 우연한 정점이 '연속'으로 보인다
FINE_S = 2.0            # 미세 단계 탐색 폭(거친 offset ±)
SIDE_S = 0.1            # 둘째 정점은 ±100 ms 밖에서
AGREE_S = 0.02          # 창 하나의 정점이 구간 offset과 같다고 보는 폭
AUTO = {'coarse_ratio': 1.2, 'fine_ratio': 1.5, 'win_agree': 5, 'win_frac': 0.5}
SPLIT_GAIN = 1.15       # 숨은 컷: 좌·우 따로 맞춘 정점 합이 한 offset 정점의 이 배 이상
SPLIT_MIN_WIN = 3       # 숨은 컷 양쪽 최소 창 수


def cuts_from_video():
    from scipy.ndimage import median_filter
    d = np.load(OUT / 'video-edt.npz')
    t, df = d['t'], d['diff']
    sc = df / (median_filter(df, size=25) + 1.0)
    idx = np.where((sc > CUT_RATIO) & (df > CUT_DIFF))[0]
    return [{'t': round(float(t[i]), 3), 'frame': int(i), 'diff': round(float(df[i]), 1),
             'ratio': round(float(sc[i]), 1), 'kind': 'video'} for i in idx], float(t[-1]) + 0.04


def peak_stats(c, step_s):
    k = int(np.nanargmax(c))
    w = int(SIDE_S / step_s)
    m = np.ones(len(c), bool)
    m[max(0, k - w):k + w + 1] = False
    second = float(np.nanmax(c[m])) if m.any() else 0.0
    return k, float(c[k]), float(c[k] / second) if second > 0 else float('inf')


def top_peaks(c, k=3, sep=0.5):
    """곡선의 상위 k 정점 위치(서로 sep초 이상 떨어짐)."""
    c = c.copy()
    w = int(sep * ENV_HZ)
    out = []
    for _ in range(k):
        j = int(np.argmax(c))
        if not np.isfinite(c[j]) or c[j] <= 0:
            break
        out.append(j)
        c[max(0, j - w):j + w + 1] = -np.inf
    return out


def coarse_curve(ref_e, edt_e, a, b, off_min, n_off, peaks=None):
    """구간 창들의 소리 세기 NCC를 offset 축(off_min + i/ENV_HZ)에 맞춰 더한다. peaks(목록)를 주면 창마다 상위 3 정점 offset을 담는다."""
    tot, n = np.zeros(n_off), 0
    W = int(WIN2_S * ENV_HZ)
    for s in np.arange(a, b - WIN2_S + 1e-9, WIN2_S):
        i0 = int(round(s * ENV_HZ))
        q = edt_e[i0:i0 + W]
        if len(q) < W or q.std() < 1e-6:
            continue
        c = ncc_full(ref_e, q)                       # 기준 시작 j: offset = j/ENV_HZ - s
        j0 = int(round((off_min + s) * ENV_HZ))       # offset 축 0번이 가리키는 기준 j
        lo, hi = max(0, -j0), min(n_off, len(c) - j0)
        if hi > lo:
            seg = np.maximum(c[j0 + lo:j0 + hi], 0)
            tot[lo:hi] += seg
            n += 1
            if peaks is not None:
                peaks.append([off_min + (lo + j) / ENV_HZ for j in top_peaks(seg)])
    return tot, n


FAR_TOL = 0.05          # 거친 후보 offset 묶음 폭(초)
FAR_SPLIT_GAIN = 1.3    # 미세 탐색 폭(±FINE_S) 밖 후보로 좌우를 나눈 점수 합이 한 offset 점수의 이 배 이상이면 숨은 컷


def far_candidates(peaks, off_c):
    """창별 거친 정점에서 off_c ±FINE_S 밖 후보 offset(지지 창 수 ≥ SPLIT_MIN_WIN), 지지 많은 순 3개."""
    flat = sorted(p for row in peaks for p in row if abs(p - off_c) > FINE_S)
    out, i = [], 0
    while i < len(flat):
        j = i
        while j + 1 < len(flat) and flat[j + 1] - flat[i] <= FAR_TOL:
            j += 1
        grp = flat[i:j + 1]
        cen = float(np.median(grp))
        sup = sum(any(abs(p - cen) <= FAR_TOL for p in row) for row in peaks)
        if sup >= SPLIT_MIN_WIN:
            out.append((sup, cen))
        i = j + 1
    return [c for _, c in sorted(out, reverse=True)[:3]]


def window_scores(ref_w, edt_w, starts, offs, half=0.05):
    """창 × 후보 offset마다 ±half 안 GCC-PHAT 최댓값."""
    r = int(half * SR)
    S_ = np.zeros((len(starts), len(offs)))
    for i, s in enumerate(starts):
        q = edt_w[int(s * SR):int((s + WIN2_S) * SR)]
        for j, o in enumerate(offs):
            lo = int(round((s + o) * SR)) - r
            if lo < 0 or lo + 2 * r + len(q) > len(ref_w):
                continue
            seg = ref_w[lo:lo + 2 * r + len(q)]
            n = 1 << int(np.ceil(np.log2(len(seg) + len(q))))
            X = np.fft.rfft(seg, n) * np.conj(np.fft.rfft(q, n))
            S_[i, j] = float(np.fft.irfft(X / (np.abs(X) + 1e-9), n)[:2 * r + 1].max())
    return S_


def far_split(S_):
    """점수 행렬에서 (k, 이득, 왼쪽 후보, 오른쪽 후보): 창 k 앞뒤를 서로 다른 후보로 맞춘 합 / 한 후보 합."""
    n, m = S_.shape
    single = S_.sum(0).max()
    cs = np.cumsum(S_, 0)
    best = None
    for k in range(SPLIT_MIN_WIN, n - SPLIT_MIN_WIN + 1):
        L, R = cs[k - 1], cs[-1] - cs[k - 1]
        for a in range(m):
            for b in range(m):
                if a != b and (best is None or L[a] + R[b] > best[0]):
                    best = (L[a] + R[b], k, a, b)
    if best is None or single <= 0:
        return None
    return best[1], best[0] / single, best[2], best[3]


def fine_curves(ref_w, edt_w, a, b, off_c):
    """off_c ±FINE_S에서 창별 GCC-PHAT 곡선(8 kHz 표본 간격). 행 = 창, 열 = offset."""
    r = int(FINE_S * SR)
    rows, starts = [], []
    for s in np.arange(a, b - WIN2_S + 1e-9, WIN2_S):
        q = edt_w[int(s * SR):int((s + WIN2_S) * SR)]
        lo = int(round((s + off_c) * SR)) - r
        if lo < 0 or lo + 2 * r + len(q) > len(ref_w):
            continue
        seg = ref_w[lo:lo + 2 * r + len(q)]
        n = 1 << int(np.ceil(np.log2(len(seg) + len(q))))
        X = np.fft.rfft(seg, n) * np.conj(np.fft.rfft(q, n))
        cc = np.fft.irfft(X / (np.abs(X) + 1e-9), n)[:2 * r + 1]
        rows.append(cc.astype(np.float32))
        starts.append(float(s))
    return np.array(rows), starts


def fit(F, off_c):
    """창 곡선 묶음 F의 합으로 offset과 점수."""
    tot = F.sum(0)
    k, pk, ratio = peak_stats(tot, 1 / SR)
    off = off_c - FINE_S + k / SR
    per = [off_c - FINE_S + int(np.argmax(f)) / SR for f in F]
    agree = sum(abs(p - off) <= AGREE_S for p in per)
    return off, pk, ratio, agree


def align(ref_w, edt_w, cuts, end):
    """화면 컷으로 나눈 구간마다 offset. 숨은 컷(소리만 바뀜)이면 더 나눈다. (segs, cuts, off_min, off_max)"""
    cuts = [dict(c) for c in cuts]
    ref_e, edt_e = envelope(ref_w), envelope(edt_w)
    ref_len = len(ref_w) / SR
    off_min, off_max = -end, ref_len                  # 두 영상이 조금이라도 겹치는 모든 offset
    n_off = int((off_max - off_min) * ENV_HZ)
    bounds = [0.0] + [c['t'] for c in cuts] + [end]
    segs, queue = [], list(zip(bounds[:-1], bounds[1:]))
    while queue:
        a, b = queue.pop(0)
        peaks = []
        C, nwin = coarse_curve(ref_e, edt_e, a, b, off_min, n_off, peaks)
        sg = {'src_start': round(a, 3), 'src_end': round(b, 3), 'len_s': round(b - a, 2), 'windows': nwin,
              'method': 'audio-env-sum+gcc-phat-sum', 'offset': None, 'status': 'uncertain'}
        if nwin == 0:
            sg['why'] = 'too_short'
            segs.append(sg)
            continue
        kc, _, cratio = peak_stats(C, 1 / ENV_HZ)
        off_c = off_min + kc / ENV_HZ
        F, starts = fine_curves(ref_w, edt_w, a, b, off_c)
        if len(F) == 0:
            sg.update(coarse_offset=round(off_c, 3), coarse_ratio=round(cratio, 2), why='out_of_ref')
            segs.append(sg)
            continue
        # 숨은 컷(큰 offset 차): 미세 탐색 폭 밖 후보가 여러 창에서 나오면, 좌우를 다른 후보로 맞추는 편이 나은지 본다
        far = far_candidates(peaks, off_c)
        if far and len(starts) >= 2 * SPLIT_MIN_WIN:
            offs = [off_c] + far
            fs = far_split(window_scores(ref_w, edt_w, starts, offs))
            if fs is not None and fs[1] >= FAR_SPLIT_GAIN:
                t_split = round(starts[fs[0]], 2)
                if a + 1 < t_split < b - 1:
                    cuts.append({'t': t_split, 'kind': 'audio_step', 'pm_s': WIN2_S, 'gain': round(fs[1], 3),
                                 'offsets': [round(offs[fs[2]], 3), round(offs[fs[3]], 3)]})
                    queue[:0] = [(a, t_split), (t_split, b)]
                    continue
        off, pk, fratio, agree = fit(F, off_c)
        # 숨은 컷: 창 경계 k에서 좌우를 따로 맞춘 정점 합이 크게 늘면 나눈다
        # PHAT 정점 폭은 1표본이라 몇 ms 차이도 '다른 정점'이 된다 → ±AGREE_S 최댓값으로 편 곡선끼리 비교
        best = None
        if len(F) >= 2 * SPLIT_MIN_WIN:
            from scipy.ndimage import maximum_filter1d
            cs = np.cumsum(F, 0)
            wid = 2 * int(AGREE_S * SR) + 1
            pk_w = float(maximum_filter1d(cs[-1], wid).max())
            for k in range(SPLIT_MIN_WIN, len(F) - SPLIT_MIN_WIN + 1):
                L, R = cs[k - 1], cs[-1] - cs[k - 1]
                gain = (maximum_filter1d(L, wid).max() + maximum_filter1d(R, wid).max()) / pk_w
                if gain >= SPLIT_GAIN and abs(int(np.argmax(L)) - int(np.argmax(R))) / SR > AGREE_S:
                    if best is None or gain > best[1]:
                        best = (k, gain)
        if best is not None:
            k = best[0]
            t_split = round(starts[k], 2)            # 경계는 창 단위(±WIN2_S)로만 안다
            if a + 1 < t_split < b - 1:
                cuts.append({'t': t_split, 'kind': 'audio_step', 'pm_s': WIN2_S, 'gain': round(best[1], 3)})
                queue[:0] = [(a, t_split), (t_split, b)]
                continue
        ok = (cratio >= AUTO['coarse_ratio'] and fratio >= AUTO['fine_ratio'] and agree >= AUTO['win_agree']
              and agree / len(F) >= AUTO['win_frac'])
        per = np.array([off_c - FINE_S + int(np.argmax(f)) / SR for f in F])
        near = per[np.abs(per - off) <= AGREE_S]
        sg['spread_ms'] = round(float(np.percentile(near, 75) - np.percentile(near, 25)) * 1000, 1) if len(near) >= 2 else None
        sg.update(offset=round(off, 4), coarse_offset=round(off_c, 3), coarse_ratio=round(cratio, 2),
                  fine_ratio=round(fratio, 2), win_agree=agree, win_n=len(F), score=round(agree / len(F), 2),
                  status='auto' if ok else 'uncertain')
        segs.append(sg)
    segs.sort(key=lambda x: x['src_start'])
    cuts.sort(key=lambda c: c['t'])
    prev = None
    for sg in segs:                       # 편집은 순서를 바꾸지 않는다는 가정: offset이 줄면 의심
        if sg['status'] == 'auto':
            if prev is not None and sg['offset'] < prev - AGREE_S:
                sg['status'], sg['why'] = 'uncertain', 'offset_decrease'
            prev = sg['offset']
    return segs, cuts, off_min, off_max


def segments():
    cuts, end = cuts_from_video()
    ref_w, _ = load_audio(REF)
    edt_w, _ = load_audio(EDT)
    ref_len = len(ref_w) / SR
    segs, cuts, lo_off, hi_off = align(ref_w, edt_w, cuts, end)
    covered = sorted((sg['src_start'] + sg['offset'], sg['src_end'] + sg['offset'])
                     for sg in segs if sg['status'] == 'auto')
    gaps, cur = [], 0.0
    for x0, x1 in covered:
        if x0 - cur > 0.04:
            gaps.append([round(cur, 3), round(x0, 3)])
        cur = max(cur, x1)
    if ref_len - cur > 0.04:
        gaps.append([round(cur, 3), round(ref_len, 3)])
    res = {'meta': {'ref': str(REF.relative_to(ROOT)), 'edt': str(EDT.relative_to(ROOT)),
                    'offset_def': 'match_time(=ref 영상 시각) = edt 영상 시각 + offset',
                    'cut_rule': f'frame diff/median25 > {CUT_RATIO} and diff > {CUT_DIFF} (64x36 gray)',
                    'auto_rule': f'{WIN2_S}s 겹치지 않는 창 곡선 합. 자동 = {AUTO}, 창 일치 ±{AGREE_S}s; 숨은 컷 = 좌우 정점 합 {SPLIT_GAIN}배(±{FINE_S}s 안) 또는 {FAR_SPLIT_GAIN}배(밖 후보) 이상, 양쪽 {SPLIT_MIN_WIN}창 이상; offset 감소면 불확실',
                    'off_range': [lo_off, hi_off], 'ref_len_s': ref_len, 'edt_len_s': end},
           'cuts': cuts, 'segments': segs, 'ref_gaps_auto': gaps}
    (OUT / 'segments.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    for sg in segs:
        print(f"{sg['src_start']:8.2f}–{sg['src_end']:8.2f} ({sg['len_s']:6.1f}s) off={sg['offset']} c={sg.get('coarse_offset')} "
              f"cr={sg.get('coarse_ratio')} fr={sg.get('fine_ratio')} agree={sg.get('win_agree')}/{sg.get('win_n')} iqr={sg.get('spread_ms')}ms {sg['status']} {sg.get('why', '')}")
    print('ref gaps (auto 구간 밖):', gaps)


# 사용자 확인 대표 장면(사람 확인 전 2026-12-07 고정, 자동 구간을 본 뒤 고름): 서로 다른 구간, 컷에서 10초 이상 떨어진 B 시각.
# 1 = 가장 긴 첫 구간(0–639초), 2 = 가장 짧은 구간(725–758초, 33초), 3 = 두 번째로 긴 구간(908–1104초).
SCENES = [{'edt_s': 300.0, 'why': '첫 구간(가장 김)'}, {'edt_s': 740.0, 'why': '가장 짧은 구간'},
          {'edt_s': 1000.0, 'why': '두 번째로 긴 구간'}]
APP_OUT = ROOT / 'app/auto/sync23-261206_01.json'


def export():
    res = json.loads((OUT / 'segments.json').read_text(encoding='utf-8'))
    probe_ = json.loads((OUT / 'probe.json').read_text(encoding='utf-8'))
    m = res['meta']
    segs = [{'src_start': g['src_start'], 'src_end': g['src_end'], 'offset': g['offset'], 'method': g['method'],
             'status': 'auto' if g['status'] == 'auto' and g['offset'] is not None else 'uncertain',
             'score': g.get('score')} for g in res['segments']]
    quarter = {'q': 1, 'ref': 'A', 'videos': [
        {'id': 'A', 'file': m['ref'].replace('\\', '/'), 'fps': probe_['ref']['video']['avg_fps'], 'duration': m['ref_len_s'],
         'segments': [{'src_start': 0, 'src_end': m['ref_len_s'], 'offset': 0, 'method': 'ref', 'status': 'ref'}]},
        {'id': 'B', 'file': m['edt'].replace('\\', '/'), 'fps': probe_['edt']['video']['avg_fps'], 'duration': m['edt_len_s'],
         'segments': segs}]}
    near = [(sc['edt_s'], c['t']) for sc in SCENES for c in res['cuts'] if abs(sc['edt_s'] - c['t']) < 10]
    if near:
        raise SystemExit(f'대표 장면이 컷과 10초 안: {near}')
    out = {'match_id': '261206_01', 'source': f"analysis/sync23 segments ({m['auto_rule']})",
           'quarter': quarter, 'cuts': [{'t': c['t'], 'kind': c['kind']} for c in res['cuts']],
           'scenes': SCENES, 'ref_gaps_auto': res['ref_gaps_auto']}
    APP_OUT.parent.mkdir(parents=True, exist_ok=True)
    APP_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(APP_OUT, len(segs), 'segments', len(out['cuts']), 'cuts')


def cut_check():
    """화면 컷마다 앞뒤 3초를 0.5초 창(0.1초 간격)으로 훑어 앞·뒤 구간 offset 중 소리가 맞는 쪽이 바뀌는 시각을 찾는다."""
    res = json.loads((OUT / 'segments.json').read_text(encoding='utf-8'))
    ref_w, _ = load_audio(REF)
    edt_w, _ = load_audio(EDT)
    segs = [g for g in res['segments'] if g['offset'] is not None]
    rows = []
    for c in res['cuts']:
        before = next((g for g in segs if g['src_end'] == c['t']), None)
        after = next((g for g in segs if g['src_start'] == c['t']), None)
        if not before or not after:
            continue
        L, r = int(0.5 * SR), int(0.01 * SR)
        ts, d = [], []
        for s in np.arange(c['t'] - 3, c['t'] + 2.5 + 1e-9, 0.1):
            q = edt_w[int(s * SR):int(s * SR) + L]
            sc = []
            for o in (before['offset'], after['offset']):
                lo = int(round((s + o) * SR)) - r
                seg = ref_w[lo:lo + 2 * r + L]
                n = 1 << int(np.ceil(np.log2(len(seg) + L)))
                X = np.fft.rfft(seg, n) * np.conj(np.fft.rfft(q, n))
                sc.append(float(np.fft.irfft(X / (np.abs(X) + 1e-9), n)[:2 * r + 1].max()))
            ts.append(float(s) + 0.25)          # 창 가운데
            d.append(sc[1] - sc[0])
        d = np.array(d)
        # 바뀌는 시각: 앞은 음(앞 offset이 맞음), 뒤는 양이 되도록 나누는 지점 중 부호 맞는 합이 가장 큰 곳
        best = max(range(1, len(d)), key=lambda k: -d[:k].sum() + d[k:].sum())
        sw = (ts[best - 1] + ts[best]) / 2
        rows.append({'cut': c['t'], 'kind': c['kind'], 'audio_switch': round(sw, 2), 'diff_s': round(sw - c['t'], 2),
                     'before_ok': round(float((d[:best] < 0).mean()), 2), 'after_ok': round(float((d[best:] > 0).mean()), 2)})
        print(rows[-1])
    (OUT / 'cut-check.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')


MATCHES_OUT = ROOT / 'app/auto/matches.json'


def match_title(quarter):
    """경기 이름은 기준이 아닌 영상 파일 이름에서 쿼터 표기('1Q')를 뺀 것. 없으면 None(화면은 id를 쓴다)."""
    for v in quarter['videos']:
        if v['id'] != quarter['ref']:
            stem = Path(v['file']).stem
            t = re.sub(r'\s*\b\d\s*Q\b', '', stem).strip()
            if t:
                return t
    return None


def matches():
    """app/auto/sync23-*.json마다 경기 하나. 같은 match_id 파일이 여럿이면 쿼터를 모은다."""
    by = {}
    for f in sorted((ROOT / 'app/auto').glob('sync23-*.json')):
        d = json.loads(f.read_text(encoding='utf-8'))
        q = d['quarter']
        m = by.setdefault(d['match_id'], {'id': d['match_id'], 'title': None, 'quarters': []})
        m['title'] = m['title'] or match_title(q)
        m['quarters'].append({'q': q['q'], 'sync': f.name, 'views': len(q['videos'])})
    # #64 분석 자료가 app/auto/<id>/index.json에 있으면 data: true(앱이 그 폴더를 읽는다)
    out = {'source': 'analysis/sync23 matches', 'matches': [{**m, 'title': m['title'] or m['id'], **({'data': True} if (ROOT / 'app/auto' / m['id'] / 'index.json').exists() else {})}
                                                          for m in by.values()]}
    MATCHES_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(MATCHES_OUT, [(m['id'], m['title'], [x['q'] for x in m['quarters']]) for m in out['matches']])


if __name__ == '__main__':
    {'probe': probe, 'video': video, 'segments': segments, 'cutcheck': cut_check, 'export': export, 'matches': matches}[sys.argv[1]]()
