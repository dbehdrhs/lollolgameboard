import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import eval_export as E  # noqa: E402
from analysis import board_export as BE  # noqa: E402


class EvalExportTests(unittest.TestCase):
    def test_to_px_inverts_camera_reference(self):
        cam = BE.CameraFrame()
        cam.advance({'scale': 1.1, 'tx_px': 12.0, 'ty_px': -5.0}); cam.advance({'scale': 0.95, 'tx_px': -3.0, 'ty_px': 2.0})
        p = (400.0, 500.0)
        back = E.to_px((cam.S, cam.T), cam.to_ref(p))
        self.assertAlmostEqual(back[0], p[0], places=6); self.assertAlmostEqual(back[1], p[1], places=6)

    def test_default_tracker_matches_board_baseline(self):
        self.assertEqual(E.BASE_TRACKER['max_lost'], 10); self.assertEqual(E.BASE_TRACKER['assoc'], 'iou')
        self.assertEqual(BE.EXT_TRACKER['assoc'], 'iou+dist')


if __name__ == '__main__':
    unittest.main()
