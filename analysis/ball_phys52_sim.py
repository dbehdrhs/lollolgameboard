"""#52 C5·C6: #22 A 시뮬레이션과 B 가리기 시험에서 #22 추적(배포 설정 noE)과 물리 후처리(analysis/ball_phys.apply_states)를 같은 장면 짝으로 비교한다.

  python3 -m analysis.ball_phys52_sim sim  [--scenes 250 --seed 22]  → analysis/work/issue52/sim.json
  python3 -m analysis.ball_phys52_sim mask                            → analysis/work/issue52/mask.json

analysis/ball_eval_sim.py·ball_eval_mask.py의 함수를 그대로 부른다(그 파일들은 바꾸지 않는다).
B 가리기는 #22에서 이미 쓴 시험이라 '재사용'이다(docs/research/ball-physics-52.md 0.3 C6).
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import ball_phys as PH  # noqa: E402
from analysis import ball_sim as S  # noqa: E402
from analysis import ball_track as BT  # noqa: E402
from analysis import ball_eval_sim as V  # noqa: E402


def sim(n_scenes, seed):
    scenes = S.make_scenes(n_scenes, seed)
    rng = random.Random(7)
    res = {'track22': V._acc(), 'phys': V._acc()}
    changed = 0
    for n, sc in enumerate(scenes):
        states, _, _ = V.run_scene(sc, rng, False, random.Random(7 * 100003 + n), False)
        phys = PH.apply_states(states)
        changed += sum(1 for f in states if phys[f] is not states[f])
        frs = sc['frames']
        for name, st in (('track22', states), ('phys', phys)):
            keys = sorted(st)
            disp = {fr['i']: BT.display_at(st, fr['i'], keys) for fr in frs}
            V._score(res[name], sc, frs, disp, 'new', st)
    return {'scenes': n_scenes, 'seed': seed, 'samples_changed': changed, **{k: V.summary(v) for k, v in res.items()}}


def mask(n, seed):
    from analysis import ball_eval_mask as M
    wins = M.pick_windows(n, seed)
    base = M.summarize(M.run(wins))
    orig = BT.track
    BT.track = lambda frames, dims, *a, **k: PH.apply_states(orig(frames, dims, *a, **k))
    try:
        phys = M.summarize(M.run(wins))
    finally:
        BT.track = orig
    return {'reuse': '#22에서 쓴 시험(재사용)', 'n': n, 'seed': seed, 'track22': base, 'phys': phys}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['sim', 'mask'])
    ap.add_argument('--scenes', type=int, default=250)
    ap.add_argument('--seed', type=int, default=22)
    a = ap.parse_args()
    PH.OUT.mkdir(parents=True, exist_ok=True)
    out = sim(a.scenes, a.seed) if a.mode == 'sim' else mask(60, a.seed)
    (PH.OUT / f'{a.mode}.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(out, ensure_ascii=False))


if __name__ == '__main__':
    main()
