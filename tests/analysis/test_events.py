"""#39 경기 이벤트 규칙(docs/research/events-39.md 2절)을 합성 자료로 고정."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import events as E  # noqa: E402

DIMS = {'length': 95.0, 'goal_width': 7.32, 'box_depth': 16.5, 'box_width': 40.32}


def tab_from(ball, people, sus=()):
    """ball: {frame: (state, X, Y)}, people: {frame: [(key, team, X, Y)]}"""
    out = {}
    for f in sorted(ball):
        out[f] = {'b': ball[f], 'p': [(k, t, x, y, 0.9) for k, t, x, y in people.get(f, [])], 'sus': f in sus}
    return out


def walk(f0, f1, x0, y0, x1, y1):
    n = (f1 - f0) // 5
    return {f0 + 5 * i: (x0 + (x1 - x0) * i / max(1, n), y0 + (y1 - y0) * i / max(1, n)) for i in range(n + 1)}


class EventRules(unittest.TestCase):
    def build(self, ball_path, holders, extra_people=None, sus=()):
        ball = {f: (0, x, y) for f, (x, y) in ball_path.items()}
        people = {}
        for f in ball:
            people[f] = list(extra_people or [])
            for key, team, f0, f1, (x, y) in holders:
                if f0 <= f <= f1:
                    people[f].append((key, team, x, y))
        return tab_from(ball, people, sus)

    def test_pass_between_teammates(self):
        # 0–0.8초 A(team1)가 (40,0)에서 공, 0.8–1.6초 공이 (50,0)으로 굴러감, 1.6–2.4초 B(team1)가 받음
        path = {**walk(0, 20, 40, 0, 40, 0), **walk(20, 40, 40, 0, 50, 0), **walk(40, 60, 50, 0, 50, 0)}
        tab = self.build(path, [('a', 'team1', 0, 20, (40.5, 0)), ('b', 'team1', 40, 60, (50.5, 0))])
        segs = E.possession(tab, 2.5, 'team2', 95)
        self.assertEqual([s['key'] for s in segs], ['a', 'b'])
        att = {'defends_low_x': 'team2', 'segments': []}
        ev = E.events(tab, segs, 2.5, 16.7, att, DIMS)
        self.assertEqual([e['type'] for e in ev], ['pass'])
        self.assertEqual(ev[0]['team'], 'team1'); self.assertEqual(ev[0]['ball'], 'obs')
        self.assertAlmostEqual(ev[0]['t'], 0.8)

    def test_turnover_and_unknown_gap_blocks_event(self):
        path = {**walk(0, 20, 40, 0, 40, 0), **walk(20, 40, 40, 0, 50, 0), **walk(40, 60, 50, 0, 50, 0)}
        holders = [('a', 'team1', 0, 20, (40.5, 0)), ('c', 'team2', 40, 60, (50.5, 0))]
        tab = self.build(path, holders)
        att = {'defends_low_x': 'team2', 'segments': []}
        ev = E.events(tab, E.possession(tab, 2.5, 'team2', 95), 2.5, 16.7, att, DIMS)
        self.assertEqual([(e['type'], e['lost'], e['team']) for e in ev], [('turnover', 'team1', 'team2')])
        # 사이에 공 '모름' 표본 하나 → 이벤트 없음
        tab[30]['b'] = (2, None, None)
        ev = E.events(tab, E.possession(tab, 2.5, 'team2', 95), 2.5, 16.7, att, DIMS)
        self.assertEqual(ev, [])

    def test_short_touch_and_same_player_and_short_travel(self):
        path = walk(0, 60, 40, 0, 40, 0)
        # 한 표본만 가까움 → 소유 조각 아님
        tab = self.build(path, [('a', 'team1', 0, 0, (40.5, 0))])
        self.assertEqual(E.possession(tab, 2.5, None, 95), [])
        # 공이 3 m 안에서만 움직이고 키만 바뀜(추적 끊김) → 패스 아님
        path = {**walk(0, 20, 40, 0, 40, 0), **walk(25, 45, 41, 0, 41, 0)}
        tab = self.build(path, [('a', 'team1', 0, 20, (40.5, 0)), ('a2', 'team1', 25, 45, (41.5, 0))])
        segs = E.possession(tab, 2.5, None, 95)
        self.assertEqual(len(segs), 2)
        self.assertEqual(E.events(tab, segs, 2.5, 16.7, {'defends_low_x': None, 'segments': []}, DIMS), [])

    def test_shot_toward_attacked_goal(self):
        # team1이 낮은 쪽을 지킴 → X=95 골문 공격. A가 (70,0)에서 공, 그 뒤 20 m/s로 골문 쪽
        path = {**walk(0, 20, 70, 0, 70, 0), **walk(20, 40, 70, 0, 86, 0)}
        tab = self.build(path, [('a', 'team1', 0, 20, (70.5, 0))])
        segs = E.possession(tab, 2.5, 'team1', 95)
        ev = E.events(tab, segs, 2.5, 16.7, {'defends_low_x': 'team1', 'segments': []}, DIMS)
        self.assertEqual([e['type'] for e in ev], ['shot'])
        self.assertEqual(ev[0]['reach'], 'goal_front')
        # 같은 공이 자기 골문(X=0) 쪽 방향이면 슛 아님
        ev = E.events(tab, segs, 2.5, 16.7, {'defends_low_x': 'team2', 'segments': []}, DIMS)
        self.assertEqual(ev, [])

    def test_direction_votes_and_gk_team(self):
        f = {}
        for i in range(10):
            f[i * 5] = [(f'a{j}', 'team1', 10 + j * 5, 0) for j in range(5)] + [(f'b{j}', 'team2', 15 + j * 5, 0) for j in range(5)]
        tab = tab_from({k: (0, 50, 0) for k in f}, f)
        att = E.attack(tab)
        self.assertEqual(att['defends_low_x'], 'team1')
        self.assertEqual(E.team_of('gk', 5, 'team1', 95), 'team1')
        self.assertEqual(E.team_of('gk', 90, 'team1', 95), 'team2')
        self.assertIsNone(E.team_of('gk', 5, None, 95))
        self.assertIsNone(E.team_of('split', 5, 'team1', 95))
        self.assertEqual(E.attacks_goal_x('team1', 'team1', 95), 95)

    def test_params_are_clipped(self):
        self.assertEqual(E.pct([1, 2, 3, 4, 5], 0.5), 3)
        self.assertIsNone(E.pct([], 0.5))


if __name__ == '__main__':
    unittest.main()
