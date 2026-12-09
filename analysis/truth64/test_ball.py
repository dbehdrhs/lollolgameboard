import unittest, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'calib64'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import balljudge as B, ballonly as O


def fr(i, *objs, b=None):
    return {'i': i, 'o': list(objs), **({'b': b} if b else {})}


class T(unittest.TestCase):
    def test_merge_adds_b_ball_only_far_from_a_ball(self):
        a = [fr(i, {'k': 'p', 'key': 1, 'X': 1, 'Y': 1}) for i in range(40)]
        a[10]['o'].append({'k': 'b', 'X': 5, 'Y': 5, 'conf': 'obs'})
        bb = lambda i: fr(i, {'k': 'p', 'key': 1, 'X': 9, 'Y': 9, 'via': 'AB'}, {'k': 'b', 'X': 6, 'Y': 6, 'conf': 'obs', 'via': 'B'}, b='line')
        n = O.merge(a, [bb(10), bb(20), bb(21), bb(0)], 10)
        self.assertEqual(n, 1)                                   # 21번만: 0·10·20번은 A 공(10번) 앞뒤 10프레임 안
        self.assertEqual([o for o in a[21]['o'] if o['k'] == 'b'][0]['via'], 'B')
        self.assertEqual(len([o for o in a[10]['o'] if o['k'] == 'b']), 1)
        self.assertTrue(all(o['X'] == 1 for f in a for o in f['o'] if o['k'] == 'p'))   # 선수 점은 A 그대로
        self.assertEqual(a[20]['b'], 'line')

    def test_breaks_and_shown_follow_app_rule(self):
        ser = [(0, 0, 0, 'A'), (5, 4, 0, 'A'), (6, 10, 0, 'B'), (30, 10, 0, 'B')]
        # 0→5: 4 m / 0.2초 = 초속 20 m(이음, 사이 4프레임 보임). 5→6: 6 m / 0.04초 = 초속 150 m(끊김). 6→30: 간격 24 > 10(세지 않음)
        self.assertEqual(B.breaks(ser), (2, 1))
        self.assertEqual(B.shown(ser), 4 + 4)

    def test_near_share(self):
        players = {0: [(0, 0)], 1: [(50, 0)]}
        self.assertEqual(B.near_share([(0, 2, 0, 'B'), (1, 2, 0, 'B')], players), (0.5, 2))


if __name__ == '__main__':
    unittest.main()
