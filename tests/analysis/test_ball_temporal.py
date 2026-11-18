import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import ball_temporal as BT  # noqa: E402
from analysis.track import move_point  # noqa: E402


def ball(x, y, s, size=6, ign=None):
    return {'raw_class': 'sports_ball', 'score': s, 'bbox_px': [x - size / 2, y - size / 2, x + size / 2, y + size / 2], 'in_ignore_region': ign}


def still(n):
    """정지 카메라: 1..n 프레임의 움직임 0을 명시한다(값 없음은 전파 중단으로 처리되므로)."""
    return {i: {'tx_px': 0, 'ty_px': 0, 'scale': 1, 'histL1': 0} for i in range(1, n + 1)}


def fr(i, cands, sel=None):
    return {'index': i, 'candidates': cands, 'ball_selected': sel}


class BallTemporalTests(unittest.TestCase):
    def test_unmove_inverts_move(self):
        m = {'tx_px': 7, 'ty_px': -3, 'scale': 1.04}
        p = (321.5, 222.0)
        q = BT.unmove_point(move_point(p, m), m)
        self.assertAlmostEqual(q[0], p[0]); self.assertAlmostEqual(q[1], p[1])

    def test_low_score_candidate_near_track_is_accepted_as_observed(self):
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, [ball(104, 100, .12), ball(400, 100, .25)]), fr(2, [ball(108, 100, .7)], 0)]
        out = BT.select(frames, still(2))
        self.assertEqual(out[1]['source'], 'track_lowscore_candidate')
        self.assertEqual(out[1]['candidate_index'], 0)        # 0.25 후보는 게이트 밖
        self.assertEqual(out[0]['source'], 'B2_score')

    def test_camera_motion_is_compensated(self):
        # 세상 정지 공, 카메라가 프레임당 20px 이동 → 화면에서 20px씩 이동
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, [ball(120, 100, .1)]), fr(2, [ball(140, 100, .6)], 0)]
        m = {1: {'tx_px': 20, 'ty_px': 0, 'scale': 1, 'histL1': 0}, 2: {'tx_px': 20, 'ty_px': 0, 'scale': 1, 'histL1': 0}}
        out = BT.select(frames, m)
        self.assertEqual(out[1]['pred'], [120.0, 100.0])
        self.assertEqual(out[1]['source'], 'track_lowscore_candidate')

    def test_interpolation_only_with_anchors_on_both_sides_and_no_candidate(self):
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, []), fr(2, [ball(110, 100, .6)], 0), fr(3, [])]
        out = BT.select(frames, still(3))
        self.assertEqual(out[1]['source'], 'track_interpolated')
        self.assertEqual(out[1]['estimate_center_px'], [105.0, 100.0])
        self.assertEqual(out[3]['source'], 'unobserved')     # 한쪽 기준점만 있음

    def test_no_anchor_no_fill_and_ignore_region_excluded(self):
        self.assertEqual(BT.select([fr(0, [ball(100, 100, .2)])], {})[0]['source'], 'unobserved')
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, [ball(101, 100, .2, ign='watermark')])]
        self.assertEqual(BT.select(frames, still(1))[1]['source'], 'unobserved')

    def test_anchor_far_beyond_gap_is_not_used(self):
        frames = [fr(0, [ball(100, 100, .6)], 0)] + [fr(i, []) for i in range(1, 14)] + [fr(14, [ball(100, 100, .1)])]
        self.assertEqual(BT.select(frames, still(14))[14]['source'], 'unobserved')
        self.assertEqual(BT.select(frames, still(14))[14]['search_stop_before'], 'k_gap')


if __name__ == '__main__':
    unittest.main()


