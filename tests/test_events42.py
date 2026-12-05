import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import events42 as V  # noqa: E402


def tab_of(rows, players=()):
    """rows: [(frame, state, X, Y)] → events 표 형식"""
    return {f: {'b': (st, x, y), 'p': list(players), 'sus': False} for f, st, x, y in rows}


class Events42Tests(unittest.TestCase):
    def test_shot_speed_needs_three_obs_same_direction(self):
        t = tab_of([(0, 0, 10, 0), (5, 0, 14, 0), (10, 0, 18, 0)])          # 0.2초에 4 m = 20 m/s, 곧게
        self.assertAlmostEqual(V.ball_speed2(list(t), t, 0)[0], 20.0)
        t = tab_of([(0, 0, 10, 0), (5, 0, 24, 0), (10, 0, 28, 0)])          # 첫 쌍 70 m/s(튐)
        self.assertIsNone(V.ball_speed2(list(t), t, 0))
        t = tab_of([(0, 0, 10, 0), (5, 0, 14, 0), (10, 0, 14, 4)])          # 90° 꺾임
        self.assertIsNone(V.ball_speed2(list(t), t, 0))
        t = tab_of([(0, 0, 10, 0), (5, 1, 14, 0), (10, 0, 18, 0)])          # 실측 둘뿐
        self.assertIsNone(V.ball_speed2(list(t), t, 0))

    def test_turnover_held_for_estimated_ball_and_contest(self):
        a = {'f1': 0, 'team': 'team1', 'raw_team': 'team1'}
        b = {'f0': 5, 'n': 2, 'pX0': 0.5, 'pY0': 0.0}
        rows = [(0, 0, 0, 0), (5, 0, 0, 0)]
        far = [('x', 'team1', 5.0, 0.0, 1.0)]
        t = tab_of(rows, far)
        idx = {f: i for i, f in enumerate(t)}
        self.assertEqual(V.turnover_ok(a, b, list(t), idx, t), (True, None))
        near = [('x', 'team1', 1.2, 0.0, 1.0)]                              # 잃은 팀이 0.7 m 더 멂 → 경합, 새 소유 2표본 < 4
        t = tab_of(rows, near)
        self.assertEqual(V.turnover_ok(a, b, list(t), idx, t), (False, 'contest'))
        self.assertEqual(V.turnover_ok(a, {**b, 'n': 4}, list(t), idx, t), (True, None))
        t = tab_of([(0, 0, 0, 0), (5, 1, 0, 0)], far)                         # 새 소유 시작이 추정 공
        self.assertEqual(V.turnover_ok(a, b, list(t), idx, t)[1], 'est_edge')

    def test_c_shot_speed_two_obs_capped(self):
        t = tab_of([(0, 0, 10, 0), (5, 0, 14, 0)])                          # 실측 2개, 20 m/s
        self.assertAlmostEqual(V.ball_speed_c(list(t), t, 0)[0], 20.0)
        t = tab_of([(0, 0, 10, 0), (5, 0, 20, 0)])                          # 50 m/s = 튐
        self.assertIsNone(V.ball_speed_c(list(t), t, 0))

    def test_c_turnover_needs_obs_within_04s(self):
        a = {'f1': 0, 'team': 'team1', 'raw_team': 'team1'}
        b = {'f0': 10, 'n': 2, 'pX0': 0.5, 'pY0': 0.0}
        far = [('x', 'team1', 5.0, 0.0, 1.0)]
        t = tab_of([(0, 1, 0, 0), (5, 1, 0, 0), (10, 1, 0, 0), (15, 0, 0, 0)], far)   # 바뀐 시각 0.2초 뒤 실측
        idx = {f: i for i, f in enumerate(t)}
        self.assertEqual(V.turnover_ok_c(a, b, list(t), idx, t), (True, None))
        t = tab_of([(0, 1, 0, 0), (5, 1, 0, 0), (10, 1, 0, 0), (15, 1, 0, 0), (25, 0, 0, 0)], far)   # 실측이 0.6초 뒤
        self.assertEqual(V.turnover_ok_c(a, b, list(t), {f: i for i, f in enumerate(t)}, t), (False, 'no_obs_near'))

    def test_play_window_clips_protected(self):
        self.assertEqual(V.play_window(1, 100.0), [97.0, 103.0])
        self.assertEqual(V.play_window(1, 298.5), [295.5, 300.0])
        self.assertEqual(V.play_window(1, 311.0), [310.0, 314.0])
        self.assertIsNone(V.play_window(1, 305.0))


if __name__ == '__main__':
    unittest.main()
