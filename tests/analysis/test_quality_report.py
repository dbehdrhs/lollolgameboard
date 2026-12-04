import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analysis import quality_report as Q  # noqa: E402

YM = {'box_half': 20.16, 'touch_obs': 25.2, 'touch_board': 28.0}


class QualityReportTest(unittest.TestCase):
    def test_ground_y_matches_y_map(self):
        self.assertEqual(Q.ground_y(10, YM), 10)
        self.assertAlmostEqual(Q.ground_y(28, YM), 25.2)
        self.assertAlmostEqual(Q.ground_y(-30, YM), -27.2)
        self.assertEqual(Q.ground_y(5, None), 5)

    def test_longest_run(self):
        self.assertEqual(Q.longest_run([0, 1, 1, 0, 1, 1, 1]), 3)
        self.assertEqual(Q.longest_run([]), 0)

    @unittest.skipUnless((Q.AUTO / 'index.json').exists(), 'app/auto-v5 자료가 없는 체크아웃(git 밖 자료)')
    def test_same_input_same_bytes(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            with contextlib.redirect_stdout(io.StringIO()):
                Q.main(['--out', a])
                Q.main(['--out', b])
            for name in ('quality.json', 'quality.md'):
                self.assertEqual((Path(a) / name).read_bytes(), (Path(b) / name).read_bytes())


if __name__ == '__main__':
    unittest.main()
