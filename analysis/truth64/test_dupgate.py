import unittest, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import dupgate as D

CAM = {'C': [46.0, 32.7, 3.26], 'pan': -1.5708, 'tilt': 0.05, 'roll': 0.0, 'f': 700.0}


class T(unittest.TestCase):
    def test_gate_stops_at_first_bin_without_excess(self):
        obs = [50, 40, 30, 10, 60] + [0] * 5
        null = [5, 10, 15, 9, 1] + [0] * 5
        self.assertEqual(D.gate(obs, null), 0.3)   # 4번째 칸은 10 < 20개, 5번째 칸은 이어지지 않아 안 센다

    def test_gate_zero_and_cap(self):
        self.assertEqual(D.gate([19] + [0] * 9, [0] * 10), 0.0)
        self.assertEqual(D.gate([100] * 30, [1] * 30), 1.0)

    def test_gate_takes_scaled_null(self):
        # 우연 35개를 표본 크기 배율(1000/700)로 맞추면 50개: 관측 80은 2배(100)에 못 미친다
        self.assertEqual(D.gate([80] + [0] * 9, [35] + [0] * 9), 0.1)
        self.assertEqual(D.gate([80] + [0] * 9, [35 * 1000 / 700] + [0] * 9), 0.0)

    def test_ratio_is_depth_tolerant(self):
        # 먼 쪽 선수: 시선 방향으로 5 m 어긋나도 A 영상에서는 키의 절반 안, 옆으로 5 m면 키보다 훨씬 멀다
        q = D.foot(CAM, 46.0, -15.0)
        self.assertLess(D.ratio(CAM, q, [(46.0, -20.0)]), 0.5)
        self.assertGreater(D.ratio(CAM, q, [(51.0, -15.0)]), 1.5)
        self.assertIsNone(D.ratio(CAM, q, []))


if __name__ == '__main__':
    unittest.main()
