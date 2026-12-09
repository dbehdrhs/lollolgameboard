# Windows Python(numpy·scipy), 프로젝트 폴더에서: python -m analysis.calib65.test_tintegrate
import unittest
import numpy as np
from analysis.calib65 import tintegrate as M


class T(unittest.TestCase):
    def test_track_b_keeps_id_and_cuts(self):
        dets = {0: [[0, 0, 10, 20], [100, 0, 110, 20]], 1: [[101, 0, 111, 20], [1, 0, 11, 20]], 2: [[2, 0, 12, 20]], 3: [[3, 0, 13, 20]]}
        t = M.track_b(dets, cuts=[3])
        self.assertEqual(t[1], [t[0][1], t[0][0]])      # 순서가 바뀌어도 같은 번호
        self.assertEqual(t[2], [t[0][0]])
        self.assertNotIn(t[3][0], t[0])                 # 편집 구간이 바뀌면 새 번호

    def test_eligible_needs_enough_agreeing_frames(self):
        mk = lambda fr, ok: (fr, np.concatenate([[0], np.cumsum(ok)]))
        self.assertTrue(M.eligible(mk(list(range(30)), [1] * 30), 10))
        self.assertFalse(M.eligible(mk(list(range(10)), [1] * 10), 5))            # 함께 보인 프레임이 적다
        self.assertFalse(M.eligible(mk(list(range(30)), [1] * 15 + [0] * 15), 10))   # 절반만 맞는다
        self.assertFalse(M.eligible(mk(list(range(30)), [1] * 30), 200))          # 창 밖

    def test_offsets_fill_and_ramp(self):
        d = np.array([4.0, 0.0])
        off = M.offsets(list(range(0, 60)), {10: d, 20: d})
        self.assertTrue(np.allclose(off[15], d))                 # 틈은 이어 쓴다
        self.assertTrue(np.allclose(off[21], d * (1 - 1 / M.RAMP)))   # 끝은 천천히 0으로
        self.assertNotIn(20 + M.RAMP, off)
        self.assertNotIn(10, off)

    def test_merge_ball_prefers_b_and_carries_offset(self):
        A = {0: (10.0, 0.0), 5: (11.0, 0.0), 10: (12.0, 0.0)}
        B = {1: (10.5, 1.0)}                                      # 0번 A 공과 같은 때, 1.1 m 차이
        out = M.merge_ball(A, B)
        self.assertNotIn(0, out); self.assertEqual(out[1][2], 'B')
        self.assertEqual(out[5][2], 'Ao'); self.assertGreater(out[5][1], 0)    # 차이를 이어 쓴 A 공
        self.assertLess(out[10][1], out[5][1])

    def test_merge_ball_disagreement_keeps_the_continuing_one(self):
        A = {0: (10.0, 0.0), 5: (11.0, 0.0), 10: (12.0, 0.0)}
        out = M.merge_ball(A, {6: (40.0, 20.0)})                 # B 공이 30 m 밖: 이웃 A 공과 이어지는 A를 쓴다
        self.assertIn(5, out); self.assertNotIn(6, out)
        out = M.merge_ball({5: (11.0, 0.0)}, {6: (40.0, 20.0)})  # 가릴 이웃이 없으면 둘 다 뺀다
        self.assertEqual(out, {})


class V(unittest.TestCase):
    def test_verdict_thresholds_and_missing_truth(self):
        from analysis.calib65 import judge65 as Jd
        pair = {'a': {'jump_rate': 0.015}, 'map': {'jump_rate': 0.019, 'AB_px': 100}, 'null': {'AB_px': 25}}
        ball = {'A': {'break_rate': 0.08, 'shown_frames': 1000}, 'map': {'break_rate': 0.09, 'shown_frames': 1100, 'b_near': (0.4, 10), 'b_near_null': (0.2, 10)}}
        cnt = {'truth_players': 557, 'A': {'missing': 117, 'excess': 2}, 'map': {'missing': 110, 'excess': 5}}
        sc = {'A': {'ball_hit': 1, 'ball_none': 17}, 'AB': {'ball_hit': 5, 'ball_none': 12}}
        self.assertTrue(Jd.verdict(pair, ball, cnt, sc)['adopt'])                       # 모두 문턱에 걸침
        cnt['map']['excess'] = 6
        v = Jd.verdict(pair, ball, cnt, sc)
        self.assertFalse(v['adopt']); self.assertFalse(v['judgments']['4_excess']['ok'])
        cnt.update(truth_players=700)                                                   # 정답 선수가 많은 경기는 문턱도 같은 비율로: round(6.3) = 6
        v = Jd.verdict(pair, ball, cnt, sc)
        self.assertEqual(v['judgments']['4_excess']['ref'], 6); self.assertTrue(v['adopt'])
        cnt.update(truth_players=500)                                                   # 4.5는 5로 올린다(짝수 반올림이면 4)
        self.assertEqual(Jd.verdict(pair, ball, cnt, sc)['judgments']['4_excess']['ref'], 5)
        cnt.update(truth_players=300)                                                   # 2.7 → 3
        self.assertFalse(Jd.verdict(pair, ball, cnt, sc)['judgments']['4_excess']['ok'])
        v = Jd.verdict(pair, ball, None, None)                                           # 정답이 없으면 정하지 않는다
        self.assertIsNone(v['adopt']); self.assertIsNone(v['judgments']['3_missing']['ok'])
        pair['map']['jump_rate'] = 0.021
        self.assertFalse(Jd.verdict(pair, ball, None, None)['adopt'])                    # 정답 없이도 어긴 판정이 있으면 채택 안 함


if __name__ == '__main__':
    unittest.main()