class BoundaryTests(unittest.TestCase):
    def test_anchor_before_a_cut_is_not_linked_across_it(self):
        # 0: anchor, 1: cut(histL1 .6) 직후 빈 프레임 근처 후보 → 연결 금지
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, [ball(101, 100, .2)]), fr(2, [ball(102, 100, .2)])]
        m = {1: {'tx_px': 0, 'ty_px': 0, 'scale': 1, 'histL1': .6}, 2: {'tx_px': 0, 'ty_px': 0, 'scale': 1, 'histL1': 0}}
        out = BT.select(frames, m)
        self.assertEqual(out[1]['source'], 'unobserved')
        self.assertEqual(out[1]['search_stop_before'], 'reset')
        self.assertEqual(out[2]['source'], 'unobserved')

    def test_anchor_after_a_cut_is_not_used_backwards(self):
        frames = [fr(0, [ball(100, 100, .2)]), fr(1, [ball(100, 100, .6)], 0)]
        out = BT.select(frames, {1: {'tx_px': 150, 'ty_px': 0, 'scale': 1}})   # 큰 팬 = reset
        self.assertEqual(out[0]['source'], 'unobserved')
        self.assertEqual(out[0]['search_stop_after'], 'reset')

    def test_missing_motion_stops_propagation(self):
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, []), fr(2, [ball(101, 100, .2)])]
        m = {2: {'tx_px': 0, 'ty_px': 0, 'scale': 1}}          # 1번 프레임 움직임 값 없음
        out = BT.select(frames, m)
        self.assertEqual(out[2]['source'], 'unobserved')
        self.assertEqual(out[2]['search_stop_before'], 'motion_missing')
        self.assertEqual(out[1]['search_stop_before'], 'motion_missing')

    def test_frame_gap_and_clip_boundary_reasons(self):
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(5, [ball(100, 100, .2)])]   # 1–4 프레임 없음
        out = BT.select(frames, {5: {'tx_px': 0, 'ty_px': 0, 'scale': 1}})
        self.assertEqual(out[5]['source'], 'unobserved')
        self.assertIn(out[5]['search_stop_before'], ('frame_missing', 'clip_boundary'))
        self.assertEqual(out[5]['search_stop_after'], 'clip_boundary')

    def test_rule_text_says_offline(self):
        self.assertIn('offline', BT.RULE)
        self.assertIn('not real-time', BT.RULE)


class SelectionTraceTests(unittest.TestCase):
    def test_trace_keeps_source_observed_score_and_stop_reasons(self):
        from analysis import exp4_export as E
        cands0, cands1 = [ball(100, 100, .6)], [ball(102, 100, .12)]
        frames = [{'index': 0, 'ptsTicks': 0, 'modes': {'sq420': {'candidates': cands0, 'ball_selected': 0}}},
                  {'index': 1, 'ptsTicks': 512, 'modes': {'sq420': {'candidates': cands1, 'ball_selected': None}}}]
        sels = BT.select([{'index': f['index'], 'candidates': f['modes']['sq420']['candidates'], 'ball_selected': f['modes']['sq420']['ball_selected']} for f in frames], still(1))
        rows = E.selection_trace(frames, sels)
        self.assertEqual([r['source'] for r in rows], ['B2_score', 'track_lowscore_candidate'])
        self.assertEqual(rows[1]['original_score'], .12)
        self.assertTrue(rows[1]['observed'])
        self.assertEqual(rows[1]['search_stop_after'], 'clip_boundary')
        self.assertEqual(rows[1]['pts_ticks'], 512)


class AnchorConflictTests(unittest.TestCase):
    def test_inconsistent_anchors_are_not_interpolated(self):
        # 앞 기준점(공 100,100)과 뒤 기준점(신발 오선택 400,100)이 2프레임 차이로 300px 떨어짐 → 보간 금지
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, []), fr(2, [ball(400, 100, .6)], 0)]
        out = BT.select(frames, still(2))
        self.assertTrue(out[1]['anchor_conflict'])
        self.assertNotEqual(out[1]['source'], 'track_interpolated')

    def test_consistent_anchors_still_interpolate(self):
        frames = [fr(0, [ball(100, 100, .6)], 0), fr(1, []), fr(2, [ball(110, 100, .6)], 0)]
        out = BT.select(frames, still(2))
        self.assertFalse(out[1]['anchor_conflict'])
        self.assertEqual(out[1]['source'], 'track_interpolated')
