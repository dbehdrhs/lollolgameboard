import unittest

from analysis import field_recalib as R

DIMS = {'length': 83.4, 'width': 44.6, 'box_depth': 16.56, 'box_width': 39.49, 'goal_area_depth': 5.52, 'goal_area_width': 17.94, 'spot': 11.04, 'circle_r': 9.58, 'goal_width': 7.32}


class RecalibTest(unittest.TestCase):
    def test_landmarks_mirror_and_names_match_app(self):
        lm = R.landmarks(DIMS)
        self.assertEqual(len(lm), 23)
        self.assertAlmostEqual(lm['오른쪽 골 페널티 스폿'][0] + lm['왼쪽 골 페널티 스폿'][0], DIMS['length'], places=6)
        self.assertEqual(lm['센터마크'], (41.7, 0.0))

    def test_dlt_recovers_homography_and_needs_four_points(self):
        Ht = [[0.05, 0.01, -20], [-0.004, 0.09, -30], [0.00002, 0.0009, 1]]
        img = [(100, 400), (900, 380), (1200, 600), (300, 700), (640, 500)]
        H = R.homography(img, [R.apply(Ht, p) for p in img])
        for p in img:
            a, b = R.apply(H, p), R.apply(Ht, p)
            self.assertAlmostEqual(a[0], b[0], places=5); self.assertAlmostEqual(a[1], b[1], places=5)
        self.assertIsNone(R.homography(img[:3], [R.apply(Ht, p) for p in img[:3]]))

    def test_recalib_overrides_same_anchor_frames_within_radius(self):
        I = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        mp = {'anchors': {'0': {'cam': {}}, '1': {'cam': {}}}, 'frames': {str(i): {'a': 0 if i < 120 else 1, 'T': I} for i in range(0, 200)}}
        lm = R.landmarks(DIMS); names = ['오른쪽 골 골포스트 밑동(먼 쪽)', '오른쪽 골 박스 앞 모서리(카메라 쪽)', '오른쪽 골 박스 앞 모서리(먼 쪽)', '오른쪽 골 페널티 스폿']
        pts = [{'name': n, 'x': 100 + 50 * k + lm[n][0], 'y': 300 + 40 * k * k + lm[n][1]} for k, n in enumerate(names)]
        project = {'quarters': {'1': {'fieldCalib': [{'time': 4.0, 'points': pts}]}}}
        out, rep = R.recalib(project, 1, mp, DIMS, radius=2)
        self.assertTrue(rep[0]['used'])
        self.assertEqual(out['frames']['100']['a'], 2000)        # 같은 기준 화면·2초 안
        self.assertEqual(out['frames']['130']['a'], 1)           # 다른 기준 화면은 그대로
        self.assertEqual(out['frames']['10']['a'], 0)            # 범위 밖은 그대로
        self.assertIn('Hg', out['anchors']['2000'])


if __name__ == '__main__':
    unittest.main()
