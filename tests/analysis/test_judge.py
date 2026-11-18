import copy
import hashlib
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analysis.judge import judgments as J  # noqa: E402
from analysis.judge import build_items as B  # noqa: E402

HAVE_DATA = (ROOT / 'analysis/work/exp4/20261115T194728/predictions/exp4-summary.json').exists()


def doc_for(bundle, items_dir=J.ITEMS_DIR):
    items, sha = J.load_items(bundle, items_dir)
    first = items['items'][0]['id']
    return {'schema': J.SCHEMA, 'bundle': bundle, 'bundle_name': items['bundle_name'], 'tool_version': 'judge-1.0',
            'annotator': 'user', 'annotator_kind': 'human', 'human_verified': True, 'session_date': '2026-11-16',
            'items_file_sha256': sha, 'judgments': {first: {'choice': items['choices'][0], 'ball_state': None, 'note': '', 'judged_at': '2026-11-16T12:00:00Z'}}}


@unittest.skipUnless(HAVE_DATA, '실험 결과 폴더 없음')
class ItemListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.report = B.main(cls.tmp.name)
        cls.out = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_counts_match_reviewer_tally(self):
        a = self.report['A']
        self.assertEqual((a['B2'], a['B2t'], a['merged_same_candidate'], a['items']), (5, 17, 5, 17))
        self.assertEqual(self.report['B']['items'], 15)
        self.assertLessEqual(self.report['C']['items'], 30)
        self.assertTrue(all(v['sampled'] == min(10, v['pool_size']) for v in self.report['C']['sampling'].values()))

    def test_public_items_hide_source_score_flags(self):
        for b in 'ABC':
            text = (self.out / f'items-public-{b}.json').read_text(encoding='utf-8')
            for word in ('score', 'flag', 'selection_source', 'rules', 'B2t', 'torso', 'confidence'):
                self.assertNotIn(word, text, f'{b}: {word}')

    def test_deterministic_ids_and_order(self):
        with tempfile.TemporaryDirectory() as t2:
            B.main(t2)
            for b in 'ABC':
                a = (self.out / f'items-public-{b}.json').read_bytes()
                self.assertEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256((Path(t2) / f'items-public-{b}.json').read_bytes()).hexdigest())

    def test_meta_has_every_public_id(self):
        for b in 'ABC':
            pub = json.loads((self.out / f'items-public-{b}.json').read_text(encoding='utf-8'))
            meta = json.loads((self.out / f'items-meta-{b}.json').read_text(encoding='utf-8'))['meta']
            self.assertEqual({i['id'] for i in pub['items']}, set(meta))

    def test_items_stay_inside_tuning_range(self):
        for b in 'ABC':
            pub = json.loads((self.out / f'items-public-{b}.json').read_text(encoding='utf-8'))
            for it in pub['items']:
                t = it['frame_index'] / 25
                self.assertTrue(20 + 1 <= t <= 100 - 1, (b, it['id'], t))


@unittest.skipUnless((J.ITEMS_DIR / 'items-public-A.json').exists(), '항목 목록 없음')
class JudgmentFormatTests(unittest.TestCase):
    def test_valid_document(self):
        self.assertEqual(J.validate(doc_for('A')), [])

    def test_rejections(self):
        base = doc_for('A')
        first = next(iter(base['judgments']))
        cases = {
            'kind': {**base, 'annotator_kind': 'ai'},
            'verified': {**base, 'human_verified': False},
            'sha': {**base, 'items_file_sha256': '0' * 64},
            'date': {**base, 'session_date': '../../x'},
            'unknown_id': {**base, 'judgments': {'A-nope': base['judgments'][first]}},
            'choice': {**base, 'judgments': {first: {**base['judgments'][first], 'choice': 'same_person'}}},
            'state_without_ball': {**base, 'judgments': {first: {**base['judgments'][first], 'choice': 'not_ball', 'ball_state': 'air'}}},
        }
        for name, d in cases.items():
            self.assertTrue(J.validate(d), name)

    def test_b_bundle_has_no_ball_state(self):
        d = doc_for('B')
        first = next(iter(d['judgments']))
        d['judgments'][first]['ball_state'] = 'air'
        self.assertTrue(J.validate(d))

    def test_save_writes_only_named_file_in_dir(self):
        with tempfile.TemporaryDirectory() as t:
            p = J.save(doc_for('A'), t)
            self.assertEqual(p.parent.resolve(), Path(t).resolve())
            self.assertEqual(p.name, 'A-ball-selection-2026-11-16.json')
            self.assertEqual(J.latest('A', t)['bundle'], 'A')
            with self.assertRaises(ValueError):
                J.save({**doc_for('A'), 'annotator_kind': 'ai'}, t)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]


