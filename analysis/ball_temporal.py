"""실험 4: 공 선택 B2t — 연속 트랙이 있을 때만 점수 하한을 낮춘다(기존 B2 결과는 바꾸지 않고 별도 변형으로 낸다).

배경(실험 4 유형화): reviewer 예비 비교의 공 누락 4건이 모두 '후보는 있으나 점수 < 0.3'(유형 b)이었다.
규칙(실패 식별자를 보고 만든 규칙이므로 tuning 결과에는 과적합 위험이 있다):
1. 기존 B2 선택(점수 ≥0.3)을 기준점(anchor)으로 둔다.
2. 선택이 없는 프레임 t에서, 앞뒤 K프레임 안의 기준점을 카메라 움직임으로 옮겨 위치를 예측한다(양쪽이면 시간 비례 보간).
3. 예측 위치 게이트 안의 0.05 ≤ 점수 < 0.3 후보(무시 영역 밖) 중 최고 점수를 고른다 → selection_source='track_lowscore_candidate', 관측(observed=True).
4. 후보가 없고 양쪽 기준점이 모두 6프레임 안이면 위치 추정만 남긴다 → 'track_interpolated', observed=False, center 없음(estimate_center_px).
5. 그 밖은 미관측(선택 없음).
6. 앞뒤 기준점이 서로 맞지 않으면(다른 물체 가능성) 보간하지 않고 가까운 쪽 하나만 쓴다(anchor_conflict).
7. 기준점 탐색과 카메라 보정 전파는 컷·큰 팬(reset), 카메라 움직임 값 없음, 클립 경계·프레임 누락을 넘지 않는다.
   멈춘 사유를 search_stop_before/after로 기록한다.
미래 기준점을 쓰므로 오프라인 양방향 보완이다. 실시간 추적이 아니다.
"""
from __future__ import annotations

import math
from analysis.track import FRAME_CENTER, move_point, is_reset

K_GAP = 12
INTERP_GAP = 6
LOW_FLOOR = 0.05
ANCHOR = 0.3
ANCHOR_SPEED_PX = 15.0   # 기준점 사이 허용 이동(px/프레임, 카메라 보정 후). 공은 빠를 수 있어 넉넉히 둔다
RULE = (f'B2t (offline, uses past and future anchors; not real-time): anchors=B2 selections (score>={ANCHOR}); fill frames within {K_GAP} of an anchor by camera-compensated prediction; '
        f'accept highest {LOW_FLOOR}<=score<{ANCHOR} ball candidate within gate=min(40, max(12, 3*size) + 3*gap) px (observed); '
        f'else if anchors on both sides within {INTERP_GAP} frames: estimate only (observed=false); '
        'search/propagation never crosses a cut or big pan (reset), a frame without camera motion, or a clip/frame gap; '
        f'if the two anchors disagree (camera-compensated distance > max(12, 3*size) + {ANCHOR_SPEED_PX}px*frames) no interpolation, nearer anchor only')


def unmove_point(p, m):
    """move_point의 역변환: 다음 프레임 점을 이전 프레임 좌표로."""
    if not m:
        return p
    cx, cy = FRAME_CENTER
    return (cx + (p[0] - cx - m['tx_px']) / m['scale'], cy + (p[1] - cy - m['ty_px']) / m['scale'])


def center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def propagate(p, src, dst, motions):
    """프레임 src의 점을 dst 프레임 좌표로 카메라 보정해 옮긴다."""
    if dst >= src:
        for f in range(src + 1, dst + 1):
            p = move_point(p, motions.get(f))
    else:
        for f in range(src, dst, -1):
            p = unmove_point(p, motions.get(f))
    return p


def reachable(t, direction, present, motions, k=K_GAP):
    """t에서 한 방향으로 카메라 보정 전파가 가능한 마지막 프레임과 멈춘 사유.
    프레임 f-1 → f 이동에는 motions[f]가 필요하다. 값이 없거나(motion_missing), 컷·큰 팬(reset)이거나,
    프레임이 클립에 없으면(clip_boundary/frame_missing) 그 지점에서 멈춘다. 경계를 넘지 않는다."""
    last, f = t, t
    for _ in range(k):
        nxt = f + direction
        if nxt not in present:
            return last, ('clip_boundary' if not any((nxt + direction * j) in present for j in range(0, k)) else 'frame_missing')
        m = motions.get(max(f, nxt))          # f→nxt 또는 nxt→f 사이의 움직임은 큰 쪽 index에 기록된다
        if m is None:
            return last, 'motion_missing'
        if is_reset(m):
            return last, 'reset'
        last = f = nxt
    return last, 'k_gap'


