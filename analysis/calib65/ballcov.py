# #65 공 검출 범위(12-12 원인 측정): 1Q 프레임 중 A·B가 공을 검출한 프레임 수. 프로젝트 폴더에서 Windows Python: python analysis/calib65/ballcov.py
import sys, json, glob
sys.path.insert(0, '.')
from analysis.calib64 import integrate as I64
cfg = json.load(open('analysis/calib65/matches.json', encoding='utf-8'))['261206_01']
I64.B_DIR = cfg['b_dir']
segs = json.load(open(cfg['sync'], encoding='utf-8'))['quarter']['videos'][1]['segments']
balls = I64.b_dets('ball', 'sports_ball')
cams = json.load(open(cfg['btrack']))['frames']
n = dict(frames=0, a_obs=0, a_low=0, a_any=0, b3=0, b1=0, either3=0, b3_cam=0, bcover=0, neither=0)
for fn in sorted(glob.glob(cfg['v5'] + '/field-q1-*.json')):
    for fr in json.load(open(fn, encoding='utf-8'))['frames']:
        n['frames'] += 1
        ks = {o.get('conf') for o in fr['o'] if o['k'] == 'b'}
        a = bool(ks & {'obs', 'low'}); n['a_obs'] += 'obs' in ks; n['a_low'] += 'low' in ks and 'obs' not in ks; n['a_any'] += bool(ks)
        j = I64.b_frame(fr['i'], segs); n['bcover'] += j is not None
        sc = [s for _, s in balls.get(j, [])] if j is not None else []
        b3 = any(s >= .3 for s in sc); n['b3'] += b3; n['b1'] += any(s >= .1 for s in sc)
        n['b3_cam'] += b3 and cams.get(str(j), {}).get('how') in I64.OK
        n['either3'] += a or b3; n['neither'] += not (a or b3)
print(n)