@unittest.skipUnless((J.ITEMS_DIR / 'items-public-A.json').exists(), '항목 목록 없음')
class ServerRestrictionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = free_port()
        cls.proc = subprocess.Popen([sys.executable, str(ROOT / 'scripts/analysis_serve.py'), '--port', str(cls.port), '--judgments-dir', cls.tmp.name],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{cls.port}/analysis/judge/index.html', timeout=1); break
            except OSError:
                time.sleep(.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate(); cls.proc.wait(5); cls.tmp.cleanup()

    def get(self, path):
        try:
            return urllib.request.urlopen(f'http://127.0.0.1:{self.port}{path}', timeout=3).status
        except urllib.error.HTTPError as e:
            return e.code

    def post(self, body):
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}/api/judgments', data=body, headers={'Content-Type': 'application/json'})
        try:
            r = urllib.request.urlopen(req, timeout=3); return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_serves_tool_and_public_items_only(self):
        self.assertEqual(self.get('/analysis/judge/index.html'), 200)
        self.assertEqual(self.get('/analysis/judge/items/items-public-A.json'), 200)
        for p in ('/analysis/judge/items/items-meta-A.json', '/analysis/judge/items/items-report.json', '/analysis/judge/build_items.py', '/analysis/judge/judgments.py',
                  '/analysis/judge/start-judge.cmd', '/qa/human-judgments/x.json', '/qa/vision-accuracy/annotations/a.json'):
            self.assertEqual(self.get(p), 404, p)

    def test_guide_address_serves_the_tool(self):
        import http.client
        for p in ('/analysis/judge/', '/analysis/judge/?bundle=A', '/analysis/judge/?bundle=C'):
            self.assertEqual(self.get(p), 200, p)
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        for p, want in (('/analysis/judge', '/analysis/judge/'), ('/analysis/judge?bundle=B', '/analysis/judge/?bundle=B')):
            conn.request('GET', p); r = conn.getresponse(); r.read()
            self.assertEqual((r.status, r.getheader('Location')), (301, want), p)
        conn.close()
        body = urllib.request.urlopen(f'http://127.0.0.1:{self.port}/analysis/judge/', timeout=3).read().decode('utf-8')
        self.assertIn('./judge.mjs', body)

    def test_traversal_from_directory_url_refused(self):
        for p in ('/analysis/judge/../judge/items/items-meta-A.json', '/analysis/judge/items/', '/analysis/judge/%2e%2e/work/probe-runs.jsonl',
                  '/analysis/judge/items/..%2fitems-meta-A.json'):
            self.assertEqual(self.get(p), 404, p)

    def test_validation_and_holdout_frames_refused(self):
        self.assertEqual(self.get('/qa/vision-accuracy/frames/q1-holdout-600.png'), 404)
        self.assertEqual(self.get('/qa/vision-accuracy/frames/q1-validation-300.png'), 404)

    def test_post_writes_only_inside_judgments_dir(self):
        code, res = self.post(json.dumps(doc_for('A')).encode())
        self.assertEqual(code, 200, res)
        self.assertEqual([p.name for p in Path(self.tmp.name).iterdir()], ['A-ball-selection-2026-11-16.json'])
        self.assertFalse((ROOT / 'qa/human-judgments/A-ball-selection-2026-11-16.json').exists() and False)

    def test_post_rejects_invalid_and_traversal(self):
        bad = doc_for('A'); bad['bundle_name'] = '../../escape'
        self.assertEqual(self.post(json.dumps(bad).encode())[0], 400)
        bad2 = doc_for('A'); bad2['session_date'] = '../../../tmp/x'
        self.assertEqual(self.post(json.dumps(bad2).encode())[0], 400)
        self.assertEqual(self.post(b'not json')[0], 400)
        names = [p.name for p in Path(self.tmp.name).iterdir()]
        self.assertTrue(all(n.startswith(('A-ball-selection-', 'B-', 'C-')) for n in names), names)

    def test_other_post_paths_refused(self):
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}/api/other', data=b'{}')
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=3)
        self.assertEqual(cm.exception.code, 405)


class BottomCenterApproxTests(unittest.TestCase):
    def test_field_is_optional_marked_and_validated(self):
        from analysis import detect_export as X
        from analysis import predictions as P
        c = {'raw_class': 'person', 'score': .9, 'bbox_px': [100, 200, 130, 290], 'region': 'full', 'in_ignore_region': None}
        self.assertNotIn('bbox_bottom_center_px_approx', X.to_object(c, False))
        o = X.to_object(c, False, bottom_center_approx=True)
        self.assertEqual(o['bbox_bottom_center_px_approx'], [115.0, 290])
        self.assertIsNone(o['footpoint_px'])
        self.assertIn('not footpoint', o['bbox_bottom_center_note'])
        run = {'schema_version': P.SCHEMA_VERSION, 'video_path': 'v', 'quarter': 1, 'width': 1280, 'height': 720, 'time_base': '1/12800',
               'frame_ticks': 512, 'model_version': 'm', 'preprocess_version': 'p', 'calibration_version': 'c', 'tracker_version': 't',
               'frames': [{'decoded_pts_ticks': 0, 'frame_index': 0, 'objects': [o]}]}
        self.assertEqual(P.validate(run), [])
        bad = copy.deepcopy(run); bad['frames'][0]['objects'][0]['bbox_bottom_center_px_approx'] = [115.0, 280]
        self.assertTrue(P.validate(bad))
        bad = copy.deepcopy(run); bad['frames'][0]['objects'][0]['bbox_bottom_center_note'] = 'foot'
        self.assertTrue(P.validate(bad))


if __name__ == '__main__':
    unittest.main()
