"""탭 녹화 spike 도구: WebM 프레임 시각 파서(MediaRecorder식 크기 모름 Segment·Cluster)와 비교 매칭."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import webm_index as W  # noqa: E402
from analysis import tab_capture_compare as C  # noqa: E402

UNKNOWN = b'\x01\xff\xff\xff\xff\xff\xff\xff'


def el(eid: bytes, payload: bytes) -> bytes:
    n = len(payload)
    assert n < 0x3FFF
    return eid + bytes([0x40 | (n >> 8), n & 0xFF]) + payload


def block(rel_ms: int, key: bool) -> bytes:
    return el(b'\xa3', b'\x81' + rel_ms.to_bytes(2, 'big', signed=True) + (b'\x80' if key else b'\x00') + b'xx')


def cluster(tc: int, blocks) -> bytes:
    return b'\x1f\x43\xb6\x75' + UNKNOWN + el(b'\xe7', tc.to_bytes(2, 'big')) + b''.join(blocks)


class WebmIndexTests(unittest.TestCase):
    def test_unknown_size_segment_and_clusters(self):
        info = el(b'\x15\x49\xa9\x66', el(b'\x2a\xd7\xb1', (1_000_000).to_bytes(3, 'big')))
        tracks = el(b'\x16\x54\xae\x6b', el(b'\xae', el(b'\x86', b'V_VP9') + el(b'\xe0', el(b'\xb0', b'\x05\x00') + el(b'\xba', b'\x02\xd0'))))
        data = (el(b'\x1a\x45\xdf\xa3', b'\x42\x82\x84webm') + b'\x18\x53\x80\x67' + UNKNOWN + info + tracks
                + cluster(0, [block(0, True), block(42, False), block(75, False)]) + cluster(1600, [block(0, False)]))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a.webm'; p.write_bytes(data)
            meta, frames = W.index(p)
            s, ts = W.summary(p)
        self.assertEqual(meta['codec'], 'V_VP9'); self.assertEqual(meta['size'], [1280, 720])
        self.assertFalse(meta['has_cues']); self.assertFalse(meta['has_duration'])
        self.assertEqual(ts, [0.0, 42.0, 75.0, 1600.0])
        self.assertEqual(s['keyframes'], 1); self.assertEqual(s['gaps_over_100ms'], 1); self.assertEqual(s['dt_ms_max'], 1525.0)


class CompareTests(unittest.TestCase):
    def test_greedy_iou_match(self):
        rec = [[0, 0, 10, 20], [100, 100, 110, 120], [300, 300, 310, 320]]
        orig = [[1, 0, 11, 20], [100, 101, 110, 121]]
        m = C.match(rec, orig)
        self.assertEqual(len(m), 2)
        self.assertTrue(all(u >= C.IOU_MIN for _, _, u in m))
        self.assertEqual(C.match([[0, 0, 10, 10]], [[20, 20, 30, 30]]), [])


if __name__ == '__main__':
    unittest.main()
