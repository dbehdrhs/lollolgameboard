import unittest
from analysis.calib65 import tfill as T


def fr(i, objs): return {'i': i, 'o': objs}
def P(key, x, y): return {'k': 'p', 'key': key, 'id': 1, 'X': x, 'Y': y}


class Stitch(unittest.TestCase):
    def frames(self, extra=()):
        f = {i: fr(i, []) for i in range(100)}
        for i in range(0, 20): f[i]['o'].append(P('0:1', i * 0.2, 0))
        for i in range(40, 60): f[i]['o'].append(P('0:2', i * 0.2, 0))
        for k, i0, i1, x, y in extra:
            for i in range(i0, i1): f[i]['o'].append(P(k, x, y))
        return f

    def test_joins_and_fills(self):
        f = self.frames(); tr = T.tracks_of(f); pairs = T.stitch(tr)
        self.assertEqual(pairs, [('0:1', '0:2')])
        n = T.fill_players(f, tr, pairs)
        self.assertEqual(n['stitch'], 20)
        o = [o for o in f[30]['o'] if o.get('est')][0]
        self.assertEqual((o['key'], o['via']), ('0:1', 'T')); self.assertAlmostEqual(o['X'], 6.0, 1)

    def test_ambiguous_not_joined(self):
        f = self.frames([('0:3', 40, 60, 8.5, 0.5)])   # 뒤 추적 후보가 둘
        self.assertEqual(T.stitch(T.tracks_of(f)), [])

    def test_other_team_not_joined(self):
        f = self.frames()
        self.assertEqual(T.stitch(T.tracks_of(f), {'0:1': 'team1', '0:2': 'team2'}), [])

    def test_too_far(self):
        f = self.frames(); 
        for i in range(40, 60): f[i]['o'][0]['X'] += 30
        self.assertEqual(T.stitch(T.tracks_of(f)), [])

    def test_dup_guard(self):
        f = self.frames([('0:9', 25, 35, 6.0, 0.5)]); tr = T.tracks_of(f)
        n = T.fill_players(f, tr, [('0:1', '0:2')])
        self.assertGreater(n['dup_skip'], 0)


class Ball(unittest.TestCase):
    def test_path_takes_near_candidates_only(self):
        a, b = (0, 0.0, 0.0), (50, 20.0, 0.0)
        got = T.path(a, b, [(25, 10.0, 0.5, 0.2, 'A'), (25, 10.0, 9.0, 0.25, 'A'), (30, 12.0, 0.2, 0.1, 'B')])
        self.assertEqual([(g[0], g[2]) for g in got], [(25, 0.5), (30, 0.2)])

    def test_path_speed_limit(self):
        self.assertEqual(T.path((0, 0.0, 0.0), (10, 1.0, 0.0), [(5, 0.5, 9.0, 0.29, 'A')]), [])

    def test_clutter(self):
        c = {i: [(5.2, 5.2, 0.1, 'A')] + ([(30.0 + i, 0.0, 0.1, 'A')] if i % 2 else []) for i in range(200)}
        kept, bad = T.clutter(c, 200)
        self.assertEqual(bad, 1); self.assertEqual(sum(map(len, kept.values())), 100)

    def test_hold_same_player(self):
        cpos = {0: (list(range(0, 101)), [(i * 0.1, 0.0) for i in range(0, 101)])}
        add = T.fill_ball({0: (0.5, 0.0), 100: (10.5, 0.0)}, {}, cpos)
        self.assertEqual(len(add), 99); self.assertEqual(add[50]['why'], 'hold'); self.assertAlmostEqual(add[50]['X'], 5.5, 1)

    def test_hold_then_pass(self):
        cpos = {0: (list(range(0, 101)), [(0.0, 0.0)] * 101)}
        add = T.fill_ball({0: (0.5, 0.0), 100: (20.5, 0.0)}, {}, cpos)
        self.assertEqual(add[50]['why'], 'hold'); self.assertEqual(add[99]['why'], 'pass')
        self.assertEqual(sum(o['why'] == 'pass' for o in add.values()), 24)   # 20 m ÷ 초속 20 m = 25프레임 전에 떠남

    def test_lin_and_limits(self):
        add = T.fill_ball({0: (0.0, 0.0), 50: (10.0, 0.0)}, {}, {})
        self.assertEqual((len(add), add[25]['why'], add[25]['conf']), (49, 'lin', 'est')); self.assertAlmostEqual(add[25]['X'], 5.0)
        self.assertEqual(T.fill_ball({0: (0.0, 0.0), 8: (1.0, 0.0)}, {}, {}), {})      # 앱이 잇는 틈
        self.assertEqual(T.fill_ball({0: (0.0, 0.0), 200: (1.0, 0.0)}, {}, {}), {})    # 긴 틈, 붙일 선수 없음
        self.assertEqual(T.fill_ball({0: (0.0, 0.0), 20: (60.0, 0.0)}, {}, {}), {})    # 초속 30 m 넘음


if __name__ == '__main__':
    unittest.main()
