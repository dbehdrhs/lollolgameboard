"""#22 공 추적 결과를 앱 자료로 내보낸다: app/auto-v5/balltrack-q{q}.json (새 파일. 기존 field-q*.json·index.json은 바꾸지 않는다).

행 형식 rows: [프레임, 상태, X, Y, 반경, 이유, 점수]
  상태 0 = obs(실측), 1 = est(추정, 반경 m), 2 = unknown(위치 불명. X·Y 없음 → null)
  이유: est = occluded(가려짐)·gap(검출 공백), unknown = sus·cut·timeout·no_velocity·deflect·unsupported·out·lost
  점수: obs만(후보 점수. 0.3 미만이면 앱이 '낮은 신뢰'로 그린다)
표본(5fps)만 적는다(PM 결정: E 재탐색은 앱 자료에 넣지 않음. --with-e로만 실험). 그 사이 프레임은 앱이 앞뒤 행으로 잇는다(app/field_view.mjs trackBallAt).
사용: python3 analysis/ball_export.py 1 2 3 4
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_e as E  # noqa: E402
from analysis import ball_track as BT  # noqa: E402

OUT = ROOT / 'app/auto-v5'
CODE = {'obs': 0, 'est': 1, 'unknown': 2}


def export(q, use_e=False):
    frames, dims = E.frames_with_e(q, None if use_e else {})   # PM 결정(#22): 앱 자료는 E 없이 만든다(holdout 정밀도 하락 방지)
    st = BT.track(frames, dims)
    rows = []
    for i in sorted(st):
        s = st[i]
        if s['st'] == 'unknown':
            rows.append([i, 2, None, None, None, s.get('why') or 'lost', None])
        elif s['st'] == 'est':
            rows.append([i, 1, s['X'], s['Y'], s['r'], s.get('why') or 'gap', None])
        else:
            rows.append([i, 0, s['X'], s['Y'], 0, s.get('src') or '', round(s.get('s') or 0, 3)])
    doc = {'schema': 'lollolfc-ball-track/1', 'quarter': q, 'generated': time.strftime('%Y-%m-%d'), 'issue': 'GitHub #22',
           'label': 'EXPERIMENT: offline ball tracking on pitch coordinates (meters, assumed dimensions). obs = selected detection, est = estimate with radius, unknown = not shown',
           'rule': 'B2t picks (size-consistency filtered, isolated spikes removed) + low-score candidates gated by motion prediction (no zoomed re-detection); '
                   'est between two supported observations within 2 s (avg speed <= 20 m/s) or 1 s extrapolation from a confirmed velocity; '
                   'unknown on calibration-suspect frames, camera cuts, deflection/touch, out of pitch, or longer gaps',
           'params': dict(BT.P), 'e_frames': sum(1 for f in frames if f['kind'] == 'extra'),
           'columns': ['frame', 'state(0 obs,1 est,2 unknown)', 'X', 'Y', 'radius_m', 'reason/src', 'score'], 'rows': rows}
    p = OUT / f'balltrack-q{q}.json'
    p.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    from collections import Counter
    c = Counter(r[1] for r in rows)
    print(q, p.relative_to(ROOT), p.stat().st_size, 'bytes', {'obs': c[0], 'est': c[1], 'unknown': c[2]}, 'md5', hashlib.md5(p.read_bytes()).hexdigest()[:12])


if __name__ == '__main__':
    use_e = '--with-e' in sys.argv
    for q in [int(x) for x in sys.argv[1:] if x.isdigit()] or [1, 2, 3, 4]:
        export(q, use_e)
