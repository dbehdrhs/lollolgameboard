import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import detect_export as X  # noqa: E402

LOAD = {'ok': True, 'provider': 'webgpu', 'wasmFiles': 'default', 'ortVersion': {'common': '1.31.1', 'web': '1.31.1'},
        'crossOriginIsolated': True, 'numThreads': 8}


class RuntimeMetadataTests(unittest.TestCase):
    def test_runtime_reflects_actual_provider_and_build(self):
        r = X.runtime_from_load(LOAD)
        self.assertIn('executionProvider=webgpu', r)
        self.assertIn('asyncify', r)
        self.assertNotIn('jsep', r)
        self.assertIn('1.31.1', r)

    def test_cpu_jsep_run_is_labelled_differently(self):
        r = X.runtime_from_load({**LOAD, 'provider': 'wasm', 'wasmFiles': 'jsep'})
        self.assertIn('executionProvider=wasm', r)
        self.assertIn('jsep', r)

    def test_failed_load_cannot_produce_runtime(self):
        with self.assertRaises(ValueError):
            X.runtime_from_load({'ok': False, 'provider': 'webgpu'})


if __name__ == '__main__':
    unittest.main()


class CombineTests(unittest.TestCase):
    def test_combo_takes_persons_from_full_and_balls_from_tiles_without_changing_values(self):
        P = {'raw_class': 'person', 'score': .9, 'bbox_px': [0, 0, 10, 30]}
        Bf = {'raw_class': 'sports_ball', 'score': .2, 'bbox_px': [50, 50, 54, 54]}
        Pt = {'raw_class': 'person', 'score': .8, 'bbox_px': [0, 0, 10, 30]}
        Bt = {'raw_class': 'sports_ball', 'score': .7, 'bbox_px': [60, 60, 66, 66]}
        t = {'pre': 1.0, 'infer': 10.0, 'post': 0.1}
        modes = {'full': {'candidates': [P, Bf], 'ball_selected': None, 't': t},
                 'sq560': {'candidates': [Pt, Bt], 'ball_selected': 1, 't': {'pre': 2.0, 'infer': 60.0, 'post': 0.2}}}
        out = X.combine(modes)
        combo = out['full+sq560ball']
        self.assertEqual(combo['candidates'], [P, Bt])
        self.assertEqual(combo['ball_selected'], 1)
        self.assertEqual(combo['t']['infer'], 70.0)
        self.assertIs(out['full'], modes['full'])
        self.assertNotIn('full+sq420ball', out)
