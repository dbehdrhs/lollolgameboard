"""쿼터 전체 일괄 처리 드라이버(청크 저장·재개·진행률). 승인된 RF-DETR Base + ORT-web(WebGPU)만 쓴다.

패스:
- persons: 사람 full 입력 + 프레임별 카메라 움직임(같은 디코드), 25fps 전 프레임
- ball:    공 sq420 입력, 5프레임 간격(5fps 표본). 사이 프레임은 처리하지 않는다.
평가 보호 구간(validation [300,310)초, holdout [600,610)초)은 처리하지 않는다(개발 산출에 평가 구간 출력이 생기지 않게).

재개: 청크 폴더에 DONE 파일이 있으면 건너뛴다. 중단: 이 프로세스에 Ctrl+C(SIGINT).
진행 중이던 청크는 러너가 자기 Chrome·서버·임시 프로필만 정리하고, 다음 실행 때 그 청크부터 다시 한다.
사용: python3 scripts/analysis_full_quarter.py --quarter 1 --pass persons
#64 다른 경기: --video 261206_01/WIZZ6811.MOV --frames 32780 --out analysis/work/full/261206_01/q1
  (--frames = 25fps 격자 프레임 수 floor(마지막 표시 시각×25). 평가 보호 구간은 원스FC에만 있어 빼지 않는다.)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = [(300.0, 310.0), (600.0, 610.0)]
FPS = 25


def frame_count(quarter):
    sys.path.insert(0, str(ROOT))
    from analysis.mp4_index import summarize
    inv = json.loads((ROOT / 'docs/video-inventory.json').read_text(encoding='utf-8-sig'))
    name = next(v['name'] for v in inv if f' {quarter}Q ' in v['name'])
    return summarize(ROOT / 'video' / name)['frame_count']


def plan(n_frames, chunk_s, forbidden=FORBIDDEN):
    """[start, end) 프레임 청크 목록과 시드 가능 여부. 평가 보호 구간을 뺀다."""
    chunk = int(chunk_s * FPS)
    blocked = [(int(a * FPS), int(b * FPS)) for a, b in forbidden]
    out, s = [], 0
    while s < n_frames:
        hit = next(((a, b) for a, b in blocked if a <= s < b), None)
        if hit:
            s = hit[1]; continue
        e = min(n_frames, s + chunk)
        nxt = next((a for a, b in blocked if s < a < e), None)
        if nxt is not None:
            e = nxt
        prev_blocked = any(a <= s - 1 < b for a, b in blocked)
        out.append({'start': s, 'end': e, 'seed': s > 0 and not prev_blocked})
        s = e
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--quarter', type=int, required=True, choices=[1, 2, 3, 4])
    ap.add_argument('--pass', dest='which', required=True, choices=['persons', 'ball'])
    ap.add_argument('--chunk-seconds', type=float, default=30.0)
    ap.add_argument('--out', default=None)
    ap.add_argument('--video', default='', help='#64 원스FC 밖 영상(video/ 아래 경로). --frames·--out 필요')
    ap.add_argument('--frames', type=int, default=0, help='--video의 25fps 격자 프레임 수')
    ap.add_argument('--limit', type=int, default=0, help='시험용: 앞에서 이 개수만')
    a = ap.parse_args()
    if a.video and not (a.frames and a.out):
        raise SystemExit('--video에는 --frames와 --out이 필요하다(원스FC 작업 폴더를 덮지 않게)')
    forbidden = [] if a.video else FORBIDDEN
    out = Path(a.out or ROOT / 'analysis' / 'work' / 'full' / f'q{a.quarter}') / a.which
    out.mkdir(parents=True, exist_ok=True)
    n = a.frames if a.video else frame_count(a.quarter)
    chunks = plan(n, a.chunk_seconds, forbidden)
    if a.limit:
        chunks = chunks[:a.limit]
    (out / 'plan.json').write_text(json.dumps({'quarter': a.quarter, 'pass': a.which, 'frames': n, 'chunks': chunks, 'excluded_seconds': forbidden, 'video': a.video or None}, indent=1), encoding='utf-8')
    log = out / 'progress.log'
    def say(msg):
        line = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
        print(line, flush=True)
        with log.open('a', encoding='utf-8') as f:
            f.write(line + '\n')
    todo = [c for c in chunks if not (out / f"chunk_{c['start']:06d}_{c['end']:06d}" / 'DONE').exists()]
    say(f'start q{a.quarter} {a.which}: chunks {len(chunks)}, remaining {len(todo)}')
    t_start, done_now = time.time(), 0
    for c in todo:
        d = out / f"chunk_{c['start']:06d}_{c['end']:06d}"
        args = [sys.executable, str(ROOT / 'scripts/analysis_probe.py'), 'detect', '--quarter', str(a.quarter), *(['--video', a.video] if a.video else []),
                '--start', f"{c['start'] / FPS:.2f}", '--end', f"{c['end'] / FPS:.2f}", '--overlay-every', '100000000',
                '--provider', 'webgpu', '--wasm-files', 'default', '--detect-out', str(d)]
        args += ['--modes', 'full', '--with-motion'] + (['--seed-prev'] if c['seed'] else []) if a.which == 'persons' else ['--modes', 'sq420', '--frame-step', '5']
        t0 = time.time()
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
        if proc.returncode != 0:
            say(f"FAIL chunk {c['start']}-{c['end']} rc={proc.returncode}: {(proc.stdout + proc.stderr)[-600:]}")
            sys.exit(proc.returncode)
        det = json.loads((d / 'detections.json').read_text(encoding='utf-8'))
        frames = det.get('frames', [])
        want = len(range(c['start'], c['end'], 5 if a.which == 'ball' else 1))
        aligned = sum(1 for f in frames if f['aligned'])
        stats = {'frames': len(frames), 'expected': want, 'aligned': aligned, 'seconds': round(time.time() - t0, 1),
                 'load_ok': det.get('load', {}).get('ok'), 'external_requests': None}
        net = det.get('network') or []
        stats['external_requests'] = sum(1 for x in net if x and x[0] == 'Network.requestWillBeSent' and not x[1].startswith(('http://127.0.0.1', 'data:', 'blob:')))
        if len(frames) != want or not stats['load_ok']:
            say(f"FAIL chunk {c['start']}-{c['end']} incomplete {stats}")
            sys.exit(3)
        (d / 'DONE').write_text(json.dumps(stats), encoding='utf-8')
        done_now += 1
        per = (time.time() - t_start) / done_now
        left = len(todo) - done_now
        say(f"chunk {c['start']}-{c['end']} ok {stats} | {done_now}/{len(todo)} this run, ETA {left * per / 60:.1f} min")
    say(f'finished q{a.quarter} {a.which}')


if __name__ == '__main__':
    main()
