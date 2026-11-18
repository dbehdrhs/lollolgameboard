import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import calibration as c  # noqa: E402

# 합성 카메라: 경기장(u,v) → 영상 px 의 알려진 원근 변환. 실제 영상 값이 아니다(수식 검증용).
TRUE_F2I = [[900.0, -350.0, 180.0], [40.0, 260.0, 300.0], [0.05, -0.55, 1.0]]


def f2i(uv):
    return c.apply(TRUE_F2I, uv)


GRID = [(u, v) for u in (0.1, 0.3, 0.5, 0.7, 0.9) for v in (0.1, 0.4, 0.7, 0.95)]


def corrs(points, role='fit', noise=0.0, rnd=None):
    out = []
    for uv in points:
        x, y = f2i(uv)
        if noise:
            x += rnd.gauss(0, noise); y += rnd.gauss(0, noise)
        out.append(c.Correspondence((x, y), uv, role=role))
    return out


class CalibrationTests(unittest.TestCase):
    def test_recovers_exact_homography(self):
        fit = corrs([(0.1, 0.1), (0.9, 0.1), (0.9, 0.95), (0.1, 0.95), (0.5, 0.5)])
        h = c.fit_homography(fit)
        for uv in [(0.3, 0.4), (0.7, 0.7), (0.5, 0.1)]:
            got = c.apply(h, f2i(uv))
            self.assertAlmostEqual(got[0], uv[0], places=7)
            self.assertAlmostEqual(got[1], uv[1], places=7)
        self.assertLess(max(c.reprojection_errors_px(h, fit)), 1e-6)

    def test_noisy_points_check_error_reported_on_held_out_points(self):
        rnd = random.Random(7)
        fit = corrs(GRID[::2], noise=1.0, rnd=rnd)
        chk = corrs(GRID[1::2], role='check', noise=1.0, rnd=rnd)
        res = c.calibrate('synthetic', fit + chk, 0, 512 * 100)
        self.assertTrue(res.valid, res.reasons)
        self.assertEqual(res.check_count, len(chk))
        self.assertLess(res.check_median_px, 3.0)
        self.assertGreater(res.check_median_px, 0.1)

    def test_without_held_out_points_calibration_is_not_valid(self):
        res = c.calibrate('nocheck', corrs(GRID[:6]), 0, 100)
        self.assertFalse(res.valid)
        self.assertTrue(any('평가용' in r for r in res.reasons))

    def test_orange_line_points_are_rejected(self):
        pts = corrs(GRID[:6]) + corrs(GRID[6:9], role='check')
        pts[0].line_color = 'orange'
        res = c.calibrate('orange', pts, 0, 100)
        self.assertFalse(res.valid)
        self.assertTrue(any('orange' in r for r in res.reasons))

    def test_degenerate_layouts_rejected(self):
        line = corrs([(0.1, 0.5), (0.3, 0.5), (0.6, 0.5), (0.9, 0.5)])
        self.assertTrue(c.check_inputs(line))
        tiny = corrs([(0.50, 0.50), (0.51, 0.50), (0.51, 0.51), (0.50, 0.515)])
        self.assertTrue(any('덮는다' in r for r in c.check_inputs(tiny)))
        self.assertTrue(c.check_inputs(corrs(GRID[:3])))

    def test_threshold_is_optional_and_applied_when_given(self):
        rnd = random.Random(1)
        pts = corrs(GRID[::2], noise=3.0, rnd=rnd) + corrs(GRID[1::2], role='check', noise=3.0, rnd=rnd)
        self.assertTrue(c.calibrate('a', pts, 0, 100).valid)
        strict = c.calibrate('b', pts, 0, 100, max_check_p95_px=0.5)
        self.assertFalse(strict.valid)

    def test_field_mapping_only_inside_validity_window(self):
        pts = corrs(GRID[::2]) + corrs(GRID[1::2], role='check')
        res = c.calibrate('w', pts, 512 * 10, 512 * 20)
        px = f2i((0.4, 0.6))
        self.assertIsNotNone(c.to_field(res, px, 512 * 15))
        self.assertIsNone(c.to_field(res, px, 512 * 21))
        self.assertIsNone(c.to_field(c.CalibrationResult('x', False), px, 0))

    def test_percentile_matches_contract_definition(self):
        self.assertEqual(c.percentile(list(range(1, 21)), .95), 19)
        self.assertEqual(c.percentile([5.0], .95), 5.0)
        self.assertIsNone(c.percentile([], .5))

    def test_unit_is_not_meters(self):
        self.assertEqual(c.FIELD_UNIT, 'pitch-normalized')
        self.assertTrue(all(0 <= u <= 1 and 0 <= v <= 1 for u, v in c.DIMENSION_FREE_LANDMARKS.values()))


if __name__ == '__main__':
    unittest.main()
