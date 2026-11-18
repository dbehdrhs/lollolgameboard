import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import track as T  # noqa: E402
from analysis import ball_flags as BF  # noqa: E402


def det(box, score=0.9):
    return {'bbox_px': list(box), 'score': score, 'raw_class': 'person'}


STILL = {'tx_px': 0, 'ty_px': 0, 'scale': 1, 'histL1': 0}


class DistanceAssociationTests(unittest.TestCase):
    def small_runner(self, assoc, max_lost):
        # 폭 14px 선수가 프레임당 8px 이동, 2프레임 검출 누락 → IoU만으로는 재연결 실패
        tr = T.Tracker('person', assoc=assoc, max_lost=max_lost)
        x = 100.0
        for f in range(8):
            dets = [] if f in (3, 4) else [det((x, 100, x + 14, 132))]
            tr.step(f, dets, STILL if f else None)
            x += 8
        return tr.close(), tr

    def test_iou_only_fragments_small_moving_box(self):
        tracks, _ = self.small_runner('iou', 10)
        self.assertGreater(len(tracks), 1)

    def test_distance_gate_reconnects_and_logs_reassociation(self):
        tracks, tr = self.small_runner('iou+dist', 25)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(len(tr.reassoc), 1)
        self.assertEqual(tr.reassoc[0]['lost_frames'], 2)

    def test_size_mismatch_blocks_distance_association(self):
        tr = T.Tracker('person', assoc='iou+dist', max_lost=25)
        tr.step(0, [det((100, 100, 114, 132))], None)
        tr.step(1, [], STILL)
        tr.step(2, [det((120, 80, 150, 150))], STILL)   # 키 70 vs 32 → 크기 비 2.2
        self.assertEqual(len(tr.close()), 2)

    def test_allowed_distance_grows_with_lost_time_and_is_capped(self):
        tr = T.Tracker('person', assoc='iou+dist')
        t = {'pred': [0, 0, 10, 40], 'lost': 0}
        self.assertAlmostEqual(tr.dist_gate(t, det((0, 0, 10, 40)))[1], 0.5)
        t['lost'] = 4
        self.assertAlmostEqual(tr.dist_gate(t, det((0, 0, 10, 40)))[1], 1.1)
        t['lost'] = 30
        self.assertAlmostEqual(tr.dist_gate(t, det((0, 0, 10, 40)))[1], 2.0)

    def test_default_tracker_is_unchanged(self):
        self.assertEqual(T.Tracker('person').assoc, 'iou')
        self.assertEqual(T.Tracker('person').max_lost, 10)


class BallFlagTests(unittest.TestCase):
    def test_near_person_feet(self):
        p = [{'bbox_px': [100, 100, 120, 160]}]
        self.assertTrue(BF.near_feet([108, 150, 114, 156], p))     # 발 영역
        self.assertFalse(BF.near_feet([108, 110, 114, 116], p))    # 몸통
        self.assertFalse(BF.near_feet([200, 150, 206, 156], p))

    def test_world_static_path_consistency_with_camera_motion(self):
        pan = {'tx_px': 3, 'ty_px': 0, 'scale': 1, 'histL1': 0}
        frames = range(0, 25)
        motions = {f: pan for f in frames if f}
        # 세상 정지 물체: 화면에서 프레임당 +3px
        centers = {f: [(100 + 3 * f, 200)] for f in frames}
        ok, checked, hit = BF.world_static(12, (136, 200), centers, motions)
        self.assertTrue(ok); self.assertEqual((checked, hit), (24, 24))
        # 화면 고정(카메라와 무관) 물체는 세상 기준으로 움직이므로 표시되지 않는다
        fixed = {f: [(100, 200)] for f in frames}
        self.assertFalse(BF.world_static(12, (100, 200), fixed, motions)[0])

    def test_world_static_stops_at_cut(self):
        motions = {f: dict(STILL) for f in range(1, 25)}
        motions[13] = {**STILL, 'histL1': 0.7}
        centers = {f: [(100, 200)] for f in range(25)}
        ok, checked, _ = BF.world_static(12, (100, 200), centers, motions)
        self.assertLess(checked, 20)
        self.assertFalse(ok)


if __name__ == '__main__':
    unittest.main()
