"""#45 선수 쪽 짧은 시험(docs/research/far-tile-detect-45.md 0.5): 1Q 60–120초(프레임 1500–2999).
기존 사람 검출(full, analysis/work/full/q1/persons) vs full + 먼 영역 2배 타일(analysis/work/issue45/person-pilot, 브라우저 roidetect)을
같은 추적기(analysis/track.py Tracker('person') 기본값, 카메라 움직임은 full 청크의 motion)로 돌려 비교한다.
- 먼 영역 검출: 상자 아래 끝(발)이 먼 영역 띠(far_tile45.band와 같은 규칙) 안인 사람, 점수 ≥ 0.5(추적기 high·new와 같음)
- 8초 생존율: 구간 안에서 시작한 트랙 가운데 200프레임(8초) 넘게 이어진 비율. 구간 끝에서 잘리지 않게 시작이 2799 이하인 트랙만 센다.
  먼 영역에서 시작한 트랙(첫 상자의 발이 띠 안)만 따로 센다.
  python3 -m analysis.person_far45 → analysis/work/issue45/person-pilot-result.json
"""
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis.track import Tracker, iou  # noqa: E402

W45 = ROOT / 'analysis/work/issue45'
A, B, MIN = 1500, 3000, 0.5


def apply_h(H, X, Y):
    a = H[0] * X + H[1] * Y + H[2]; b = H[3] * X + H[4] * Y + H[5]; w = H[6] * X + H[7] * Y + H[8]
    return (a / w, b / w) if w > 1e-6 else None


def bands():
    hs = json.loads((ROOT / 'app/auto-v5/players-q1.json').read_text(encoding='utf-8'))['h']
    out = {}
    for i in range(A, B):
        H = next((hs.get(str(i - i % 5 + d)) for d in (0, -5, 5) if hs.get(str(i - i % 5 + d))), None)
        b = None
        if H:
            far = [p[1] for p in (apply_h(H, X, -27) for X in range(0, 96, 5)) if p and -200 < p[0] < 1480]
            mid = [p[1] for p in (apply_h(H, X, 0) for X in range(0, 96, 5)) if p and 0 <= p[0] <= 1280]
            if far and mid and max(mid) > max(0, min(far) - 60):
                b = (max(0, min(far) - 60), min(720, max(mid)))
        out[i] = b or (220, 380)   # h 없음: 위 끝 220(0.1 규칙), 아래 끝은 Q1 중앙값 근처 380
    return out


def load_full():
    fr = {}
    for f in sorted(glob.glob(str(ROOT / 'analysis/work/full/q1/persons/chunk_*/detections.json'))):
        for x in json.loads(Path(f).read_text(encoding='utf-8'))['frames']:
            if A <= x['index'] < B:
                fr[x['index']] = {'motion': x.get('motion'), 'dets': [c for c in x['modes']['full']['candidates'] if c['raw_class'] == 'person']}
    return fr


def load_tiles():
    d = json.loads((W45 / 'person-pilot/detections.json').read_text(encoding='utf-8'))
    return {x['index']: [c for c in x['candidates'] if c['raw_class'] == 'person'] for x in d['frames']}, d


def merge(a, b, thr=0.5):
    out = []
    for c in sorted(a + b, key=lambda c: -c['score']):
        if all(iou(c['bbox_px'], o['bbox_px']) <= thr for o in out):
            out.append(c)
    return out


def run(frames, bd):
    tr = Tracker('person')
    for i in range(A, B):
        f = frames.get(i)
        if not f:
            continue
        tr.step(i, [dict(c) for c in f['dets'] if c['score'] >= 0.1], f['motion'])
    tracks = tr.close()
    far = lambda i, c: bd[i][0] <= c['bbox_px'][3] <= bd[i][1]
    eligible = [t for t in tracks if t['start'] <= B - 1 - 200]
    long_ = [t for t in eligible if t['last'] - t['start'] >= 200]
    fe = [t for t in eligible if far(t['start'], t['dets'][0])]
    fl = [t for t in fe if t['last'] - t['start'] >= 200]
    det_far = sum(1 for i in range(A, B) if i in frames for c in frames[i]['dets'] if c['score'] >= MIN and far(i, c))
    return {'tracks': len(tracks), 'eligible': len(eligible), 'survive8': round(len(long_) / max(1, len(eligible)), 3), 'n_survive8': len(long_),
            'far_eligible': len(fe), 'far_survive8': round(len(fl) / max(1, len(fe)), 3), 'n_far_survive8': len(fl),
            'far_dets_per_frame': round(det_far / (B - A), 2)}


