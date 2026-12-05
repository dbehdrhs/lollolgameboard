import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import track_relink as R  # noqa: E402

COLS = ['frame', 'x0', 'y0', 'x1', 'y1', 'max_iou_with_other_person', 'board_X_m', 'board_Y_m', 'ground_X_m', 'ground_Y_m']


def track(key, f0, f1, x0, vx, team='team1', conf=0.9, number=None, h=80):
    s = [[f, 0, 300, 30, 300 + h, 0, None, None, x0 + vx * (f - f0) / 25, 10.0] for f in range(f0, f1 + 1, 5)]
    return R.prep({'key': key, 'team': team, 'team_conf': conf, 'number': number, 'start': f0, 'end': f1, 's': s}, COLS)


class RelinkTests(unittest.TestCase):
    def test_joins_continuation(self):
        a, b = track('a', 0, 100, 0, 2), track('b', 125, 200, 10, 2)   # 1초 공백, 예측 자리 10 m
        self.assertEqual([(l['from'], l['to']) for l in R.relink([a, b])], [('a', 'b')])

    def test_rejects_other_team_and_number(self):
        a = track('a', 0, 100, 0, 2)
        self.assertEqual(R.relink([a, track('b', 125, 200, 10, 2, team='team2')]), [])
        self.assertEqual(R.relink([track('a', 0, 100, 0, 2, number=7), track('b', 125, 200, 10, 2, number=9)]), [])
        self.assertEqual(len(R.relink([a, track('b', 125, 200, 10, 2, team='team2', conf=0.4)])), 1)   # 낮은 신뢰는 막지 않음

    def test_rejects_overlap_far_and_ambiguous(self):
        a = track('a', 0, 100, 0, 2)
        self.assertEqual(R.relink([a, track('b', 100, 200, 8, 2)]), [])        # 같은 프레임에 표본
        self.assertEqual(R.relink([a, track('b', 125, 200, 20, 2)]), [])       # 반경 3.5 m 밖
        self.assertEqual(R.relink([a, track('b', 125, 200, 10, 2), track('c', 130, 200, 11, 2)]), [])   # 다음 후보가 가까움

    def test_groups_follow_chain(self):
        links = [{'from': 'a', 'to': 'b'}, {'from': 'b', 'to': 'c'}]
        self.assertEqual(R.groups(['a', 'b', 'c', 'd'], links), {'a': 'a', 'b': 'a', 'c': 'a', 'd': 'd'})


if __name__ == '__main__':
    unittest.main()
