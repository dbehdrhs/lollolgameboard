"""#22 공 추적 규칙(analysis/ball_track.py) 단위 시험."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import ball_track as BT  # noqa: E402

DIMS = {'length': 95.0, 'width': 56.0}


def fr(i, b2t=None, pool=(), sus=False, reset=False):
    return {'i': i, 'sus': sus, 'reset_before': reset, 'b2t': b2t, 'pool': list(pool), 'persons': [], 'kind': 'sample'}


def ob(X, Y, size=None, dist=None):
    return {'X': X, 'Y': Y, 'conf': 'obs', 'px': (0, 0), 'size': size, 'dist': dist, 's': 0.8}


def run(frames):
    return BT.track(frames, DIMS)


class TrackTest(unittest.TestCase):
    def test_interpolated_estimate_between_supported_observations(self):
        fs = [fr(0, ob(10, 0)), fr(5, ob(11, 0)), fr(10), fr(15), fr(20, ob(14, 0)), fr(25, ob(15, 0))]
        st = run(fs)
        self.assertEqual(st[10]['st'], 'est')
        self.assertAlmostEqual(st[10]['X'], 12.0, places=1)
        self.assertGreaterEqual(st[10]['r'], BT.P['R0'])

    def test_sus_and_cut_are_unknown(self):
        st = run([fr(0, ob(10, 0)), fr(5, ob(11, 0)), fr(10, sus=True), fr(15, reset=True), fr(20, ob(40, 10))])
        self.assertEqual(st[10], {'st': 'unknown', 'why': 'sus'})
        self.assertEqual(st[15]['st'], 'unknown')                   # 컷 앞 관측(5)으로 잇지 않는다. 컷 뒤 관측은 하나뿐이라 속도 모름
        st = run([fr(0, ob(10, 0)), fr(5, ob(11, 0)), fr(15, reset=True), fr(20, ob(40, 10)), fr(25, ob(41, 10))])
        self.assertEqual(st[15]['st'], 'est')                       # 같은 장면 안의 뒤 관측에서만 거꾸로 추정
        self.assertGreater(st[15]['X'], 35)

    def test_far_reappearance_is_deflection(self):
        # 오른쪽으로 10 m/s → 1초 뒤 반대쪽 30 m 지점에 다시 나타남(평균 속도 > INTERP_V)
        fs = [fr(0, ob(10, 0)), fr(5, ob(12, 0)), fr(10), fr(15), fr(20), fr(25, ob(12, 25)), fr(30, ob(12, 26))]
        st = run(fs)
        self.assertEqual(st[15]['st'], 'unknown')
        self.assertEqual(st[15]['why'], 'deflect')

    def test_extrapolation_limit_and_out_of_pitch(self):
        fs = [fr(0, ob(50, 20)), fr(5, ob(50, 22)), fr(10), fr(15), fr(20), fr(25), fr(30), fr(35), fr(60)]
        st = run(fs)
        self.assertEqual(st[10]['st'], 'est')                       # 10 m/s로 바깥쪽: 0.2초 뒤 아직 안
        self.assertTrue(any(st[i]['st'] == 'unknown' and st[i]['why'] == 'out' for i in (20, 25, 30, 35)))
        self.assertEqual(st[60]['st'], 'unknown')                   # 2초 넘음

    def test_isolated_spike_removed(self):
        fs = [fr(0, ob(10, 0)), fr(5, ob(10.5, 0)), fr(10, ob(40, 20)), fr(15, ob(11.5, 0)), fr(20, ob(12, 0))]
        st = run(fs)
        self.assertNotEqual(st[10]['st'], 'obs')

    def test_size_consistency_rejects_oversized_low_candidate(self):
        good = {'X': 11.0, 'Y': 0.0, 's': 0.1, 'size': 10.0, 'dist': 34.0, 'px': (1, 1)}      # 크기비 1.0
        shoe = {'X': 11.2, 'Y': 0.0, 's': 0.2, 'size': 30.0, 'dist': 34.0, 'px': (2, 2)}      # 크기비 3.0
        st = run([fr(0, ob(10, 0)), fr(5, ob(10.5, 0)), fr(10, pool=[shoe]), fr(15, ob(11.5, 0)), fr(20, ob(12, 0))])
        self.assertNotEqual(st[10]['st'], 'obs')
        st = run([fr(0, ob(10, 0)), fr(5, ob(10.5, 0)), fr(10, pool=[good, shoe]), fr(15, ob(11.5, 0)), fr(20, ob(12, 0))])
        self.assertEqual(st[10]['st'], 'obs')
        self.assertEqual(st[10]['px'], (1, 1))

    def test_baseline_display_matches_app_rule(self):
        balls = {0: (10, 0), 10: (12, 0)}
        sus = {i: 0 for i in range(0, 20)}
        self.assertEqual(BT.baseline_display(balls, sus, 0), (10, 0))
        self.assertAlmostEqual(BT.baseline_display(balls, sus, 5)[0], 11.0)    # 샘플 하나 빠짐: 앞뒤 보간
        self.assertIsNone(BT.baseline_display(balls, sus, 15))                  # 뒤 공 없음, 5프레임 넘음


if __name__ == '__main__':
    unittest.main()
