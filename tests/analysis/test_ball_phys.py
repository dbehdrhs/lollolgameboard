import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analysis import ball_phys as P  # noqa: E402


def track(xs, step=5):
    """0.2초 간격 표본, X만 바뀌는 직선(Y=0). None = 위치 모름"""
    return [{'i': k * step, 'st': P.UNK if x is None else P.OBS, 'X': x, 'Y': None if x is None else 0.0} for k, x in enumerate(xs)]


class BallPhysTest(unittest.TestCase):
    def test_single_spike_becomes_estimate_between_neighbours(self):
        s = track([0, 1, 2, 3, 40, 5, 6, 7, 8])          # 0.2초에 37 m = 185 m/s
        fixed = P.decide(s)
        self.assertEqual(list(fixed), [4])
        self.assertEqual(fixed[4][0], 'spike')

    def test_short_run_far_from_long_run_becomes_unknown(self):
        s = track([0, 1, 2, 3, 4, 5, 60, 61, None, None, None, None, None, None, None])
        fixed = P.decide(s)
        self.assertEqual(sorted(fixed), [6, 7])
        self.assertTrue(all(v[0] == 'jump' for v in fixed.values()))

    def test_alternating_objects_keep_one(self):
        s = track([0, 50, 1, 51, 2, 52, 3, 53, 4])       # 두 물체를 번갈아 잡음
        fixed = P.decide(s)
        kept = [k for k in range(len(s)) if k not in fixed]
        self.assertTrue(set(kept) == {0, 2, 4, 6, 8} or set(kept) == {1, 3, 5, 7})

    def test_two_long_runs_are_left_alone(self):
        s = track([0, 1, 2, 3, 4, 60, 61, 62, 63, 64])
        self.assertEqual(P.decide(s), {})

    def test_apply_states_keeps_untouched_objects(self):
        states = {k * 5: {'st': 'obs', 'X': float(x), 'Y': 0.0} for k, x in enumerate([0, 1, 2, 40, 4, 5])}
        out = P.apply_states(states)
        self.assertEqual(out[15]['why'], 'phys_spike')
        self.assertEqual(out[15]['st'], 'est')
        self.assertIs(out[0], states[0])


if __name__ == '__main__':
    unittest.main()
