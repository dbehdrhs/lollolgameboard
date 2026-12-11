"""#55 고정 카메라 처음 60초 보정(docs/research/realtime-r2-recheck-55.md 3절). CPU만, 원본 영상은 읽기만.

  python.exe -m analysis.r2_fixed55      # → analysis/work/issue55/fixed60.json (프로젝트 폴더에서)
  python.exe -m analysis.r2_fixed55 box  # 5절 길이 제약 → fixed-box.json (위를 먼저 돌려 fixed60-bg.png가 있어야 한다)
  python.exe -m analysis.r2_fixed55 dims # 7절 구장 치수 고정(110 × 50 m) → fixed-dims.json
"""
import glob
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, '.')
from analysis.field_ptz import project, backproject  # noqa: E402

VIDEO, D = 'video/261206_01/WIZZ6811.MOV', Path('analysis/work/issue55')
FRAMES = list(range(125, 1500, 125))        # 5초 간격 11장, 영상 시각 5–55초
OLD = json.load(open('analysis/calib64/calib-A-export.json', encoding='utf-8'))


def fit(bg, out, box=False, lh=None, hw=None):
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    env = {**os.environ, 'CALIB_BG': str(bg), 'CALIB_OUT': str(out), 'CALIB_BOX': '1' if box else '0', 'CALIB_LH': str(lh or ''), 'CALIB_HW': str(hw or '')}
    subprocess.run([sys.executable, 'analysis/calib64/fit.py'], check=True, stdout=subprocess.DEVNULL, env=env)
    return json.load(open(out / 'calib-A-posts.json')), round(time.perf_counter() - t0, 1)


def feet(cam, ref=None):
    """옛 정답 30순간의 A 단독 지도 선수 점: 지금 카메라로 화면에 옮기고 cam으로 다시 땅에 내린 거리(m)."""
    want = {m['frame'] for m in json.load(open('app/dev/truth64-moments.json', encoding='utf-8'))['moments']}
    d = []
    for fn in sorted(glob.glob('app/auto/261206_01/v5/field-q1-*.json')):
        for fr in json.load(open(fn, encoding='utf-8'))['frames']:
            if fr['i'] in want:
                for o in fr['o']:
                    if o['k'] == 'p':
                        px = project(OLD['cam'], (o['X'], o['Y'], 0.0))
                        g = backproject(cam, px) if px else None
                        r = backproject(ref, px) if ref else (o['X'], o['Y'])   # ref가 있으면 두 새 보정끼리 견준다
                        d.append(math.hypot(g[0] - r[0], g[1] - r[1]) if g and r else float('inf'))
    return d


def stat(c, sec):
    d = feet(c['cam'])
    return {'players': len(d), 'foot_m_median': round(float(np.median(d)), 3), 'foot_m_p90': round(float(np.percentile(d, 90)), 3), 'foot_m_max': round(max(d), 3),
            'line_px_median': round(c['median_px'], 2), 'per_line_px': c['per_line_median_px'], 'n_points': c['n_points'],
            'half_len': round(c['half_len'], 2), 'half_w': round(c['half_w'], 2), 'fit_s': sec}


def posts(cam):
    """골대 두 기둥 바닥 (0, ∓3.66)의 재투영 오차(px). 화면 자리는 fit.py와 같다."""
    return [round(math.dist(project(cam, P), uv), 2) for P, uv in (((0, -3.66, 0), (1049.5, 448)), ((0, 3.66, 0), (1147.5, 448)))]


def pair(tag, lh=None, hw=None):
    """박스 앞선(16.5 m) 제약을 더해 두 배경에 돌린다. 기준 G1–G4(5.3절). lh·hw를 주면 그 치수로 묶는다(7절)."""
    pct = lambda d: [round(float(np.percentile(d, q)), 3) for q in (50, 90, 100)]
    a, ta = fit('analysis/work/m64/A-bg.png', D / f'{tag}-full', True, lh, hw)
    b, tb = fit(D / 'fixed60-bg.png', D / f'{tag}-first60', True, lh, hw)
    row = lambda c, t: {'half_len': round(c['half_len'], 2), 'half_w': round(c['half_w'], 2), 'line_px_median': round(c['median_px'], 2), 'per_line_px': c['per_line_median_px'],
                        'n_points': c['n_points'], 'posts_px': posts(c['cam']), 'foot_vs_app_m': pct(feet(c['cam'])), 'cam': c['cam'], 'fit_s': t}
    ra, rb = row(a, ta), row(b, tb)
    out = {'full': ra, 'first60': rb, 'G1_len_diff_m': round(abs(ra['half_len'] - rb['half_len']), 2), 'G2_foot_between_m': pct(feet(b['cam'], a['cam'])),
           'G3_posts_px_max': max(ra['posts_px'] + rb['posts_px']), 'G4_px': {'all': [ra['line_px_median'], rb['line_px_median']], 'box': [ra['per_line_px']['box'], rb['per_line_px']['box']]}}
    out['pass'] = {'G1': out['G1_len_diff_m'] <= 0.5, 'G2': out['G2_foot_between_m'][0] <= 0.5, 'G3': out['G3_posts_px_max'] <= 2, 'G4': max(out['G4_px']['all'] + out['G4_px']['box']) <= 2}
    print(tag, json.dumps({k: v for k, v in out.items() if k not in ('full', 'first60')}, ensure_ascii=False), {k: {x: v[x] for x in ('half_len', 'half_w', 'per_line_px', 'n_points', 'posts_px', 'foot_vs_app_m')} for k, v in (('full', ra), ('first60', rb))})
    return out


def box_main():
    (D / 'fixed-box.json').write_text(json.dumps(pair('box'), ensure_ascii=False, indent=1), encoding='utf-8')


def dims_main():
    """7절: 사용자 답 110 × 50 m. 둘 다 묶은 것이 판정(G1–G4), 하나씩 묶은 것은 어느 축이 안 맞는지 보는 진단."""
    out = {'dims': pair('dims', 55.0, 25.0), 'len_only': pair('dimsL', 55.0, None), 'width_only': pair('dimsW', None, 25.0)}
    (D / 'fixed-dims.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')


def main():
    same = stat(*fit('analysis/work/m64/A-bg.png', D / 'fixed-same'))
    if same['foot_m_max'] > 0.01:
        raise SystemExit(f'지금 배경으로 지금 보정이 다시 나오지 않는다: {same}')
    g = D / 'fixed60-frames'
    g.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, 'analysis/calib64/grab.py', VIDEO, str(g)] + [str(i) for i in FRAMES], check=True, stdout=subprocess.DEVNULL)
    bg = np.median(np.stack([cv2.imread(str(g / f'A-f{i:06d}.png')) for i in FRAMES]), axis=0).astype(np.uint8)
    cv2.imwrite(str(D / 'fixed60-bg.png'), bg)
    new = stat(*fit(D / 'fixed60-bg.png', D / 'fixed60'))
    old = OLD['dims']
    out = {'frames': FRAMES, 'check_same_bg': same, 'first60': new, 'F1_pass': new['foot_m_median'] <= 0.5,
           'dims_diff_m': {'half_len': round(new['half_len'] - old['goal_line_to_halfway'], 2), 'half_w': round(new['half_w'] - old['width'] / 2, 2)}}
    (D / 'fixed60.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    {'box': box_main, 'dims': dims_main}.get(''.join(sys.argv[1:]), main)()
