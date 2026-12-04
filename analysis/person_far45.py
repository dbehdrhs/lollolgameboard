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


if __name__ == '__main__':
    main()
