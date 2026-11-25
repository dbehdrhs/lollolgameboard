"""채점 프레임 100장(1·2Q 각 50) 선정 + 프레임 그림·자동 검출 묶음 만들기. 학습 venv 파이썬(cv2)으로 실행.

  analysis/work/train/.venv/Scripts/python.exe analysis/labels_prepare.py            # v1 생성(이미 있으면 거부)
  ... analysis/labels_prepare.py --version v2 --reason "…"                             # 고칠 때는 새 판으로

만드는 것(analysis/work/labels/):
- holdout.json (v2부터 holdout-v2.json): seed, 칸별 후보 수·뽑은 수, 장면 종류, 프레임 번호·초, 파일 sha256, 두 번째 판정자 20장.
  만든 뒤 고치지 않는다.
- frames/q{q}_f{frame:06d}.jpg : 영상에서 그 프레임 한 장(OpenCV 순차 디코드, build_dataset.py와 같은 번호 매김).
- det/q{q}_{frame:06d}.json : 화면에 겹칠 자동 검출(B2 공 = sq420 선택 후보, 사람 = full 점수 ≥0.3). 채점의 B2 입력과 같다.
선정은 시간·장면 종류로만 한다(모델 출력 사용 안 함). 평가 전용 보호 구간 프레임은 디코드는 지나가도 저장하지 않는다.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import labels as L  # noqa: E402

OUT = ROOT / 'analysis/work/labels'
SEED = 20261120
PER_QUARTER = 50
SECOND_PER_QUARTER = 10
PERSON_MIN = 0.3


def sha256(path: Path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def field_views(q):
    """경기장 맞춤 자료(app/auto-v5 field) → {frame: 시야 다각형}. 위치 없는 프레임은 빠져 있다."""
    out = {}
    for p in sorted((ROOT / 'app/auto-v5').glob(f'field-q{q}-*.json')):
        for fr in json.loads(p.read_text(encoding='utf-8'))['frames']:
            out[fr['i']] = fr.get('v')
    return out


def tuning_frames(q):
    out = []
    for p in sorted((ROOT / 'analysis/work/train/labels-tuning-ai').glob(f'q{q}-*.json')):
        out.append(int(round(json.loads(p.read_text(encoding='utf-8'))['decoded_pts_s'] * L.FPS)))
    return out


def plan(seed=SEED):
    idx = json.loads((ROOT / 'app/auto-v5/index.json').read_text(encoding='utf-8'))
    quarters = {}
    for q in (1, 2):
        n = idx['ranges'][str(q)]['end_frame'] + 1
        views = field_views(q)
        tune = tuning_frames(q)
        cands = L.candidates(n, tune)
        scene = lambda i, views=views: L.scene_of_view(views.get(i))   # 쿼터별 views를 묶어 둔다(늦은 바인딩 방지)
        sel = L.select_quarter(cands, scene, PER_QUARTER, seed=f'{seed}-q{q}')
        cand_scene = {s: 0 for s in L.SCENES}
        for i in cands:
            cand_scene[scene(i)] += 1
        second = sorted(random.Random(f'{seed}-q{q}-second').sample(sel['frames'], SECOND_PER_QUARTER))
        quarters[q] = dict(n_frames=n, tuning_frames=tune, candidates=len(cands), candidate_scene_counts=cand_scene,
                           scene=scene, second=second, **sel)
    return quarters


def detections(q, frames):
    from analysis.board_export import load_chunks
    want = set(frames)
    ball = {f['index']: f for f in load_chunks(ROOT / f'analysis/work/full/q{q}/ball') if f['index'] in want}
    pers = {f['index']: f for f in load_chunks(ROOT / f'analysis/work/full/q{q}/persons') if f['index'] in want}
    out = {}
    for i in frames:
        b = None
        if i in ball:
            m = ball[i]['modes']['sq420']; s = m.get('ball_selected')
            if s is not None:
                c = m['candidates'][s]; x0, y0, x1, y1 = c['bbox_px']
                b = {'bbox': [round(v, 1) for v in c['bbox_px']], 'xy': [round((x0 + x1) / 2, 1), round((y0 + y1) / 2, 1)],
                     'score': round(c['score'], 4)}
        persons = []
        if i in pers:
            for c in pers[i]['modes']['full']['candidates']:
                if c['raw_class'] == 'person' and c['score'] >= PERSON_MIN:
                    persons.append({'bbox': [round(v, 1) for v in c['bbox_px']], 'score': round(c['score'], 4)})
        persons.sort(key=lambda p: -p['score'])
        out[i] = {'schema': 'lollolfc-label-dets/1', 'quarter': q, 'frame': i,
                  'source': {'ball': 'B2 = full/q*/ball sq420 ball_selected', 'persons': f'full/q*/persons full, person score >= {PERSON_MIN}'},
                  'has_ball_run': i in ball, 'has_person_run': i in pers, 'ball': b, 'persons': persons}
    return out


def extract(q, frames, folder: Path):
    import cv2
    video = glob.glob(str(ROOT / 'video' / f'*{q}Q*.mp4'))[0]
    cap = cv2.VideoCapture(video); want = set(frames); i = 0; last = max(frames); out = {}
    while i <= last:
        if not cap.grab():
            break
        if i in want:
            assert not any(a <= i < b for a, b in L.PROTECTED)
            ok, img = cap.retrieve()
            if not ok:
                raise RuntimeError(f'q{q} {i} 디코드 실패')
            p = folder / f'q{q}_f{i:06d}.jpg'
            cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 93])[1].tofile(str(p))
            out[i] = p
        i += 1
    cap.release()
    if set(out) != want:
        raise RuntimeError(f'q{q} 프레임 일부를 못 뽑음: {sorted(want - set(out))[:5]}')
    return Path(video)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version', default='v1')
    ap.add_argument('--reason', default='')
    ap.add_argument('--dry-run', action='store_true', help='선정 결과만 출력(파일 안 씀, 영상 안 읽음)')
    a = ap.parse_args()
    name = 'holdout.json' if a.version == 'v1' else f'holdout-{a.version}.json'
    target = OUT / name
    if a.version != 'v1' and not a.reason.strip():
        sys.exit('v2 이상은 --reason이 필요합니다.')
    quarters = plan()
    for q, d in quarters.items():
        print(f'Q{q}: 후보 {d["candidates"]} · 시도 {d["attempt"]} · 장면 {d["scene_counts"]} · 칸 {[b["picked"] for b in d["bins"]]}', flush=True)
    if a.dry_run:
        return
    if target.exists():
        sys.exit(f'{target.relative_to(ROOT)}가 이미 있습니다. 고치려면 --version v2 --reason "…"으로 새로 만드세요.')
    (OUT / 'frames').mkdir(parents=True, exist_ok=True); (OUT / 'det').mkdir(exist_ok=True)
    frames_out, videos = [], {}
    for q, d in quarters.items():
        dets = detections(q, d['frames'])
        for i, det in dets.items():
            (OUT / 'det' / f'q{q}_{i:06d}.json').write_text(json.dumps(det, ensure_ascii=False), encoding='utf-8')
        video = extract(q, d['frames'], OUT / 'frames')
        videos[q] = {'file': video.name, 'bytes': video.stat().st_size, 'sha256': sha256(video)}
        for i in d['frames']:
            jpg = OUT / 'frames' / f'q{q}_f{i:06d}.jpg'
            frames_out.append({'quarter': q, 'frame': i, 'time_s': round(i / L.FPS, 2), 'scene': d['scene'](i),
                               'second_rater': i in d['second'], 'image': f'frames/{jpg.name}', 'image_sha256': sha256(jpg),
                               'det': f'det/q{q}_{i:06d}.json', 'det_sha256': sha256(OUT / 'det' / f'q{q}_{i:06d}.json')})
        print(f'Q{q}: 프레임 {len(d["frames"])}장 저장', flush=True)
    doc = {'schema': 'lollolfc-label-holdout/1', 'version': a.version, 'reason': a.reason or '최초 생성',
           'created': __import__('datetime').date.today().isoformat(), 'seed': SEED,
           'rule': 'analysis/work/req-label-tool.md 끝 PM 확정 기준: 1·2Q 각 50장, 120초 칸 비례 배분, 칸 안 seed 무작위, 20초 간격, '
                   '보호 300–310·600–610초 ±10초·dev 900–960초 ±10초·tuning ±10초·처음/끝 10초 제외, 5프레임 격자(B2 공 검출 간격), '
                   '왼쪽 골·하프라인·오른쪽 골 각 8장 이상이 될 때까지 전체를 다시 뽑음(attempt), 모델 출력으로 고르지 않음',
           'scene_rule': '경기장 맞춤 자료(app/auto-v5 field, v5.5) 시야 다각형을 판(95×56) 안으로 자른 무게중심 X: <31.7 오른쪽 골(X=0이 화면 오른쪽 골), '
                         '>63.3 왼쪽 골, 그 사이 하프라인, 위치 없음 → 판단 불가. 흐림은 따로 판정하지 않음(판단 불가 = 위치 없음만)',
           'train_exclusion': '학습 데이터(build_dataset.py)는 각 프레임 ±10초(±250프레임)를 뺀다',
           'contamination_note': '시범 학습(analysis/work/train/runs/trial)은 이 holdout 전에 만든 데이터로 학습함 → 그 모델 점수는 오염 가능',
           'videos': videos,
           'quarters': {str(q): {k: d[k] for k in ('n_frames', 'candidates', 'candidate_scene_counts', 'attempt', 'scene_counts', 'bins', 'tuning_frames', 'second')}
                        for q, d in quarters.items()},
           'frames': frames_out}
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding='utf-8')
    (OUT / (name + '.sha256')).write_text(f'{sha256(target)}  {name}\n', encoding='utf-8')
    print('저장:', target.relative_to(ROOT))


if __name__ == '__main__':
    main()
