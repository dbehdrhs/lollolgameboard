import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import board_export as BE  # noqa: E402
from analysis.track import move_point  # noqa: E402


class BoardExportTests(unittest.TestCase):
    def test_camera_frame_inverts_accumulated_motion(self):
        cam = BE.CameraFrame()
        p_ref = (300.0, 400.0)
        p = p_ref
        for m in ({'tx_px': 12, 'ty_px': -3, 'scale': 1.02}, {'tx_px': -5, 'ty_px': 4, 'scale': 0.99}, {'tx_px': 30, 'ty_px': 0, 'scale': 1.0}):
            cam.advance(m); p = move_point(p, m)
        back = cam.to_ref(p)
        self.assertAlmostEqual(back[0], p_ref[0], places=6); self.assertAlmostEqual(back[1], p_ref[1], places=6)

    def test_world_static_point_stays_fixed_in_reference_coordinates(self):
        cam = BE.CameraFrame(); p = (500.0, 300.0)
        for _ in range(20):
            m = {'tx_px': 8, 'ty_px': 0, 'scale': 1.0}; cam.advance(m); p = move_point(p, m)
            r = cam.to_ref(p); self.assertAlmostEqual(r[0], 500.0, places=6)

    def test_segments_split_at_cut_missing_motion_and_gap(self):
        frames = [{'index': i} for i in (0, 1, 2, 3, 5, 6)]
        still = {'tx_px': 0, 'ty_px': 0, 'scale': 1, 'histL1': 0}
        motions = {1: still, 2: {**still, 'histL1': .7}, 3: still, 6: still}
        segs = BE.segments(frames, motions)
        self.assertEqual([[f['index'] for f in s] for s, _ in segs], [[0, 1], [2, 3], [5, 6]])
        self.assertEqual([why for _, why in segs], ['reset', 'frame_gap', 'end'])

    def test_fit_keeps_aspect_and_stays_inside_board(self):
        F = BE.fit([(0, 0), (1280, 0), (0, 300), (1280, 300)])
        for p in ((0, 0), (1280, 300), (640, 150)):
            x, y = BE.to_board(p, F)
            self.assertTrue(0 <= x <= 1 and 0 <= y <= 1)
        # 같은 화면 거리 100px이 작전판에서 같은 실제 길이가 되도록(가로 비율 x 판 가로 = 세로 비율 x 판 세로)
        x0, y0 = BE.to_board((100, 100), F); x1, _ = BE.to_board((200, 100), F); _, y1 = BE.to_board((100, 200), F)
        self.assertAlmostEqual((x1 - x0) * BE.BOARD_ASPECT, (y1 - y0), places=3)


