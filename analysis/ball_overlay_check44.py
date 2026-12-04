"""#44 2회차: 영상 위 공 표시 위치 대조(#22 자료). 공 추적의 실측(obs) 행 판 좌표를
앱과 같은 식(판 Y → 지면 Y(y_map 되돌림) → players-qN.json의 지면→영상 h)으로 영상에 올려, 그 행을 만든 B2t 검출 중심(px)과 거리를 잰다.
보호 구간·홀드아웃은 열지 않는다(앱 자료와 full 검출만 읽음). GPU 없음.
  python3 -m analysis.ball_overlay_check44 → analysis/work/issue44/ball-overlay-px.json
"""
import glob
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_e as E  # noqa: E402
from analysis import ball_track as BT  # noqa: E402


def ground_y(yb, ym, shift=0.0):   # app/player_core.mjs boardToGroundY와 같은 식
    y = yb - shift; a = abs(y); s = -1 if y < 0 else 1
    bh, to, hw = ym['box_half'], ym['touch_obs'], ym['touch_board']
    if a <= bh:
        return y
    if a <= hw:
        return s * (bh + (a - bh) * (to - bh) / (hw - bh))
    return s * (to + (a - hw))


def main():
    res = {}
    for q in (1, 2, 3, 4):
        frames, dims = E.frames_with_e(q, {})   # 앱 자료와 같게 E 없이
        st = BT.track(frames, dims)
        hs = json.loads((ROOT / f'app/auto-v5/players-q{q}.json').read_text(encoding='utf-8'))['h']
        fd = json.loads(Path(sorted(glob.glob(str(ROOT / f'app/auto-v5/field-q{q}-*.json')))[0]).read_text(encoding='utf-8'))
        rows = {r[0]: r for r in json.loads((ROOT / f'app/auto-v5/balltrack-q{q}.json').read_text(encoding='utf-8'))['rows']}
        errs = []
        for i, s in st.items():
            r, H = rows.get(i), hs.get(str(i))
            if s.get('st') != 'obs' or not s.get('px') or not r or r[1] != 0 or not H:
                continue
            X, Y = r[2], ground_y(r[3], fd['y_map'], fd.get('y_shift') or 0)
            w = H[6] * X + H[7] * Y + H[8]
            errs.append(math.hypot((H[0] * X + H[1] * Y + H[2]) / w - s['px'][0], (H[3] * X + H[4] * Y + H[5]) / w - s['px'][1]))
        errs.sort()
        res[q] = {'n': len(errs), 'median_px': round(errs[len(errs) // 2], 2), 'p90_px': round(errs[int(len(errs) * .9)], 2),
                  'p99_px': round(errs[int(len(errs) * .99)], 2), 'max_px': round(errs[-1], 1), 'over3px': sum(e > 3 for e in errs)}
        print(q, res[q], flush=True)
    out = ROOT / 'analysis/work/issue44/ball-overlay-px.json'; out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
