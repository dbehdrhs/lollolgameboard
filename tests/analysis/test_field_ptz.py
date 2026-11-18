import math
import unittest

from analysis import field_ptz as F

CAM = {'C': [40.5, 26.3, 3.0], 'pan': -2.13, 'tilt': .08, 'roll': -.05, 'f': 1008.0}


class FieldPtzTest(unittest.TestCase):
    def test_project_backproject_round_trip(self):
        for P in [(0, 0), (16.5, 20.16), (11, -5), (30, 10)]:
            p = F.project(CAM, (*P, 0))
            g = F.backproject(CAM, p)
            self.assertAlmostEqual(g[0], P[0], places=6); self.assertAlmostEqual(g[1], P[1], places=6)

    def test_round_trip_with_distortion(self):
        cam = {**CAM, 'k1': -.1}
        p = F.project(cam, (5, 3, 0)); g = F.backproject(cam, p)
        self.assertAlmostEqual(g[0], 5, places=4); self.assertAlmostEqual(g[1], 3, places=4)

    def test_points_behind_or_above_horizon(self):
        self.assertIsNone(F.project(CAM, (100, 80, 0)))            # 카메라 뒤
        self.assertIsNone(F.backproject(CAM, (640, 0)))             # 지평선 위

    def test_step_then_inverse_returns_same_camera(self):
        m = {'tx_px': 12.0, 'ty_px': -3.0, 'scale': 1.02}
        back = F.step(F.step(CAM, m), F.inverse_motion(m))
        for k in ('pan', 'tilt', 'f'):
            self.assertAlmostEqual(back[k], CAM[k], places=3)

    def test_step_moves_image_like_measured_motion(self):
        m = {'tx_px': 20.0, 'ty_px': 0.0, 'scale': 1.0}
        P = (11, 0, 0)
        a, b = F.project(CAM, P), F.project(F.step(CAM, m), P)
        self.assertAlmostEqual(b[0] - a[0], 20.0, delta=3.0)        # 측정 이동만큼 움직인다(가운데에서 떨어진 점은 원근으로 조금 더)

    def test_chain_both_directions(self):
        mot = {i: {'tx_px': 1.0, 'ty_px': 0.0, 'scale': 1.0} for i in range(1, 11)}
        cams = F.chain(CAM, 5, mot, 0, 10)
        self.assertEqual(sorted(cams), list(range(0, 11)))
        self.assertGreater(cams[10]['pan'], cams[5]['pan'] - 1) ; self.assertNotEqual(cams[0]['pan'], cams[10]['pan'])

    def test_view_polygon_is_on_ground_and_bounded(self):
        poly = F.view_polygon(CAM, max_dist=150)
        self.assertGreater(len(poly), 20)
        self.assertTrue(all(math.hypot(x - CAM['C'][0], y - CAM['C'][1]) <= 150.01 for x, y in poly))

    def test_template_penalty_arc_meets_box_front(self):
        t = F.template(40.8, 26.4)
        arc = t['penalty_arc']
        self.assertAlmostEqual(arc[0][0], 16.5, places=6); self.assertAlmostEqual(arc[-1][0], 16.5, places=6)


if __name__ == '__main__':
    unittest.main()
