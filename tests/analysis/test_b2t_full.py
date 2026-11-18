"""5fps 공 표본에 B2t 적용(board_export.b2t_full): 낮은 점수 후보는 앞뒤 관측과 이어질 때만, 표본 프레임에서만 쓴다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import board_export as BE  # noqa: E402

M0 = {'tx_px': 0, 'ty_px': 0, 'scale': 1, 'residual': 0, 'noMotionResidual': 0, 'histL1': 0}


def ball(x, score):
    return {'raw_class': 'sports_ball', 'score': score, 'bbox_px': [x - 4, 300, x + 4, 308]}


class B2tFullTests(unittest.TestCase):
    def setUp(self):
        self.persons = [{'index': i} for i in range(0, 31)]
        self.motions = {i: dict(M0) for i in range(1, 31)}

    def sample(self, i, cands, sel):
        return {'index': i, 'modes': {'sq420': {'candidates': cands, 'ball_selected': sel}}}

    def test_lowscore_between_anchors_and_only_on_samples(self):
        bf = [self.sample(0, [ball(500, .6)], 0), self.sample(5, [ball(510, .18), ball(900, .2)], None), self.sample(10, [ball(520, .7)], 0),
              self.sample(15, [ball(1100, .1)], None)]
        sel, cands = BE.b2t_full(self.persons, bf, self.motions)
        self.assertEqual(set(sel), {0, 5, 10, 15})                       # 표본 프레임에서만
        self.assertEqual(sel[5]['source'], 'track_lowscore_candidate')
        self.assertEqual(sel[5]['candidate_index'], 0)                   # 예측 위치 근처(510), 멀리 있는 0.2 후보(900)는 아님
        self.assertNotEqual(sel[15]['source'], 'track_lowscore_candidate')   # 게이트 밖 후보는 버림
        look = BE.b2t_lookup_for(sel, cands)
        self.assertEqual(look(5)['src'], 'track_lowscore_candidate'); self.assertAlmostEqual(look(5)['pt'][0], 510)

    def test_reset_blocks_search(self):
        self.motions[3] = {**M0, 'residual': 999, 'noMotionResidual': 999, 'histL1': 9}   # 컷
        bf = [self.sample(0, [ball(500, .6)], 0), self.sample(5, [ball(505, .18)], None)]
        sel, _ = BE.b2t_full(self.persons, bf, self.motions)
        self.assertNotEqual(sel[5]['source'], 'track_lowscore_candidate')

    def test_struct_rules(self):
        S = BE.struct_reason
        c = lambda b, s=0.2: {'bbox_px': b, 'score': s}
        self.assertEqual(S(c([600, 300, 608, 308], 0.12), []), 'below_floor')                    # 하한 0.15
        self.assertEqual(S(c([100, 300, 101.5, 308]), []), 'edge_or_thin')                       # 폭 1.5px
        self.assertEqual(S(c([0.5, 300, 8, 308]), []), 'edge_or_thin')                           # 화면 끝
        person = [[400, 200, 440, 300]]
        self.assertEqual(S(c([416, 226, 424, 234]), person), 'inside_person')                    # 몸통 중심부
        self.assertIsNone(S(c([416, 201, 424, 209]), person))                                    # 머리 위쪽(헤딩)은 허용
        self.assertIsNone(S(c([400, 226, 406, 232]), person))                                    # 몸 옆 가장자리 허용
        self.assertIsNone(S(c([416, 285, 424, 293]), person))                                    # 발 쪽 허용
        self.assertEqual(S(c([600, 300, 608, 308]), [], None, 6.0), 'goal_frame')
        self.assertEqual(S(c([600, 300, 608, 308]), [], [0.9, 10.0, 0.8, 0.1, 5.0, 150.0]), 'on_white_line')
        self.assertEqual(S(c([600, 300, 608, 308]), [], [0.4, 30.0, 0.0, 0.0, 5.0, 90.0]), 'background')    # 어두운 비잔디(나무 그늘)
        self.assertEqual(S(c([600, 300, 608, 308]), [], [0.3, 30.0, 0.0, 0.0, 25.0, 150.0]), 'background')   # 질감 큰 비잔디(나뭇잎)
        self.assertIsNone(S(c([600, 300, 608, 308]), [], [0.9, 10.0, 0.1, 0.0, 25.0, 150.0]))              # 잔디 위는 질감이 커도 허용

    def test_struct_reject_blocks_lowscore_pick(self):
        bf = [self.sample(0, [ball(500, .6)], 0), self.sample(5, [ball(510, .2)], None), self.sample(10, [ball(520, .7)], 0)]
        persons = [{'index': i, 'modes': {'full': {'candidates': [{'raw_class': 'person', 'score': .9, 'bbox_px': [490, 280, 530, 380]}] if i == 5 else []}}} for i in range(31)]
        st = {}
        sel, _ = BE.b2t_full(persons, bf, self.motions, None, None, st)
        self.assertNotEqual(sel[5]['source'], 'track_lowscore_candidate')   # 사람 몸통 중심부 후보는 고르지 않음
        self.assertEqual(st['low_candidates'].get('inside_person'), 1)

if __name__ == '__main__':
    unittest.main()
