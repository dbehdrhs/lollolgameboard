"""탭 녹화 spike: 녹화 검출 결과를 같은 원본 프레임의 기존 1Q 전체 배치 검출(원본 직접)과 비교한다(dev 지표, 정답 아님).

입력: tab_capture_detect.mjs 결과(analyze-*.json, 녹화 프레임마다 대응 원본 index·검출), analysis/work/full/q1/{persons,ball} 청크.
사람: 점수 ≥0.3, 같은 프레임 박스를 IoU 탐욕 매칭(≥0.5). 위치 차이 = 박스 하단 중앙(근사) 거리(px, 1280x720).
공: 원본 공 패스는 5프레임 간격이라 대응 index가 5의 배수인 프레임만, B2 선택(점수≥0.3) 유무·중심 거리.
사용: python3 analysis/tab_capture_compare.py <analyze.json> <webm> <out.json>
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import webm_index as W  # noqa: E402

PERSON_MIN, IOU_MIN = 0.3, 0.5
COST_MAX = 60.0   # 64x36 회색 평균 절대차. 이보다 크면 원본 대응 없음(예: 재생 오류 화면)


def iou(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0


def persons(mode):
    return [c['bbox_px'] for c in mode['candidates'] if c['raw_class'] == 'person' and c['score'] >= PERSON_MIN]


def ball(mode):
    i = mode.get('ball_selected')
    if i is None:
        return None
    b = mode['candidates'][i]['bbox_px']
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def match(ra, oa):
    pairs = sorted(((iou(r, o), i, j) for i, r in enumerate(ra) for j, o in enumerate(oa)), reverse=True)
    used_r, used_o, out = set(), set(), []
    for v, i, j in pairs:
        if v < IOU_MIN:
            break
        if i in used_r or j in used_o:
            continue
        used_r.add(i); used_o.add(j); out.append((ra[i], oa[j], v))
    return out


def load_orig(kind, lo=700, hi=1600):
    out = {}
    for d in sorted((ROOT / f'analysis/work/full/q1/{kind}').glob('chunk_*')):
        a, b = (int(x) for x in d.name.split('_')[1:3])
        if b <= lo or a >= hi:
            continue
        for f in json.loads((d / 'detections.json').read_text(encoding='utf-8'))['frames']:
            out[f['index']] = f['modes']['full' if kind == 'persons' else 'sq420']
    return out


def pct(a, p):
    a = sorted(a)
    return round(a[min(len(a) - 1, int(p * len(a)))], 2) if a else None


def main(analyze_path, webm, out_path):
    v = json.loads(Path(analyze_path).read_text(encoding='utf-8'))['result']['result']['value']
    frames = v['frames']
    idx, ts = W.summary(webm)
    frames = [f for f in frames if f['cost'] <= COST_MAX]   # 오류 화면 등 원본과 대응되지 않는 프레임 제외(개수는 아래 기록)
    m = [f['match'] for f in frames]
    lo, hi = min(m), max(m)
    op, ob = load_orig('persons', lo - 5, hi + 5), load_orig('ball', lo - 5, hi + 5)
    dup = sum(1 for a, b in zip(m, m[1:]) if a == b)
    back = sum(1 for a, b in zip(m, m[1:]) if b < a)
    steps = Counter(b - a for a, b in zip(m, m[1:]))
    covered = set(m)
    corr = {'recorded_frames_decoded': len(v['frames']), 'frames_matched_cost_le_60': len(frames), 'recorded_frames_in_file': idx['frames'], 'matched_index_range': [lo, hi],
            'source_frames_in_range': hi - lo + 1, 'distinct_matched': len(covered), 'missing_source_frames': hi - lo + 1 - len(covered),
            'duplicates_consecutive': dup, 'backwards': back, 'index_step_counts': dict(sorted(steps.items())),
            'match_cost_median': pct([f['cost'] for f in frames], .5), 'match_cost_p95': pct([f['cost'] for f in frames], .95),
            'margin_ratio_median(second/best)': pct([f['cost2'] / max(1e-6, f['cost']) for f in frames], .5),
            'margin_ratio_p05': pct([f['cost2'] / max(1e-6, f['cost']) for f in frames], .05)}
    seen, cnt_r, cnt_o, tp, offs, ious = set(), [], [], 0, [], []
    bal = Counter(); boffs = []
    for f in frames:
        i = f['match']
        if i in seen or i not in op:
            continue
        seen.add(i)
        ra, oa = persons(f['modes']['full']), persons(op[i])
        cnt_r.append(len(ra)); cnt_o.append(len(oa))
        mm = match(ra, oa); tp += len(mm)
        for r, o, u in mm:
            offs.append((((r[0] + r[2]) / 2 - (o[0] + o[2]) / 2) ** 2 + (r[3] - o[3]) ** 2) ** .5); ious.append(u)
        if i in ob:
            br, bo = ball(f['modes']['sq420']), ball(ob[i])
            bal[('rec' if br else '-') + '/' + ('orig' if bo else '-')] += 1
            if br and bo:
                boffs.append(((br[0] - bo[0]) ** 2 + (br[1] - bo[1]) ** 2) ** .5)
    det = {'compared_frames': len(cnt_r), 'persons_recorded_total': sum(cnt_r), 'persons_original_total': sum(cnt_o),
           'persons_per_frame_mean': [round(statistics.mean(cnt_r), 2), round(statistics.mean(cnt_o), 2)],
           'matched_iou_ge_0_5': tp, 'recall_vs_original': round(tp / max(1, sum(cnt_o)), 4), 'precision_vs_original': round(tp / max(1, sum(cnt_r)), 4),
           'bottom_center_offset_px': {'median': pct(offs, .5), 'p90': pct(offs, .9), 'p99': pct(offs, .99), 'max': round(max(offs), 2) if offs else None},
           'matched_iou_median': pct(ious, .5),
           'ball_sampled_frames': sum(bal.values()), 'ball_agreement(rec/orig)': dict(bal),
           'ball_center_offset_px': {'median': pct(boffs, .5), 'p90': pct(boffs, .9), 'max': round(max(boffs), 2) if boffs else None}}
    speed = {'detect_ms_per_frame_median': pct([f['detMs'] for f in frames], .5), 'loop_s': round(v['loopMs'] / 1000, 1),
             'orig_signature_s': round(v.get('origSigMs', 0) / 1000, 1)}
    res = {'webm': idx, 'video': v['video'], 'correspondence': corr, 'detection': det, 'speed': speed}
    Path(out_path).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:4])
