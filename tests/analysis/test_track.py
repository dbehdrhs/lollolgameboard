import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import track as T  # noqa: E402


def det(box, score=0.9):
    return {'bbox_px': list(box), 'score': score, 'raw_class': 'person'}


def pan(tx, ty=0.0, scale=1.0, hist=0.0):
    return {'tx_px': tx, 'ty_px': ty, 'scale': scale, 'histL1': hist}


class TrackTests(unittest.TestCase):
    def test_move_point_follows_frame_probe_definition(self):
        self.assertEqual(T.move_point((640, 360), pan(10, -5)), (650, 355))
        self.assertEqual(T.move_point((740, 360), pan(0, 0, 1.1)), (750.0, 360.0))
        self.assertEqual(T.move_point((1, 2), None), (1, 2))

    def test_camera_pan_keeps_identity_when_boxes_shift_with_camera(self):
        tr = T.Tracker('person')
        x = 100.0
        for f in range(10):
            # 사람은 세상에서 정지, 카메라가 프레임당 30px 움직여 화면에서 30px씩 이동(박스 폭 30 → 보정 없이는 IoU 0)
            tr.step(f, [det((x, 100, x + 30, 180))], pan(30) if f else None)
            x += 30
        tracks = tr.close()
        self.assertEqual(len(tracks), 1)
        self.assertEqual(len(tracks[0]['frames']), 10)

    def test_low_score_detection_extends_track_but_does_not_start_one(self):
        tr = T.Tracker('person')
        tr.step(0, [det((0, 0, 30, 80), .9)], None)
        tr.step(1, [det((1, 0, 31, 80), .2)], pan(0))
        tr.step(2, [det((500, 0, 530, 80), .2)], pan(0))
        tracks = tr.close()
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]['frames'], [0, 1])

    def test_cut_resets_all_tracks(self):
        tr = T.Tracker('person')
        tr.step(0, [det((0, 0, 30, 80))], None)
        tr.step(1, [det((0, 0, 30, 80))], pan(0, hist=0.6))
        tracks = tr.close()
        self.assertEqual(tr.resets, [1])
        self.assertEqual([t['end_reason'] for t in tracks], ['reset', 'end_of_clip'])

    def test_lost_track_expires_and_restart_proxy_counts_nearby_new_track(self):
        tr = T.Tracker('person', max_lost=2)
        tr.step(0, [det((0, 0, 30, 80))], None)
        for f in (1, 2, 3):
            tr.step(f, [], pan(0))
        tr.step(4, [det((2, 0, 32, 80))], pan(0))
        tracks = tr.close()
        self.assertEqual(sorted(t['end_reason'] for t in tracks), ['end_of_clip', 'lost'])
        self.assertEqual(T.restart_proxy(tracks, {f: pan(0) for f in range(5)}), 1)

    def test_ball_gate_uses_center_distance(self):
        tr = T.Tracker('ball', high=0.3, new=0.3, gate_px=24)
        b = lambda x: {'bbox_px': [x, 100, x + 6, 106], 'score': .5}
        tr.step(0, [b(100)], None); tr.step(1, [b(115)], pan(0)); tr.step(2, [b(200)], pan(0))
        tracks = tr.close()
        self.assertEqual(sorted(len(t['frames']) for t in tracks), [1, 2])

    def test_screen_static_and_world_static_flags(self):
        motions = {f: pan(5) for f in range(1, 12)}
        tr = T.Tracker('ball', high=0.3, new=0.3, gate_px=24)
        fixed = [{'bbox_px': [600, 100, 606, 106], 'score': .5} for _ in range(10)]     # 화면 고정(워터마크류)
        for f, d in enumerate(fixed):
            tr.step(f, [d], motions.get(f))
        tracks = tr.close()
        self.assertEqual(len(T.screen_static_flags(tracks, motions)), 10)
        tr = T.Tracker('ball', high=0.3, new=0.3, gate_px=24)
        world = [{'bbox_px': [300 + 5 * f, 100, 306 + 5 * f, 106], 'score': .5} for f in range(10)]   # 카메라와 같이 이동(세상 정지)
        for f, d in enumerate(world):
            tr.step(f, [d], motions.get(f))
        tracks = tr.close()
        self.assertEqual(len(T.screen_static_flags(tracks, motions)), 0)
        flagged, detail = T.world_static_flags(tracks, motions)
        self.assertEqual(len(flagged), 10)
        self.assertLessEqual(detail[0]['max_residual_px'], 0.1)


if __name__ == '__main__':
    unittest.main()
