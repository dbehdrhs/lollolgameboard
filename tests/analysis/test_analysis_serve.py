import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('analysis_serve', ROOT / 'scripts' / 'analysis_serve.py')
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)


class AnalysisServeAllowlistTests(unittest.TestCase):
    def test_only_tuning_frames_are_served_from_reviewer_folder(self):
        self.assertTrue(srv.TUNING_FRAME.fullmatch('q1-tuning-30.png'))
        for name in ('q1-holdout-600.png', 'q2-validation-300.png', 'q1-tuning-30.json', 'x-tuning-30.png'):
            self.assertIsNone(srv.TUNING_FRAME.fullmatch(name), name)
            self.assertIsNone(srv.resolve_static('/qa/vision-accuracy/frames/' + name))

    def test_annotations_traversal_and_other_folders_rejected(self):
        for path in ('/qa/vision-accuracy/annotations/a.json', '/qa/vision-accuracy/manifest.json',
                     '/analysis/models/../../video/x.mp4', '/analysis/models/', '/analysis/work/probe-runs.jsonl',
                     '/analysis/models/.hidden', '/docs/project-brief.md'):
            self.assertIsNone(srv.resolve_static(path), path)

    @unittest.skipUnless((ROOT / 'analysis/models/rfdetr_base-7b18fa8/model.onnx').exists(), '모델 파일 없음')
    def test_approved_model_and_page_modules_are_served(self):
        self.assertIsNotNone(srv.resolve_static('/analysis/models/rfdetr_base-7b18fa8/model.onnx'))
        self.assertIsNotNone(srv.resolve_static('/analysis/browser/detect_core.mjs'))
        self.assertEqual(srv.TYPES['.wasm'], 'application/wasm')


if __name__ == '__main__':
    unittest.main()