def main():
    bd = bands()
    full = load_full()
    tiles, raw = load_tiles()
    merged = {i: {'motion': f['motion'], 'dets': merge(f['dets'], tiles.get(i, []))} for i, f in full.items()}
    new_far = sum(1 for i in merged for c in merged[i]['dets'] if c['score'] >= MIN and bd[i][0] <= c['bbox_px'][3] <= bd[i][1] and c.get('source') != 'full' and c.get('region') != 'full')
    res = {'window': [A, B], 'frames_full': len(full), 'frames_tiles': len(tiles), 'wall_seconds_tiles': raw.get('wallSeconds'),
           'sec_per_frame_tiles': round((raw.get('wallSeconds') or 0) / max(1, len(tiles)), 3), 'network': raw.get('network'),
           'full': run(full, bd), 'full_plus_tiles': run(merged, bd), 'tile_only_far_dets_kept_after_merge': new_far}
    (W45 / 'person-pilot-result.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(res, ensure_ascii=False))




def pick40(seed=4545, n=40):
    """PM 결정(12-04 03:06Z): 먼 영역 새 사람 검출 40개 사람 확인. 규칙은 문서 1.5(판정 전에 고정).
    풀 = 1Q 1500–2999에서 합친 검출 가운데 점수 ≥ 0.5, 발이 먼 영역 띠 안, 기존 full 검출(점수 ≥ 0.1)과 IoU 0.5 넘게 겹치지 않는 것.
    seed 4545로 섞어 1초(25프레임)에 하나씩 n개. 발을 지면으로 되돌려 경기장(터치라인·골라인 밖 2 m) 밖이면 off_pitch 표시."""
    import random
    bd = bands(); full = load_full(); tiles, _ = load_tiles()
    hs = json.loads((ROOT / 'app/auto-v5/players-q1.json').read_text(encoding='utf-8'))['h']
    def inv(H):
        a, b, c, d, e, f, g, h, i = H
        return [e * i - f * h, -(b * i - c * h), b * f - c * e, -(d * i - f * g), a * i - c * g, -(a * f - c * d), d * h - e * g, -(a * h - b * g), a * e - b * d]
    pool = []
    for i, f in full.items():
        base = [c for c in f['dets'] if c['score'] >= 0.1]
        for c in tiles.get(i, []):
            b = c['bbox_px']
            if c['score'] < MIN or not (bd[i][0] <= b[3] <= bd[i][1]) or any(iou(b, o['bbox_px']) > 0.5 for o in base):
                continue
            H = next((hs.get(str(i - i % 5 + d)) for d in (0, -5, 5) if hs.get(str(i - i % 5 + d))), None); off = None
            if H:
                M = inv(H); x, y = (b[0] + b[2]) / 2, b[3]; w = M[6] * x + M[7] * y + M[8]
                X, Y = (M[0] * x + M[1] * y + M[2]) / w, (M[3] * x + M[4] * y + M[5]) / w
                off = not (-27.2 <= Y <= 27.2 and -2 <= X <= 97)
            pool.append({'frame': i, 'bbox': [round(v, 1) for v in b], 'score': round(c['score'], 3), 'off_pitch': off})
    rng = random.Random(seed); rng.shuffle(pool)
    seen, items = set(), []
    for p in pool:
        if p['frame'] // 25 in seen:
            continue
        seen.add(p['frame'] // 25); items.append(p)
        if len(items) == n:
            break
    items = [{'id': k + 1, 'q': 1, 't': round(p['frame'] / 25, 2), **p} for k, p in enumerate(items)]
    out = W45 / 'check'; out.mkdir(parents=True, exist_ok=True)
    (out / 'person-items.json').write_text(json.dumps({'seed': seed, 'pool': len(pool), 'pool_off_pitch': sum(1 for p in pool if p['off_pitch']), 'items': items}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('pool', len(pool), 'picked', len(items), 'off_pitch picked', sum(1 for p in items if p['off_pitch']))


if __name__ == '__main__':
    pick40() if sys.argv[1:] == ['pick40'] else main()
