import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from analysis import mp4_index as m  # noqa: E402


def box(kind, payload=b''):
    return struct.pack('>I4s', 8 + len(payload), kind) + payload


def full(kind, version, payload):
    return box(kind, struct.pack('>I', version << 24) + payload)


def synthetic_mp4(stts, ctts, stss, elst_media_time=0, timescale=12800):
    mdhd = full(b'mdhd', 0, struct.pack('>IIII', 0, 0, timescale, sum(c * d for c, d in stts)) + b'\0' * 4)
    hdlr = full(b'hdlr', 0, b'\0' * 4 + b'vide' + b'\0' * 12 + b'v\0')
    entry = struct.pack('>I4s', 86, b'avc1') + b'\0' * 24 + struct.pack('>HH', 1280, 720) + b'\0' * 50
    stsd = full(b'stsd', 0, struct.pack('>I', 1) + entry)
    stts_b = full(b'stts', 0, struct.pack('>I', len(stts)) + b''.join(struct.pack('>II', *e) for e in stts))
    ctts_b = full(b'ctts', 0, struct.pack('>I', len(ctts)) + b''.join(struct.pack('>II', *e) for e in ctts)) if ctts else b''
    stss_b = full(b'stss', 0, struct.pack('>I', len(stss)) + b''.join(struct.pack('>I', s) for s in stss))
    stbl = box(b'stbl', stsd + stts_b + ctts_b + stss_b)
    mdia = box(b'mdia', mdhd + hdlr + box(b'minf', stbl))
    elst = full(b'elst', 0, struct.pack('>I', 1) + struct.pack('>Iihh', 0, elst_media_time, 1, 0))
    trak = box(b'trak', box(b'edts', elst) + mdia)
    mvhd = full(b'mvhd', 0, struct.pack('>IIII', 0, 0, timescale, 0) + b'\0' * 80)
    return box(b'ftyp', b'isom\0\0\0\0') + box(b'moov', mvhd + trak)


class Mp4IndexTests(unittest.TestCase):
    def write(self, data):
        f = tempfile.NamedTemporaryFile(suffix='.mp4', delete=False)
        f.write(data); f.close()
        self.addCleanup(Path(f.name).unlink)
        return f.name

    def test_bframe_reorder_and_edit_list_give_presentation_pts(self):
        # 디코드 순서 I P B B (dts 0,1,2,3d / ctts I+2d, P+4d, B+1d, B+1d → pts 2,5,3,4d) → 표시 순서 I B B P, edit list d 앞당김
        d = 512
        path = self.write(synthetic_mp4([(4, d)], [(1, 2 * d), (1, 4 * d), (2, d)], [1], elst_media_time=2 * d - d))
        _, tracks = m.read_tracks(path)
        frames = m.frame_table(tracks[0])
        self.assertEqual([f['decode_index'] for f in frames], [0, 2, 3, 1])
        self.assertEqual([f['pts'] for f in frames], [d, 2 * d, 3 * d, 4 * d])
        self.assertEqual([f['keyframe'] for f in frames], [True, False, False, False])

    def test_summary_reports_cfr_and_gop(self):
        path = self.write(synthetic_mp4([(300, 512)], None, [1, 151]))
        s = m.summarize(path)
        self.assertEqual((s['frame_count'], s['nominal_fps'], s['constant_frame_rate']), (300, 25.0, True))
        self.assertEqual(s['gop_frames_min_max'], [150, 150])
        self.assertEqual((s['width'], s['height'], s['codec']), (1280, 720, 'avc1'))

    def test_variable_frame_rate_is_not_hidden(self):
        path = self.write(synthetic_mp4([(10, 512), (1, 1024), (10, 512)], None, [1]))
        s = m.summarize(path)
        self.assertFalse(s['constant_frame_rate'])
        self.assertEqual(s['frame_delta_histogram_ticks'], {'512': 19, '1024': 1})

    def test_frame_at_uses_pts_not_time_times_fps(self):
        path = self.write(synthetic_mp4([(10, 512), (1, 1024), (10, 512)], None, [1]))
        _, tracks = m.read_tracks(path)
        frames = m.frame_table(tracks[0])
        # 10번 프레임만 2배 길다(pts 5120..6143). t=0.44s는 10번인데 t*25=11로 단정하면 틀린다.
        self.assertEqual(m.frame_at(frames, 12800, 0.44)['index'], 10)
        self.assertNotEqual(round(0.44 * 25), 10)
        self.assertEqual(m.frame_at(frames, 12800, 0.48)['index'], 11)
        self.assertIsNone(m.frame_at(frames, 12800, -1))

    def test_rejects_missing_moov(self):
        path = self.write(box(b'ftyp', b'isom\0\0\0\0'))
        with self.assertRaises(m.Mp4Error):
            m.summarize(path)

    @unittest.skipUnless(any((ROOT / 'video').glob('*1Q*.mp4')), '원본 영상 없음')
    def test_real_quarter_video_is_cfr_25fps_from_zero(self):
        s = m.summarize(next((ROOT / 'video').glob('*1Q*.mp4')))
        self.assertEqual((s['timescale'], s['first_pts_ticks'], s['nominal_fps']), (12800, 0, 25.0))
        self.assertTrue(s['constant_frame_rate'])
        self.assertEqual(s['frame_count'], 35613)


if __name__ == '__main__':
    unittest.main()
