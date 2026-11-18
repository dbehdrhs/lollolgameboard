import unittest

from analysis import team_colors as T


def hist(**kw):
    names = ['red', 'orange', 'yellow', 'yg', 'green', 'gc', 'cyan', 'azure', 'blue', 'violet', 'magenta', 'rose', 'dark', 'grey', 'white']
    h = [0.0] * 15
    for k, v in kw.items():
        h[names.index(k)] = v
    return h


class TeamColorsTest(unittest.TestCase):
    def test_gk_rules(self):
        self.assertEqual(T.gk_color(hist(orange=.6, dark=.3)), 'yellow')                 # 노랑(30–60°)·검정
        self.assertEqual(T.gk_color(hist(blue=.6, dark=.3)), 'blue')
        self.assertIsNone(T.gk_color(hist(azure=.3, white=.4)))                          # 흰·하늘 팀 선수
        self.assertIsNone(T.gk_color(hist(blue=.5, rose=.2, white=.1)))                  # 빨강 섞인 파랑은 제외
        self.assertIsNone(T.gk_color(hist(red=.25, rose=.45)))

    def test_pick_samples_skips_overlap_edges_low_score_and_protected(self):
        b = [100, 100, 120, 160]
        dets = [(1, b, .9), (2, b, .5), (3, [0, 100, 20, 160], .9), (4, b, .9), (7600, b, .9), (5, b, .9)]
        boxes = {4: [b, [110, 110, 130, 170]]}
        got = [f for f, _ in T.pick_samples(dets, boxes)]
        self.assertEqual(got, [1, 5])

    def test_pick_samples_spreads_over_track_life(self):
        b = [100, 100, 120, 160]
        dets = [(i, b, .9) for i in range(100)]
        got = [f for f, _ in T.pick_samples(dets, {}, n=5)]
        self.assertEqual(got, [0, 25, 50, 74, 99])

    def test_kmeans_separates_two_obvious_groups(self):
        xs = [[1, 0], [1.1, 0], [0.9, 0.1], [0, 1], [0.1, 1.1], [0, 0.9]]
        _, cs, lab = T.kmeans(xs, [1] * 6, 2)
        self.assertEqual(len(set(lab[:3])), 1); self.assertEqual(len(set(lab[3:])), 1); self.assertNotEqual(lab[0], lab[3])

    def test_split_runs_needs_two_solid_runs(self):
        seq = [(10, 'team1'), (20, 'team1'), (30, 'team1'), (40, 'team2'), (50, 'team2')]
        self.assertEqual(T.split_runs(seq, 0, 60), [{'from': 0, 'to': 35, 'team': 'team1', 'n': 3}, {'from': 36, 'to': 60, 'team': 'team2', 'n': 2}])
        self.assertIsNone(T.split_runs([(10, 'team1'), (20, 'team2'), (30, 'team1'), (40, 'team1')], 0, 60))   # 1개짜리 튐은 안 나눔
        segs = T.split_runs([(10, 'team1'), (20, 'team1'), (30, 'team2'), (40, 'team1'), (50, 'team1'), (60, 'gk'), (70, 'gk')], 0, 80)
        self.assertEqual([s['team'] for s in segs], ['team1', 'gk'])
        self.assertEqual(segs[0]['from'], 0); self.assertEqual(segs[-1]['to'], 80)


if __name__ == '__main__':
    unittest.main()


class SleeveFixTest(unittest.TestCase):
    def test_white_heavy_red_sample_counts_as_team2(self):
        import math
        x = [0.0] * 15; x[0] = math.sqrt(0.3); x[14] = math.sqrt(0.35)
        self.assertEqual(T.sleeve_fix('team1', x), 'team2')
        x[14] = math.sqrt(0.2)
        self.assertEqual(T.sleeve_fix('team1', x), 'team1')
        self.assertEqual(T.sleeve_fix('gk', [0.0] * 14 + [1.0]), 'gk')
