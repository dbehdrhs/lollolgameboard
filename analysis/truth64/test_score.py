# score.py 공 지표 시험(F4: 정답 공 변수가 덮여 오차가 늘 0이던 결함). WSL python3: python3 analysis/truth64/test_score.py
import sys, os, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score as S

DIMS = {'length': 88.3, 'width': 52.8}
MOMENTS = [{'id': 'M01', 'frame': 100}, {'id': 'M02', 'frame': 200}]
# A 단독: M01 공 정답에서 3 m(맞춤), M02 정답에서 12 m(못 맞춤). 통합: M01은 프레임 101 표본(앞뒤 2프레임 안), M02는 공 없음
FRAMES = {('a', 100): {'o': [{'k': 'b', 'X': 43.0, 'Y': 0.0, 'conf': 'obs'}]},
          ('a', 200): {'o': [{'k': 'b', 'X': 22.0, 'Y': 0.0, 'conf': 'obs'}]},
          ('ab', 101): {'o': [{'k': 'b', 'X': 40.0, 'Y': 4.0, 'conf': 'obs'}]}}
T1 = {'M01': {'n': 14, 'ball': {'kind': 'pos', 'X': 40.0, 'Y': 0.0}}, 'M02': {'n': 14, 'ball': {'kind': 'pos', 'X': 10.0, 'Y': 0.0}}}


class BallScore(unittest.TestCase):
    def setUp(self):
        self.orig = S.frame
        S.frame = lambda kind, i: FRAMES.get((kind, i))

    def tearDown(self):
        S.frame = self.orig

    def test_distance_uses_truth_position(self):
        r = S.score(MOMENTS, T1, {}, DIMS)
        self.assertEqual(r['A']['ball_err'], [3.0, 12.0])
        self.assertEqual((r['A']['ball_hit'], r['A']['ball_den']), (1, 2))
        self.assertEqual(r['AB']['ball_err'], [4.0])
        self.assertEqual((r['AB']['ball_hit'], r['AB']['ball_none']), (1, 1))

    def test_frame_only_ignores_neighbour_sample(self):
        r = S.score(MOMENTS, T1, {}, DIMS, ball_window=(0,))
        self.assertEqual((r['AB']['ball_hit'], r['AB']['ball_none']), (0, 2))


if __name__ == '__main__':
    unittest.main()
