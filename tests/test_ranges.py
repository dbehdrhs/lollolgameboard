import importlib.util
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location('serve_local',Path(__file__).resolve().parents[1]/'scripts/serve_local.py')
server=importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class RangeTests(unittest.TestCase):
    def test_full_and_open_ended(self):
        self.assertEqual(server.select_range(None,100),(0,99,False))
        self.assertEqual(server.select_range('bytes=30-',100),(30,99,True))

    def test_bounded_and_suffix(self):
        self.assertEqual(server.select_range('bytes=0-31',100),(0,31,True))
        self.assertEqual(server.select_range('bytes=-16',100),(84,99,True))
        self.assertEqual(server.select_range('bytes=-200',100),(0,99,True))
        self.assertEqual(server.select_range('bytes=80-200',100),(80,99,True))

    def test_impossible_and_multiple_ranges(self):
        for value in ['bytes=100-','bytes=40-20','bytes=-0','bytes=-','bytes=0-1,2-3','not-range']:
            with self.subTest(value=value),self.assertRaises(ValueError):server.select_range(value,100)


if __name__=='__main__':unittest.main()
