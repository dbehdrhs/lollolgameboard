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

    def test_v3_needs_team_and_tighter_radius(self):
        a, b = track('a', 0, 100, 0, 2, team='unknown', conf=None), track('b', 125, 200, 10, 2, team='unknown', conf=None)
        self.assertEqual(len(R.relink([a, b], 1)), 1)
        self.assertEqual(R.relink([a, b], 3), [])                                       # 둘 다 확신 팀 없음
        self.assertEqual(len(R.relink([track('a', 0, 100, 0, 2), b], 3)), 1)           # 한쪽만 확신이면 잇는다
        far = track('b', 125, 200, 13, 2)                                               # 1초 공백, 예측과 3 m
        self.assertEqual(len(R.relink([track('a', 0, 100, 0, 2), far], 1)), 1)         # 1판 반경 3.5 m
        self.assertEqual(R.relink([track('a', 0, 100, 0, 2), far], 3), [])              # 3판 반경 2.5 m

    def test_v3_long_gap_margin(self):
        a = track('a', 0, 100, 0, 0)
        b, c = track('b', 150, 250, 1, 0), track('c', 150, 250, 3.5, 0)                 # 2초 공백, d 1 m, 다음 3.5 m
        self.assertEqual(len(R.relink([a, b, c], 1)), 1)                                # max(2, 3) ≤ 3.5
        self.assertEqual(R.relink([a, b, c], 3), [])                                    # max(3, 4) > 3.5

    def test_jumps_marks_fast_move_near_cut(self):
        s = [[f, 0, 300, 30, 380, 0, None, None, (0 if f < 200 else 20) + f / 25, 10.0] for f in range(0, 400, 5)]
        t = {'s': s}
        self.assertTrue(R.jumps(t, COLS, 200))       # 200프레임에서 20 m 뜀
        self.assertFalse(R.jumps(t, COLS, 300))      # 끊는 점 ±3초 밖의 뜀은 보지 않음
        self.assertFalse(R.jumps({'s': [r[:8] + [r[0] / 25 * 9, 10.0] for r in s]}, COLS, 200))   # 9 m/s는 통과

    def test_wilson(self):
        lo, hi = R.wilson(11, 522)
        self.assertAlmostEqual(lo, 0.0118, places=3)
        self.assertAlmostEqual(hi, 0.0374, places=3)


    def test_v5_group_vote_pools_reads(self):
        tr = [{'key': 'a', 'start': 0, 'end': 50}, {'key': 'b', 'start': 60, 'end': 100}, {'key': 'c', 'start': 0, 'end': 40}]
        by = {'a': [{'text': '23', 'f': 10, 'pmin': 0.9}], 'b': [{'text': '23', 'f': 70, 'pmin': 0.9}]}   # 하나씩이면 각각 미확정
        g = R.group_votes(tr, [{'from': 'a', 'to': 'b'}], by)
        self.assertEqual([(x['keys'], x['vote'], x.get('number')) for x in g], [(['a', 'b'], 'estimated', 23)])
        self.assertEqual([t.get('number') for t in R.with_group_numbers(tr, g)], [23, 23, None])

    def test_v6_group_number_skips_other_confident_team(self):
        # a·b(team1)가 23을 읽고, 팀 불명 m을 거쳐 이어진 c는 확신 team2 → c에는 안 붙음. m(확신 아님)에는 붙음
        tr = [{'key': 'a', 'start': 0, 'end': 50, 'team': 'team1', 'team_conf': 0.9}, {'key': 'm', 'start': 60, 'end': 80, 'team': 'team1', 'team_conf': 0.3},
              {'key': 'c', 'start': 90, 'end': 120, 'team': 'team2', 'team_conf': 1.0}, {'key': 'b', 'start': 130, 'end': 150, 'team': 'team1', 'team_conf': 0.9}]
        by = {'a': [{'text': '23', 'f': 10, 'pmin': 0.9}], 'b': [{'text': '23', 'f': 140, 'pmin': 0.9}]}
        g = R.group_votes(tr, [{'from': 'a', 'to': 'm'}, {'from': 'm', 'to': 'c'}, {'from': 'c', 'to': 'b'}], by)
        self.assertEqual((g[0]['number'], g[0]['number_team'], g[0]['number_keys']), (23, 'team1', ['a', 'm', 'b']))
        self.assertEqual([t.get('number') for t in R.with_group_numbers(tr, g)], [23, 23, None, 23])

    def test_v5_play_window_cuts_excluded(self):
        skip = lambda f: 100 <= f <= 200
        self.assertEqual(R.play_window(230, 250, skip), [[201, 230], [250, 300]])
        self.assertEqual(R.play_window(500, 520, skip), [[450, 500], [520, 570]])
        self.assertEqual(R.play_window(60, 80, skip), [[10, 60], [80, 99]])

    def test_v5_crowded_counts_same_team_near(self):
        row = lambda f, x: [f, 0, 0, 1, 1, 0, None, None, x, 0.0]
        a = {'key': 'a', 'team': 'team1', 'start': 0, 'end': 100, 's': [row(f, 0) for f in range(0, 101, 5)]}
        b = {'key': 'b', 'team': 'team1', 'start': 110, 'end': 200, 's': [row(f, 1) for f in range(110, 201, 5)]}
        mates = [{'key': f'm{i}', 'team': 'team1', 'start': 0, 'end': 300, 's': [row(f, 2 + i * 0.5) for f in range(0, 301, 5)]} for i in range(2)]
        foe = {'key': 'o', 'team': 'team2', 'start': 0, 'end': 300, 's': [row(f, 0.5) for f in range(0, 301, 5)]}

        def alive(ts):
            return lambda f: [(t, p) for t in ts if (p := R.sample_at(t, f)) is not None]
        self.assertTrue(R.crowded(a, b, alive(mates), 10))
        self.assertFalse(R.crowded(a, b, alive(mates[:1]), 10))          # 1명이면 2판 조건 아님
        self.assertTrue(R.crowded(a, b, alive(mates[:1]), 10, min_n=1))
        self.assertFalse(R.crowded(a, b, alive([foe, foe]), 10))         # 상대 팀은 세지 않음
        self.assertFalse(R.crowded(a, b, alive(mates), 20))              # 공백 0.6초 넘음

    def test_v5_follow_time_moves_to_next(self):
        row = lambda f: [f, 0, 0, 1, 1, 0, None, None, 0.0, 0.0]
        tk = {'a': {'key': 'a', 'start': 0, 'end': 50, 's': [row(f) for f in range(0, 51, 5)]},
              'b': {'key': 'b', 'start': 60, 'end': 100, 's': [row(f) for f in range(60, 101, 5)]}}
        self.assertEqual(R.follow_time(tk, None, 'a', 0, 100), 51)
        self.assertEqual(R.follow_time(tk, {'a': 'b'}, 'a', 0, 100), 92)

if __name__ == '__main__':
    unittest.main()
