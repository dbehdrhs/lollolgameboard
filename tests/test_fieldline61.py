import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import fieldline61 as L  # noqa: E402


class FieldLineTests(unittest.TestCase):
    def test_segments_cover_realign_points(self):
        from realign import field_points
        fp = field_points(L.FIT)
        self.assertTrue(all(np.min(np.abs(L.P - p).sum(1)) < 1e-6 for p in fp))

    def test_ridge_dt_centers_on_line(self):
        prob = np.zeros((180, 320), np.uint8)
        prob[:, 99:101] = 200                                 # 두 칸 띠(칸 99·100) → 중심 1280 px ≈ 400
        prob[:, 100] = 255                                    # 칸 100이 더 큼 → 중심선은 칸 100(1280 px (100·2 + 0.5)·2 = 401)
        dt = L.dt_of(prob)
        self.assertLess(float(L.sample(dt, np.array([[401.0, 300.0]]))[0]), 2.1)
        self.assertAlmostEqual(float(L.sample(dt, np.array([[401.0 + 12, 300.0]]))[0]), 12.0, delta=2.5)
        self.assertIsNone(L.dt_of(np.zeros((180, 320), np.uint8)))

if __name__ == '__main__':
    unittest.main()
