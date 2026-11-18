"""평가 구간 보호 고정: --allow-validation은 1Q–4Q detect의 [300,310)만 열고, holdout [600,610)은 어떤 경우에도 막는다."""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('analysis_probe', Path(__file__).resolve().parents[2] / 'scripts/analysis_probe.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ProbeGuardTests(unittest.TestCase):
    def tearDown(self):
        probe.ALLOWED.clear()

    def test_default_blocks_both(self):
        self.assertEqual(probe.validation_allowance(0, 2, 'detect'), set())
        for t0, t1 in ((299, 301), (305, 306), (609, 612)):
            with self.subTest(t0=t0), self.assertRaises(SystemExit):
                probe.check_interval(t0, t1)

    def test_validation_opens_only_300_310_for_each_quarter(self):
        for q in (1, 2, 3, 4):
            probe.ALLOWED.clear()
            probe.ALLOWED.update(probe.validation_allowance(1, q, 'detect'))
            probe.check_interval(300.0, 310.0)
            for t0, t1 in ((600.0, 610.0), (595.0, 601.0), (300.0, 605.0)):
                with self.subTest(q=q, t0=t0), self.assertRaises(SystemExit):
                    probe.check_interval(t0, t1)

    def test_rejects_other_modes_quarters_values(self):
        for args in ((1, 5, 'detect'), (1, 2, 'feats'), (2, 2, 'detect'), (1, 0, 'detect')):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                probe.validation_allowance(*args)

    def test_holdout_never_in_allowance(self):
        for q in (1, 2, 3, 4):
            self.assertNotIn((600.0, 610.0), probe.validation_allowance(1, q, 'detect'))


if __name__ == '__main__':
    unittest.main()
