"""#45 먼 영역 확대 검출(타일) 1판, 공 쪽 GPU 단계(학습 venv, Windows python).
docs/research/far-tile-detect-45.md 0.1–0.3 규칙: 프레임별 h로 먼 영역 띠(지면 Y=-27 m 선 위 60 px ~ Y=0 선)를 구하고,
그 띠 위 끝에서 280×280 칸 6개(x 0·200·…·1000)를 560으로 키워(2배) #25 ft 검출기에 넣는다(점수 ≥ 0.1, 8 px 안 중복 하나).
대상 프레임 = analysis/work/issue25/ft/ff-q{q}.json(#25 4단계 화면 전체 검색 표본과 같음).
→ analysis/work/issue45/far-q{q}-cands.json {프레임: [{score, px, size}]}, far-q{q}-bands.json {프레임: [top, bottom, 'h'|'default']}
GPU 잠금(.gpu.lock)은 eval_ball25.RFD가 잡는다. 영상은 읽기만 한다.
사용: analysis/train/.venv/Scripts/python.exe -u analysis/far_tile45.py 1,2,3,4 [--limit N]
"""
import sys, json, glob, math, time
from pathlib import Path
import cv2

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / 'analysis/work/train'
sys.path.insert(0, str(TRAIN))
import eval_ball25 as EB   # noqa: E402

FT = ROOT / 'analysis/work/issue25/ft'
OUT = ROOT / 'analysis/work/issue45'
TILE, XS, TOP_MARGIN, FAR_Y, MID_Y, DEFAULT_TOP = 280, (0, 200, 400, 600, 800, 1000), 60, -27.0, 0.0, 220


def apply_h(H, X, Y):
    a = H[0] * X + H[1] * Y + H[2]; b = H[3] * X + H[4] * Y + H[5]; w = H[6] * X + H[7] * Y + H[8]
    return (a / w, b / w) if w > 1e-6 else None


def band(H):
    """먼 영역 띠(top, bottom) 영상 px 또는 None"""
    far = [p[1] for p in (apply_h(H, X, FAR_Y) for X in range(0, 96, 5)) if p and -200 < p[0] < 1480]
    mid = [p[1] for p in (apply_h(H, X, MID_Y) for X in range(0, 96, 5)) if p and 0 <= p[0] <= 1280]
    if not far or not mid:
        return None
    top, bot = max(0.0, min(far) - TOP_MARGIN), min(720.0, max(mid))
    return (top, bot) if bot > top else None


def h_near(hs, i):
    for d in (0, -5, 5):
        H = hs.get(str(i - i % 5 + d))
        if H:
            return H
    return None


def tiles(top):
    y = int(max(0, min(720 - TILE, round(top))))
    return [{'x': x, 'y': y, 'w': TILE, 'h': TILE} for x in XS]


def run(q, model, limit=None):
    t0 = time.time()
    want = sorted(t['i'] for t in json.loads((FT / f'ff-q{q}.json').read_text(encoding='utf-8')))
    if limit:
        want = want[:limit]
    hs = json.loads((ROOT / f'app/auto-v5/players-q{q}.json').read_text(encoding='utf-8'))['h']
    want_set, last = set(want), max(want)
    cur = {}
    EB.frame = lambda qq, ii: cur.get(ii)
    out, bands = {}, {}
    cap = cv2.VideoCapture(glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0]); i = 0
    while i <= last:
        if not cap.grab():
            break
        if i in want_set:
            H = h_near(hs, i); b = band(H) if H else None
            top = b[0] if b else DEFAULT_TOP
            bands[i] = [round(top, 1), round(b[1], 1) if b else None, 'h' if b else 'default']
            cur = {i: cap.retrieve()[1]}
            cs = sorted([c for c in (model.cands(q, i, tiles(top)) or []) if c['score'] >= 0.1], key=lambda c: -c['score'])
            keep = []
            for c in cs:
                if all(math.dist(c['px'], k['px']) > 8 for k in keep):
                    keep.append(c)
            out[i] = [{'score': round(c['score'], 4), 'px': [round(c['px'][0], 1), round(c['px'][1], 1)], 'size': round(c['size'], 2)} for c in keep]
            if len(out) % 500 == 0:
                print(q, len(out), len(want), round(time.time() - t0), flush=True)
        i += 1
    cap.release()
    OUT.mkdir(parents=True, exist_ok=True)
    sfx = f'-limit{limit}' if limit else ''
    (OUT / f'far-q{q}-cands{sfx}.json').write_text(json.dumps(out), encoding='utf-8')
    (OUT / f'far-q{q}-bands{sfx}.json').write_text(json.dumps(bands), encoding='utf-8')
    sec = round(time.time() - t0)
    print('done', q, len(out), sec, flush=True)
    return {'frames': len(out), 'seconds': sec, 'cands': sum(len(v) for v in out.values()), 'default_band': sum(1 for v in bands.values() if v[2] == 'default')}


if __name__ == '__main__':
    qs = [int(x) for x in sys.argv[1].split(',')]
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else None
    model = EB.RFD(TRAIN / 'runs/ball25_rfdetr/checkpoint_best_total.pth')
    rep = {q: run(q, model, limit) for q in qs}
    if not limit:
        (OUT / 'far-run.json').write_text(json.dumps(rep, indent=1), encoding='utf-8')
    print(json.dumps(rep), flush=True)
