"""속도·이동거리(추적 ID 단위) 계산 규칙 고정."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'analysis'))
import speed_stats as S  # noqa: E402


def line(n, v_ms, start=0, sus=0):
    return [(start + i, v_ms * i / 25, 0.0, sus) for i in range(n)]


class SpeedTests(unittest.TestCase):
    def test_constant_speed_distance_and_zones(self):
        per, sp, tot, st, _ = S.compute({'0:1': line(101, 3.0)}, {'0:1': 'team1'}, window=15)
        c = per['0:1']['clean']
        self.assertAlmostEqual(c['distance_m'], 12.0, delta=0.1)
        self.assertAlmostEqual(c['mean_kmh'], 10.8, delta=0.2)
        self.assertGreater(c['zones']['jog']['m'], 11.5)
        self.assertEqual(st['filtered'], 0)
        self.assertEqual(tot['team1']['clean']['ids'], 1)

    def test_gap_and_teleport_break_runs(self):
        pts = line(20, 2.0) + [(40, 3.0, 0.0, 0)] + [(41, 50.0, 0.0, 0), (42, 50.1, 0.0, 0)]
        runs, tele = S.runs_of(pts)
        self.assertEqual(len(runs), 3); self.assertEqual(tele, 1)

    def test_impossible_speed_filtered_and_sus_excluded_from_clean(self):
        per, sp, tot, st, _ = S.compute({'0:1': line(60, 12.0)}, {}, window=1)
        self.assertGreater(st['filtered'], 0); self.assertNotIn('0:1', per)
        per, *_ = S.compute({'0:2': line(60, 2.0, sus=1)}, {}, window=15)
        self.assertEqual(per['0:2']['clean']['distance_m'], 0.0)
        self.assertGreater(per['0:2']['all']['distance_m'], 4.0)

    def test_sprint_needs_one_second(self):
        steps = [(i * 5, 1.2, 0.2, 6.0, 0) for i in range(4)] + [(100, 0.2, 0.2, 1.0, 0)] + [(200 + i * 5, 1.2, 0.2, 6.0, 0) for i in range(5)]
        self.assertEqual(S.summarize(steps)['sprints'], 1)

    def test_protected_range_refused(self):
        with self.assertRaises(SystemExit):
            sys.argv = ['x', '--quarter', '1', '--range', '7400:7600']
            S.main()

    def test_jump_frames_drop_steps(self):
        per, _, _, st, _ = S.compute({'0:1': line(101, 3.0)}, {}, window=15, jumps={50})
        self.assertEqual(st['dropped']['jump'], 1)
        self.assertEqual([r[1] for r in S.compute.dropped['0:1']], ['jump'])   # 걸음별 사유 기록
        self.assertAlmostEqual(per['0:1']['clean']['distance_m'], 12.0 - 0.6, delta=0.15)

    def test_box_height_jump_is_id_mix(self):
        h = {'0:1': {i: (100.0 if i < 50 else 150.0) for i in range(101)}}
        _, _, _, st, _ = S.compute({'0:1': line(101, 3.0)}, {}, window=15, heights=h)
        self.assertGreaterEqual(st['dropped']['idmix'], 1)
        # 다른 선수들도 같은 비율로 커지면(화면 줌) 버리지 않는다
        h = {k: {i: (100.0 if i < 50 else 150.0) for i in range(101)} for k in ('0:1', '0:2', '0:3')}
        tr = {k: line(101, 3.0) for k in h}
        _, _, _, st, _ = S.compute(tr, {}, window=15, heights=h)
        self.assertEqual(st['dropped']['idmix'], 0)

    def test_far_steps_kept_in_distance_but_not_in_speed_metrics(self):
        cam = {'X': 0.0, 'Y': 100.0, 'Z': 3.0}   # 카메라에서 100m: 모두 먼 쪽
        per, sp, tot, st, _ = S.compute({'0:1': line(101, 8.0)}, {'0:1': 'team1'}, window=15, cam=cam, far_m=30.0)
        c = per['0:1']['clean']
        self.assertAlmostEqual(c['distance_m'], 32.0, delta=0.3)
        self.assertEqual(c['max_kmh_1s'], 0.0); self.assertEqual(c['sprints'], 0); self.assertIsNone(c['mean_kmh'])
        self.assertAlmostEqual(c['far_distance_m'], c['distance_m'], delta=0.1)
        self.assertTrue(all(r[3] == 1 for r in sp['0:1']))
        near = S.compute({'0:1': line(101, 8.0)}, {}, window=15, cam={'X': 0.0, 'Y': 5.0, 'Z': 3.0}, far_m=30.0)[0]['0:1']['clean']
        self.assertGreater(near['max_kmh_1s'], 28.0)

    def test_common_drift_and_shift(self):
        tr = {f'0:{k}': [(i, 6.0 * i / 25 + k, float(k), 0) for i in range(60)] for k in range(6)}   # 6명이 같은 쪽으로 21.6 km/h
        self.assertTrue(S.common_drift_frames(tr, 15))
        tr2 = {f'0:{k}': [(i, (6.0 if k % 2 else -6.0) * i / 25, float(k), 0) for i in range(60)] for k in range(6)}   # 반대 방향
        self.assertFalse(S.common_drift_frames(tr2, 15))
        vx, vy = (2, 4, 6, 8, 10, 6), (-3, 3, 0, -3, 3, 0)   # 같은 쪽으로 달리지만 속도·방향이 제각각(역습): 중앙값 21.6 km/h, 퍼짐 큼 → 버리지 않음
        tr4 = {f'0:{k}': [(i, vx[k] * i / 25, 20.0 * k + vy[k] * i / 25, 0) for i in range(60)] for k in range(6)}
        self.assertFalse(S.common_drift_frames(tr4, 15))
        tr3 = {f'0:{k}': [(i, (1.0 if i >= 30 else 0.0) + k, 0.0, 0) for i in range(60)] for k in range(5)}
        self.assertEqual(S.common_shift_frames(tr3), {30})


if __name__ == '__main__':
    unittest.main()
