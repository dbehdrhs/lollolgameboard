import importlib.util
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analysis import labels as L  # noqa: E402
from analysis import labels_score as S  # noqa: E402

spec = importlib.util.spec_from_file_location('serve_local_labels', ROOT / 'scripts' / 'serve_local.py')
serve_local = importlib.util.module_from_spec(spec); spec.loader.exec_module(serve_local)


def lab(q=1, f=1000, ball=('visible', [100, 100]), persons=(), status='done', rater='user', pas=1, det_verdict=None, note=''):
    return {'quarter': q, 'frame': f, 'rater': rater, 'pass': pas, 'status': status, 'note': note,
            'ball': {'state': ball[0], 'xy': ball[1], 'det_verdict': det_verdict},
            'persons': [dict(p) for p in persons]}


class SelectionTests(unittest.TestCase):
    def test_candidates_exclude_windows_and_edges(self):
        c = L.candidates(36000, tuning_frames=[1000])
        self.assertTrue(all(i % 5 == 0 for i in c))
        self.assertGreaterEqual(min(c), 250); self.assertLess(max(c), 36000 - 250)
        for a, b in L.PROTECTED:
            self.assertFalse(any(a - 250 <= i < b + 250 for i in c))
        self.assertFalse(any(22250 <= i < 24250 for i in c))
        self.assertFalse(any(750 <= i <= 1250 for i in c))

    def test_allocate_proportional_and_exact_total(self):
        self.assertEqual(L.allocate([100, 100, 50], 5), [2, 2, 1])
        self.assertEqual(sum(L.allocate([600, 431, 77, 600], 50)), 50)

    def test_scene_of_view(self):
        sq = lambda x0, x1: [[x0, -10], [x1, -10], [x1, 10], [x0, 10]]
        self.assertEqual(L.scene_of_view(sq(0, 20)), 'right_goal')
        self.assertEqual(L.scene_of_view(sq(80, 120)), 'left_goal')   # 판 밖은 잘라서 본다
        self.assertEqual(L.scene_of_view(sq(35, 60)), 'halfway')
        self.assertEqual(L.scene_of_view(None), 'unknown')
        self.assertEqual(L.scene_of_view(sq(-50, -10)), 'unknown')

    def test_select_is_reproducible_spaced_and_mixed(self):
        cands = L.candidates(36000)
        scene = lambda i: ('right_goal', 'halfway', 'left_goal', 'unknown')[(i // 1500) % 4]
        a = L.select_quarter(cands, scene, 50, seed='s'); b = L.select_quarter(cands, scene, 50, seed='s')
        self.assertEqual(a['frames'], b['frames'])
        self.assertEqual(len(a['frames']), 50)
        fr = a['frames']
        self.assertTrue(all(y - x >= L.MIN_GAP for x, y in zip(fr, fr[1:])))
        self.assertTrue(all(a['scene_counts'][s] >= 8 for s in L.SCENES[:3]))
        self.assertEqual(sum(x['picked'] for x in a['bins']), 50)

    def test_holdout_ranges(self):
        r = L.holdout_ranges({'frames': [{'quarter': 1, 'frame': 5000}]})
        self.assertTrue(L.in_ranges(4750, r[1])); self.assertTrue(L.in_ranges(5250, r[1]))
        self.assertFalse(L.in_ranges(5251, r[1])); self.assertFalse(L.in_ranges(4749, r[1]))


class ValidationTests(unittest.TestCase):
    def test_valid_label_normalized(self):
        d = L.validate_label(lab(persons=[{'det': 0, 'verdict': 'correct', 'bbox': [1, 2, 30, 60], 'score': .9, 'junk': 1}]), {(1, 1000)})
        self.assertEqual(d['schema'], 'lollolfc-label/1'); self.assertEqual(d['time_s'], 40.0)
        self.assertNotIn('junk', d['persons'][0])

    def test_rejections(self):
        bad = [
            (lab(f=7600), '보호'), (lab(f=1005), 'holdout'), (lab(rater='bob'), 'rater'),
            (lab(ball=('visible', None)), 'xy'), (lab(ball=(None, None)), '공 상태'),
            (lab(persons=[{'det': 0, 'verdict': None, 'bbox': [1, 2, 30, 60]}]), '판정'),
            (lab(persons=[{'det': None, 'verdict': 'added', 'bbox': [1, 2, 1.5, 60]}]), '작'),
            (lab(persons=[{'det': None, 'verdict': 'added', 'bbox': [1, 2, 3000, 60]}]), '값'),
            (lab(status='skip'), '이유'),
        ]
        allowed = {(1, 1000), (1, 7600)}
        for doc, word in bad:
            with self.subTest(word=word), self.assertRaises(ValueError) as cm:
                L.validate_label(doc, allowed)
            self.assertIn(word, str(cm.exception))

    def test_skip_with_reason_allowed_without_ball(self):
        d = L.validate_label(lab(status='skip', ball=(None, None), note='흐림'), {(1, 1000)})
        self.assertEqual(d['status'], 'skip')

    def test_save_keeps_history(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            p, d = L.save_label(lab(), t, {(1, 1000)}, now=datetime(2026, 11, 20, tzinfo=timezone.utc))
            self.assertEqual(p.name, 'q1_001000.json'); self.assertEqual(d['revision'], 1)
            p2, d2 = L.save_label(lab(ball=('absent', None)), t, {(1, 1000)}, now=datetime(2026, 11, 20, 0, 1, tzinfo=timezone.utc))
            self.assertEqual(p, p2); self.assertEqual(d2['revision'], 2)
            self.assertEqual(len(list((t / 'history').iterdir())), 1)
            p3, _ = L.save_label(lab(pas=2, rater='reviewer'), t, {(1, 1000)})
            self.assertEqual(p3.parent.name, 'second')
            self.assertEqual(len(L.load_labels(t, 1)), 1); self.assertEqual(len(L.load_labels(t, 2)), 1)


class ScoreTests(unittest.TestCase):
    def test_ball_and_person_counts(self):
        P = lambda v, b, det=0: {'det': det, 'verdict': v, 'bbox': b}
        labels = {
            (1, 0): L.validate_label(lab(f=0, ball=('visible', [100, 100]), persons=[P('correct', [0, 0, 10, 20]), P('wrong', [50, 0, 60, 20], 1),
                                                                                     P('uncertain', [100, 0, 110, 20], 2), P('added', [200, 0, 210, 20], None)])),
            (1, 5): L.validate_label(lab(f=5, ball=('absent', None))),
            (1, 10): L.validate_label(lab(f=10, ball=('uncertain', None))),
            (1, 15): L.validate_label(lab(f=15, ball=('visible', [300, 300]))),
            (1, 20): L.validate_label(lab(f=20, status='skip', ball=(None, None), note='흐림')),
        }
        dets = {
            (1, 0): {'ball': [[105, 103, .9], [400, 400, .2]], 'persons': [[0, 0, 10, 20, .9], [50, 0, 60, 20, .8], [100, 0, 110, 20, .5]]},
            (1, 5): {'ball': [[1, 1, .5]], 'persons': []},
            (1, 10): {'ball': [[1, 1, .5]], 'persons': []},
            (1, 15): {'ball': [[340, 300, .6]], 'persons': []},
        }
        r = L.score(labels, dets)
        self.assertEqual(r['frames_scored'], 4); self.assertEqual(r['frames_skipped'], 1)
        b = r['ball']
        self.assertEqual((b['tp'], b['fp'], b['fn'], b['tn'], b['uncertain_frames']), (1, 2, 1, 0, 1))
        p = r['person']
        self.assertEqual((p['tp'], p['fp'], p['fn'], p['uncertain_preds']), (1, 1, 1, 1))
        self.assertEqual(p['precision'], .5); self.assertEqual(p['recall'], .5)

    def test_agreement(self):
        P = lambda v, b, det: {'det': det, 'verdict': v, 'bbox': b}
        a = {(1, 0): L.validate_label(lab(f=0, persons=[P('correct', [0, 0, 10, 20], 0), P('wrong', [50, 0, 60, 20], 1)]))}
        b = {(1, 0): L.validate_label(lab(f=0, ball=('visible', [104, 100]), persons=[P('correct', [0, 0, 10, 20], 0), P('correct', [50, 0, 60, 20], 1)]))}
        r = L.agreement(a, b)
        self.assertEqual(r['frames'], 1); self.assertEqual(r['ball_state_agree'], 1.0)
        self.assertEqual(r['ball_xy_agree_when_both_visible'], 1.0)
        self.assertEqual(r['person_verdict_agree'], .5); self.assertAlmostEqual(r['person_box_f1_mean'], 2 / 3, 3)

    def test_score_script_writes_files_and_skips_dev_test(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); (t / 'det').mkdir()
            (t / 'det' / 'q1_001000.json').write_text(json.dumps({'quarter': 1, 'frame': 1000, 'ball': {'xy': [100, 100], 'score': .8, 'bbox': [95, 95, 105, 105]},
                                                                    'persons': [{'bbox': [0, 0, 10, 20], 'score': .9}]}))
            (t / 'det' / 'q1_002000.json').write_text(json.dumps({'quarter': 1, 'frame': 2000, 'ball': None, 'persons': []}))
            allowed = {(1, 1000), (1, 2000)}
            L.save_label(lab(det_verdict='correct', persons=[{'det': 0, 'verdict': 'correct', 'bbox': [0, 0, 10, 20]}]), t, allowed)
            L.save_label(lab(f=2000, rater='dev-test', ball=('absent', None)), t, allowed)
            r = S.main(['--labels', str(t)])
            self.assertEqual(r['frames_scored'], 1)
            self.assertEqual(r['ball']['precision'], 1.0); self.assertEqual(r['person']['recall'], 1.0)
            self.assertEqual(r['buttons']['ball']['correct'], 1)
            self.assertTrue((t / 'score-b2.json').is_file()); self.assertIn('| 공 | 100.0%', (t / 'score-b2.md').read_text(encoding='utf-8'))
            ext = t / 'trial.json'; ext.write_text(json.dumps({'q1_001000': {'ball': [], 'persons': [[0, 0, 10, 20, .7]]}}))
            r2 = S.main(['--labels', str(t), '--dets', str(ext), '--name', 'trial', '--contaminated'])
            self.assertTrue(r2['contaminated']); self.assertEqual(r2['ball']['recall'], 0.0)
            self.assertIn('오염 가능', (t / 'score-trial.md').read_text(encoding='utf-8'))


class ServerTests(unittest.TestCase):
    """실제 serve_local 서버를 띄워 채점 경로를 확인한다(임시 폴더)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); t = Path(cls.tmp.name)
        cls.api = serve_local.label_api(); cls.old = cls.api.LABELS; cls.api.LABELS = t
        (t / 'frames').mkdir(); (t / 'det').mkdir()
        (t / 'holdout.json').write_text(json.dumps({'version': 'v1', 'frames': [{'quarter': 1, 'frame': 1000, 'second_rater': True}]}))
        (t / 'frames' / 'q1_f001000.jpg').write_bytes(b'\xff\xd8jpg')
        (t / 'det' / 'q1_001000.json').write_text('{"ball": null}')
        (t / 'secret.txt').write_text('no')
        Quiet = type('Quiet', (serve_local.Handler,), {'log_message': lambda *a: None})
        cls.srv = serve_local.ThreadingHTTPServer(('127.0.0.1', 0), Quiet)
        cls.base = f'http://127.0.0.1:{cls.srv.server_address[1]}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); cls.api.LABELS = cls.old; cls.tmp.cleanup()

    def req(self, path, body=None, headers=None):
        h = {'Content-Type': 'application/json'} if body is not None else {}
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(), headers=h,
                                   method='POST' if body is not None else 'GET')
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_post_saves_and_get_reads_back(self):
        code, data = self.req('/api/labels', lab())
        self.assertEqual(code, 200, data); self.assertTrue(json.loads(data)['ok'])
        self.assertTrue((self.api.LABELS / 'q1_001000.json').is_file())
        code, data = self.req('/labels/q1_001000.json'); self.assertEqual(code, 200); self.assertEqual(json.loads(data)['rater'], 'user')
        code, data = self.req('/api/labels/status'); st = json.loads(data)
        self.assertEqual(st['holdout'], 'holdout.json'); self.assertEqual(st['saved'][0]['frame'], 1000)
        self.assertEqual(self.req('/labels/frames/q1_f001000.jpg')[0], 200)

    def test_rejects_bad_requests(self):
        self.assertEqual(self.req('/api/labels', lab(f=2000))[0], 400)                          # holdout 밖
        self.assertEqual(self.req('/api/labels', lab(), {'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(self.req('/api/labels', lab(), {'Content-Type': 'text/plain'})[0], 400)
        for p in ('/labels/secret.txt', '/labels/../labels/holdout.json', '/labels/%2e%2e/x.json', '/labels/history/x.json'):
            with self.subTest(p=p):
                self.assertEqual(self.req(p)[0], 404)

    def test_existing_routes_still_work(self):
        self.assertEqual(self.req('/api/videos')[0], 200)
        self.assertEqual(self.req('/app/dev/label.html')[0], 200)
        self.assertEqual(self.req('/app/label.html')[0], 404)   # #66: 옛 책갈피 안내 페이지를 뺐다
        self.assertEqual(self.req('/api/youtube', {'url': ''})[0], 400)   # 원래 POST 처리로 간다


if __name__ == '__main__':
    unittest.main()


class LabelsFolderGuardTests(unittest.TestCase):
    """#36 후속: 점검용 시험 정답 폴더는 TEST_LABELS 표식이 있어야 하고, 실제 정답 폴더와 그 안은 거절한다."""

    def test_pick_labels(self):
        import importlib, sys as _s
        _s.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
        A = importlib.import_module('label_api')
        self.assertEqual(A.pick_labels({})[:2], (A.REAL_LABELS, False))
        self.assertIsNone(A.pick_labels({'LOLLOLFC_LABELS_DIR': str(A.REAL_LABELS)})[0])
        self.assertIsNone(A.pick_labels({'LOLLOLFC_LABELS_DIR': str(A.REAL_LABELS / 'second')})[0])
        with tempfile.TemporaryDirectory() as t:
            self.assertIsNone(A.pick_labels({'LOLLOLFC_LABELS_DIR': t})[0])        # 표식 없음
            (Path(t) / A.TEST_MARK).write_text('test')
            p, test, err = A.pick_labels({'LOLLOLFC_LABELS_DIR': t})
            self.assertEqual((p, test, err), (Path(t).resolve(), True, None))
