"""2번 방식 확인 페이지 서버(scripts/yt_sync_serve.py) 허용 경로 시험."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('yt_sync_serve', ROOT / 'scripts' / 'yt_sync_serve.py')
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)


class YtSyncServeTests(unittest.TestCase):
    def test_page_board_and_probe_are_served(self):
        for path in ('/analysis/yt-sync/', '/analysis/yt-sync/index.html', '/analysis/yt-sync/yt_sync.mjs', '/analysis/yt-sync/stats.mjs',
                     '/analysis/browser/frame_probe.js', '/app/auto_overlay.mjs', '/app/auto/index.json'):
            self.assertIsNotNone(srv.resolve(path), path)

    def test_other_paths_rejected(self):
        for path in ('/qa/vision-accuracy/annotations/a.json', '/qa/human-judgments/x.json', '/analysis/models/rfdetr_base-7b18fa8/model.onnx',
                     '/analysis/browser/detect_run.mjs', '/analysis/yt-sync/../board_export.py', '/analysis/yt-sync/report.py',
                     '/app/auto/../index.html', '/app/main.mjs', '/app/auto/.hidden.json', '/scripts/serve_local.py', '/analysis/work/tab-capture/runs.jsonl'):
            self.assertIsNone(srv.resolve(path), path)

    def test_no_cross_origin_isolation_headers(self):
        # YouTube iframe은 COEP require-corp에서 막힌다 → 이 서버는 analysis_serve의 COOP/COEP를 상속하지 않는다.
        self.assertFalse(issubclass(srv.Handler, srv.AS.Handler))
        self.assertTrue(issubclass(srv.Handler, srv.serve_local.Handler))


if __name__ == '__main__':
    unittest.main()