def select(frames, motions):
    """frames: [{index, candidates:[...], ball_selected: idx|None}] (같은 클립, 연속 index).
    반환: {index: {'source', 'candidate_index'|None, 'estimate_center_px'|None, 'pred', 'gap'}}"""
    by = {f['index']: f for f in frames}
    anchors = {}
    for f in frames:
        s = f['ball_selected']
        if s is not None:
            anchors[f['index']] = (center(f['candidates'][s]['bbox_px']), f['candidates'][s])
    keys = sorted(anchors)
    present = set(by)
    out = {}
    for f in frames:
        t = f['index']
        if t in anchors:
            out[t] = {'source': 'B2_score', 'candidate_index': f['ball_selected'], 'estimate_center_px': None}
            continue
        lo, why_lo = reachable(t, -1, present, motions)
        hi, why_hi = reachable(t, +1, present, motions)
        stops = {'search_stop_before': why_lo, 'search_stop_after': why_hi, 'search_range': [lo, hi]}
        before = max((k for k in keys if lo <= k < t), default=None)
        after = min((k for k in keys if t < k <= hi), default=None)
        if before is None and after is None:
            out[t] = {'source': 'unobserved', 'candidate_index': None, 'estimate_center_px': None, **stops}
            continue
        conflict = None
        if before is not None and after is not None:
            # 두 기준점이 같은 공인지 확인: 앞 기준점을 뒤 기준점 프레임으로 옮긴 거리가 허용 범위를 넘으면 충돌.
            moved = propagate(anchors[before][0], before, after, motions)
            sizes = [max(a[1]['bbox_px'][2] - a[1]['bbox_px'][0], a[1]['bbox_px'][3] - a[1]['bbox_px'][1]) for a in (anchors[before], anchors[after])]
            allow = max(12.0, 3 * max(sizes)) + ANCHOR_SPEED_PX * (after - before)
            dist = math.hypot(moved[0] - anchors[after][0][0], moved[1] - anchors[after][0][1])
            conflict = dist > allow
            stops['anchor_distance_px'] = round(dist, 1)
            stops['anchor_allow_px'] = round(allow, 1)
            if conflict:   # 다른 물체일 수 있으므로 보간하지 않고 가까운 쪽 하나만 쓴다
                if t - before <= after - t:
                    after = None
                else:
                    before = None
        stops['anchor_conflict'] = conflict
        preds = []
        if before is not None:
            preds.append((t - before, propagate(anchors[before][0], before, t, motions)))
        if after is not None:
            preds.append((after - t, propagate(anchors[after][0], after, t, motions)))
        if len(preds) == 2:
            (ga, pa), (gb, pb) = preds
            w = ga / (ga + gb)
            pred = (pa[0] + (pb[0] - pa[0]) * w, pa[1] + (pb[1] - pa[1]) * w)
            gap = min(ga, gb)
        else:
            gap, pred = preds[0]
        ref = anchors[before if before is not None and (after is None or t - before <= after - t) else after][1]
        size = max(ref['bbox_px'][2] - ref['bbox_px'][0], ref['bbox_px'][3] - ref['bbox_px'][1])
        gate = min(40.0, max(12.0, 3 * size) + 3 * gap)
        best = None
        for i, c in enumerate(f['candidates']):
            if c['raw_class'] != 'sports_ball' or not (LOW_FLOOR <= c['score'] < ANCHOR) or c.get('in_ignore_region') or c.get('struct_reject'):   # struct_reject: board_export 구조 규칙(배경·몸 안·고정점·화면 끝)
                continue
            cc = center(c['bbox_px'])
            if math.hypot(cc[0] - pred[0], cc[1] - pred[1]) <= gate and (best is None or c['score'] > f['candidates'][best]['score']):
                best = i
        rec = {'pred': [round(v, 2) for v in pred], 'gap': gap, 'gate_px': round(gate, 1), **stops}
        if best is not None:
            out[t] = {'source': 'track_lowscore_candidate', 'candidate_index': best, 'estimate_center_px': None, **rec}
        elif before is not None and after is not None and t - before <= INTERP_GAP and after - t <= INTERP_GAP:
            out[t] = {'source': 'track_interpolated', 'candidate_index': None, 'estimate_center_px': rec['pred'], **rec}
        else:
            out[t] = {'source': 'unobserved', 'candidate_index': None, 'estimate_center_px': None, **rec}
    return out