class FullExportTests(unittest.TestCase):
    def make_chunk(self, root, start, end, ball=False, motion_gap_at=None):
        import json
        d = Path(root) / f'chunk_{start:06d}_{end:06d}'; d.mkdir(parents=True)
        frames = []
        for i in range(start, end, 5 if ball else 1):
            f = {'index': i, 'ptsTicks': i * 512, 'aligned': True,
                 'modes': {'sq420': {'candidates': [{'raw_class': 'sports_ball', 'score': .6, 'bbox_px': [100, 100, 106, 106]}], 'ball_selected': 0}} if ball else
                 {'full': {'candidates': [{'raw_class': 'person', 'score': .9, 'bbox_px': [100 + i % 7, 100, 120 + i % 7, 160]}]}}}
            if not ball:
                f['motion'] = None if (i == start and motion_gap_at == start) else {'tx_px': 2, 'ty_px': 0, 'scale': 1, 'histL1': 0.7 if i == 40 else 0.01}
            frames.append(f)
        (d / 'detections.json').write_text(json.dumps({'frames': frames}), encoding='utf-8')
        (d / 'DONE').write_text('{}')

    def test_chunks_merge_split_into_files_and_segments(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            self.make_chunk(t + '/p', 0, 30); self.make_chunk(t + '/p', 30, 60); self.make_chunk(t + '/p', 70, 90, motion_gap_at=70)
            self.make_chunk(t + '/b', 0, 30, ball=True)
            files, segs = BE.export_full(1, Path(t) / 'p', Path(t) / 'b', Path(t) / 'out', file_frames=50)
            # 프레임 0의 움직임은 기준 프레임이라 쓰지 않는다. 40에서 컷(histL1 .7), 60→70 프레임 누락
            self.assertEqual([(s['start_frame'], s['end_frame'], s['started_by']) for s in segs], [(0, 39, 'start'), (40, 59, 'reset'), (70, 89, 'frame_gap')])
            self.assertEqual([f['file'] for f in files], ['auto-q1-full-000000.json', 'auto-q1-full-000050.json'])
            doc = json.loads((Path(t) / 'out' / files[0]['file']).read_text(encoding='utf-8'))
            self.assertEqual(doc['ball_step'], 5)
            first = doc['segments'][0]['frames']
            self.assertEqual(sum(1 for fr in first if fr.get('bs')), 6)            # 0,5,...,25에만 공 표본
            # 관측된 공(det)은 표본 프레임에만, 표본 사이(같은 공으로 보이는 짧은 공백)는 보간(interp, 관측 아님)
            self.assertTrue(all(any(o['k'] == 'b' and o['src'] == 'det' for o in fr['o']) == bool(fr.get('bs')) for fr in first))
            self.assertTrue(all(any(o['k'] == 'b' and o['src'] == 'interp' for o in fr['o']) for fr in first if not fr.get('bs') and fr['i'] < 25))
            self.assertTrue(all(len(fr['v']) == 4 for fr in first))
            second = json.loads((Path(t) / 'out' / files[1]['file']).read_text(encoding='utf-8'))
            self.assertEqual([(s['slice_start'], s['slice_end']) for s in second['segments']], [(50, 59), (70, 89)])


def pframe(i, dets, ball=None):
    f = {'index': i, 'ptsTicks': i * 512, 'modes': {'full': {'candidates': [{'raw_class': 'person', 'score': sc, 'bbox_px': list(b)} for b, sc in dets]}}}
    return f


class ViewAndInterpolationTests(unittest.TestCase):
    def test_view_rect_moves_opposite_to_camera_world(self):
        cam = BE.CameraFrame()
        self.assertEqual(BE.view_rect_ref(cam), (0.0, 0.0, 1280.0, 720.0))
        cam.advance({'tx_px': -100, 'ty_px': 0, 'scale': 1.0})      # 화면 내용이 왼쪽으로 100px = 카메라가 오른쪽으로 팬
        x0, y0, x1, y1 = BE.view_rect_ref(cam)
        self.assertEqual((x0, x1), (100.0, 1380.0))
        cam.advance({'tx_px': 0, 'ty_px': 0, 'scale': 2.0})         # 2배 줌 인 → 시야가 절반 크기
        x0, y0, x1, y1 = BE.view_rect_ref(cam)
        self.assertAlmostEqual(x1 - x0, 640.0); self.assertAlmostEqual(y1 - y0, 360.0)

    def still(self, n):
        return {i: {'tx_px': 0, 'ty_px': 0, 'scale': 1, 'histL1': 0} for i in range(1, n)}

    def test_same_track_short_gap_is_interpolated_not_observed(self):
        box = lambda x: ((x, 100, x + 20, 160), .9)
        frames = [pframe(i, [box(100 + 2 * i)] if i not in (3, 4, 5) else []) for i in range(10)]
        self.assertEqual(BE.GAP_MAX, 11)     # 빠진 프레임 ≤10 = 기본 추적기 유지 한도
        rows, pending = BE.build_segment(frames, self.still(10), lambda i: None)
        srcs = {r['f']['index']: [o['src'] for o in r['objs'] if o['k'] == 'p'] for r in rows}
        self.assertEqual(srcs[3], ['interp']); self.assertEqual(srcs[5], ['interp']); self.assertEqual(srcs[6], ['det'])
        mid = next(o for o in rows[4]['objs'] if o['src'] == 'interp')
        self.assertAlmostEqual(mid['ref'][0], 100 + 2 * 4 + 10, places=6)     # 선형 보간된 하단 중앙 x
        self.assertEqual(pending, [])

    def test_track_that_never_returns_keeps_only_prediction(self):
        box = lambda x: ((x, 100, x + 20, 160), .9)
        frames = [pframe(i, [box(100)] if i < 3 else []) for i in range(10)]
        rows, _ = BE.build_segment(frames, self.still(10), lambda i: None)
        self.assertTrue(all(o['src'] == 'est' for r in rows[3:] for o in r['objs']))

    def test_new_id_near_lost_track_is_flagged_pending_not_linked(self):
        # 같은 자리에서 12프레임 사라졌다가(유지 10 초과) 새 ID로 다시 나타남 → 연결 보류
        box = ((100, 100, 120, 160), .9)
        frames = [pframe(i, [box] if (i < 3 or i >= 16) else []) for i in range(25)]
        rows, pending = BE.build_segment(frames, self.still(25), lambda i: None)
        self.assertEqual(len(pending), 1)
        new_id = pending[0]['new_track']
        self.assertTrue(any(o.get('pend') == pending[0]['lost_track'] for o in rows[16]['objs'] if o['id'] == new_id))
        self.assertFalse(any(o['src'] == 'interp' for r in rows for o in r['objs']))

    def test_ball_gap_interpolates_only_between_consistent_anchors(self):
        balls = {0: {'bbox_px': [100, 100, 106, 106]}, 4: {'bbox_px': [120, 100, 126, 106]}, 8: {'bbox_px': [900, 100, 906, 106]},
                 20: {'bbox_px': [910, 100, 916, 106]}}
        for b in balls.values():
            b['score'] = .6
        frames = [pframe(i, []) for i in range(21)]
        rows, _ = BE.build_segment(frames, self.still(21), balls.get)
        kinds = {r['f']['index']: [o['src'] for o in r['objs'] if o['k'] == 'b'] for r in rows}
        self.assertEqual(kinds[2], ['interp'])          # 0→4 일치(20px)
        self.assertEqual(kinds[6], [])                  # 4→8은 780px 점프 → 보간 안 함
        self.assertEqual(kinds[14], [])                 # 8→20은 빠진 프레임 11 > 10 → 보간 안 함

    def test_segments_never_interpolate_across_a_cut(self):
        frames = [pframe(i, [((100, 100, 120, 160), .9)] if i in (0, 4) else []) for i in range(5)]
        motions = self.still(5); motions[2] = {**motions[2], 'histL1': .8}
        segs = BE.segments(frames, motions)
        self.assertEqual(len(segs), 2)
        for seg_frames, _ in segs:
            rows, _ = BE.build_segment(seg_frames, motions, lambda i: None)
            self.assertFalse(any(o['src'] == 'interp' for r in rows for o in r['objs']))


class SmoothingTests(unittest.TestCase):
    def test_median_within_contiguous_run_only(self):
        ys = [0, 10, 0, 10, 0]           # 떨림
        rows = [{'f': {'index': i}, 'objs': [{'k': 'p', 'id': 1, 'src': 'det', 'ref': (100.0 + i, float(ys[i]))}]} for i in range(5)]
        rows.append({'f': {'index': 7}, 'objs': [{'k': 'p', 'id': 1, 'src': 'det', 'ref': (200.0, 0.0)}]})   # 공백 뒤 단독 관측
        BE.smooth_tracks(rows)
        self.assertEqual(rows[2]['objs'][0]['sref'], (102.0, 0.0))
        self.assertEqual(rows[2]['objs'][0]['ref'], (102.0, 0.0))           # 원 관측 보존
        self.assertNotIn('sref', rows[5]['objs'][0])                         # 공백을 넘어 섞지 않음
        self.assertLess(BE.jitter2(rows, 'sref'), BE.jitter2(rows, 'ref'))

    @staticmethod
    def _rows(ys, bhs, sc=1.0):
        return [{'f': {'index': i}, 'objs': [{'k': 'p', 'id': 1, 'src': 'det', 'ref': (100.0, float(y)), 'bh': float(h), 'sc': sc}]}
                for i, (y, h) in enumerate(zip(ys, bhs))]

    def test_height_jump_breaks_smoothing(self):
        # 3번 프레임에서 가림으로 박스 높이 100→60(하단 중앙이 30px 위로): 그 프레임을 섞는 창은 쓰지 않는다
        rows = self._rows([0, 1, 0, -30, 0, 1, 0], [100, 100, 100, 60, 100, 100, 100])
        BE.smooth_tracks(rows)
        o = [r['objs'][0] for r in rows]
        self.assertNotIn('sref', o[3])                    # 급변 프레임은 원 값
        self.assertNotIn('sref', o[2]); self.assertNotIn('sref', o[4])   # 이웃도 그 프레임을 섞지 않음(3프레임 창도 걸림)
        self.assertEqual(o[3]['ref'], (100.0, -30.0))     # 원 관측 보존

    def test_deviation_cap_falls_back_to_raw(self):
        # 높이는 일정하지만 한 프레임이 50px 튐: 5·3프레임 중앙값 모두 원 값과 50px 차이 > 상한(12px) → 원 값
        rows = self._rows([0, 0, 50, 0, 0], [100] * 5)
        BE.smooth_tracks(rows)
        self.assertNotIn('sref', rows[2]['objs'][0])
        self.assertEqual(rows[1]['objs'][0].get('sref'), (100.0, 0.0))   # 작은 편차의 보통 평활은 그대로

    def test_deviation_cap_uses_screen_px(self):
        # 기준 좌표 8px 편차라도 배율 2(화면 16px)면 화면 12px 상한에 걸린다. 높이 비율 상한(0.15×200=30)은 넘지 않음
        rows = self._rows([0, 0, 8, 0, 0], [200] * 5, sc=2.0)
        BE.smooth_tracks(rows)
        self.assertNotIn('sref', rows[2]['objs'][0])
        rows = self._rows([0, 0, 8, 0, 0], [200] * 5, sc=1.0)
        BE.smooth_tracks(rows)
        self.assertEqual(rows[2]['objs'][0]['sref'], (100.0, 0.0))

    def test_internal_fields_not_exported(self):
        rows = self._rows([0, 1, 0, 1, 0], [100] * 5)
        for r in rows:
            r['view'] = None; r['f']['ptsTicks'] = r['f']['index'] * 512
        BE.smooth_tracks(rows)
        _, frames = BE.finish_segment(rows)
        o = frames[2]['o'][0]
        self.assertNotIn('bh', o); self.assertNotIn('sc', o); self.assertIn('sx', o)


class ViewPolygonTests(unittest.TestCase):
    def test_polygon_null_and_in_out_classification(self):
        rows = [{'f': {'index': 0, 'ptsTicks': 0}, 'view': (0, 0, 1280, 720), 'objs': [
                    {'k': 'p', 'id': 1, 'src': 'det', 'ref': (100, 600)}, {'k': 'p', 'id': 2, 'src': 'est', 'ref': (640, 400)},
                    {'k': 'p', 'id': 3, 'src': 'interp', 'ref': (1500, 400), 'gap': 3}]},
                {'f': {'index': 1, 'ptsTicks': 512}, 'view': None, 'objs': []}]
        F, frames = BE.finish_segment(rows)
        self.assertEqual(len(frames[0]['vp']), 4)
        self.assertIsNone(frames[1]['v']); self.assertIsNone(frames[1]['vp'])
        vis = {o['id']: o.get('vis') for o in frames[0]['o']}
        self.assertEqual(vis, {1: None, 2: 'in', 3: 'out'})


if __name__ == '__main__':
    unittest.main()
