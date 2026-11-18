"""MP4(ISO BMFF) 영상 트랙의 프레임 시각 표를 표준 라이브러리만으로 읽는다.

디코딩은 하지 않는다. 컨테이너의 stts/ctts/stss/elst를 읽어 각 프레임의
표시 시각(PTS)과 키프레임 여부를 계산한다. 시간은 정수 tick과 timescale로
보존하고 초 값은 표시용으로만 쓴다. 't * 25 = frame' 같은 가정을 하지 않기 위한
기준표다.
"""
from __future__ import annotations

import json
import struct
import sys
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

CONTAINERS = {b'moov', b'trak', b'mdia', b'minf', b'stbl', b'edts', b'dinf'}


class Mp4Error(ValueError):
    pass


def iter_boxes(f, start: int, end: int):
    """[start,end) 범위의 box를 (type, payload_start, box_end)로 순회한다."""
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        header = f.read(8)
        if len(header) < 8:
            raise Mp4Error(f'truncated box header at {pos}')
        size, kind = struct.unpack('>I4s', header)
        payload = pos + 8
        if size == 1:
            size = struct.unpack('>Q', f.read(8))[0]
            payload = pos + 16
        elif size == 0:
            size = end - pos
        if size < payload - pos or pos + size > end:
            raise Mp4Error(f'invalid box size {size} for {kind!r} at {pos}')
        yield kind, payload, pos + size
        pos += size


def _full(f, start):
    f.seek(start)
    vf = struct.unpack('>I', f.read(4))[0]
    return vf >> 24, vf & 0xFFFFFF


@dataclass
class Track:
    handler: str = ''
    timescale: int = 0
    media_duration: int = 0
    codec: str = ''
    width: int = 0
    height: int = 0
    stts: list = field(default_factory=list)   # [(count, delta)]
    ctts: list = field(default_factory=list)   # [(count, offset)]
    stss: list | None = None                  # 1-based sync sample numbers; None = all sync
    elst: list = field(default_factory=list)   # [(segment_duration, media_time, rate)]


def _parse_trak(f, start, end, movie_timescale):
    t = Track()
    def walk(s, e):
        for kind, p, be in iter_boxes(f, s, e):
            if kind in CONTAINERS:
                walk(p, be)
            elif kind == b'mdhd':
                v, _ = _full(f, p)
                if v == 1:
                    f.seek(p + 4 + 16); t.timescale, t.media_duration = struct.unpack('>IQ', f.read(12))
                else:
                    f.seek(p + 4 + 8); t.timescale, t.media_duration = struct.unpack('>II', f.read(8))
            elif kind == b'hdlr':
                f.seek(p + 4 + 4); t.handler = f.read(4).decode('latin-1')
            elif kind == b'stsd':
                f.seek(p + 8)
                entry_size, fmt = struct.unpack('>I4s', f.read(8))
                t.codec = fmt.decode('latin-1')
                if t.handler == 'vide' or fmt in (b'avc1', b'avc3', b'hvc1', b'hev1', b'vp09', b'av01'):
                    f.seek(p + 8 + 8 + 24); t.width, t.height = struct.unpack('>HH', f.read(4))
            elif kind == b'stts':
                f.seek(p + 4); n = struct.unpack('>I', f.read(4))[0]
                data = f.read(8 * n); t.stts = [struct.unpack_from('>II', data, 8 * i) for i in range(n)]
            elif kind == b'ctts':
                v, _ = _full(f, p); f.seek(p + 4); n = struct.unpack('>I', f.read(4))[0]
                data = f.read(8 * n); fmt = '>Ii' if v == 1 else '>II'
                t.ctts = [struct.unpack_from(fmt, data, 8 * i) for i in range(n)]
            elif kind == b'stss':
                f.seek(p + 4); n = struct.unpack('>I', f.read(4))[0]
                data = f.read(4 * n); t.stss = list(struct.unpack(f'>{n}I', data))
            elif kind == b'elst':
                v, _ = _full(f, p); f.seek(p + 4); n = struct.unpack('>I', f.read(4))[0]
                for _ in range(n):
                    if v == 1:
                        dur, mt = struct.unpack('>Qq', f.read(16))
                    else:
                        dur, mt = struct.unpack('>Ii', f.read(8))
                    rate = struct.unpack('>hh', f.read(4))[0]
                    t.elst.append((dur, mt, rate))
    walk(start, end)
    return t


def read_tracks(path):
    with open(path, 'rb') as f:
        f.seek(0, 2); size = f.tell()
        moov = None
        for kind, p, be in iter_boxes(f, 0, size):
            if kind == b'moov':
                moov = (p, be)
        if not moov:
            raise Mp4Error('moov box not found')
        movie_timescale = None
        tracks = []
        for kind, p, be in iter_boxes(f, *moov):
            if kind == b'mvhd':
                v, _ = _full(f, p)
                f.seek(p + 4 + (16 if v == 1 else 8)); movie_timescale = struct.unpack('>I', f.read(4))[0]
            elif kind == b'trak':
                tracks.append(_parse_trak(f, p, be, movie_timescale))
        return movie_timescale, tracks


def frame_table(track: Track):
    """디코드 순서 샘플을 표시 순서 프레임 목록으로 바꾼다.

    반환: [{'index','pts','dts','keyframe','decode_index'}] (pts/dts는 media timescale tick,
    edit list의 첫 media_time만큼 앞당긴 표시 시각). 표시 순서로 정렬한다.
    """
    deltas = [d for c, d in track.stts for _ in range(c)]
    offsets = [o for c, o in track.ctts for _ in range(c)] if track.ctts else [0] * len(deltas)
    if len(offsets) != len(deltas):
        raise Mp4Error(f'ctts sample count {len(offsets)} != stts {len(deltas)}')
    shift = 0
    for dur, media_time, rate in track.elst:
        if media_time >= 0:
            shift = media_time
            break
    sync = None if track.stss is None else set(track.stss)
    frames, dts = [], 0
    for i, (delta, off) in enumerate(zip(deltas, offsets)):
        frames.append({'decode_index': i, 'dts': dts - shift, 'pts': dts + off - shift,
                       'keyframe': sync is None or (i + 1) in sync})
        dts += delta
    frames.sort(key=lambda fr: (fr['pts'], fr['decode_index']))
    for n, fr in enumerate(frames):
        fr['index'] = n
    return frames


def summarize(path):
    movie_timescale, tracks = read_tracks(path)
    video = next((t for t in tracks if t.handler == 'vide'), None)
    if video is None:
        raise Mp4Error('no video track')
    frames = frame_table(video)
    ts = video.timescale
    durations = [b['pts'] - a['pts'] for a, b in zip(frames, frames[1:])]
    hist = {}
    for d in durations:
        hist[d] = hist.get(d, 0) + 1
    keys = [fr['index'] for fr in frames if fr['keyframe']]
    gops = [b - a for a, b in zip(keys, keys[1:])]
    reorder = sum(1 for fr in frames if fr['index'] != fr['decode_index'])
    common = max(hist, key=hist.get) if hist else None
    return {
        'path': str(path),
        'codec': video.codec, 'width': video.width, 'height': video.height,
        'timescale': ts, 'movie_timescale': movie_timescale,
        'frame_count': len(frames),
        'first_pts_ticks': frames[0]['pts'] if frames else None,
        'last_pts_ticks': frames[-1]['pts'] if frames else None,
        'media_duration_ticks': video.media_duration,
        'media_duration_s': float(Fraction(video.media_duration, ts)) if ts else None,
        'edit_list': video.elst,
        'frame_delta_histogram_ticks': {str(k): v for k, v in sorted(hist.items())},
        'nominal_fps': float(Fraction(ts, common)) if common else None,
        'constant_frame_rate': len(hist) <= 1,
        'keyframe_count': len(keys),
        'gop_frames_min_max': [min(gops), max(gops)] if gops else None,
        'b_frame_reorder_frames': reorder,
    }


def frame_at(frames, timescale, seconds):
    """seconds 시각에 표시 중인 프레임(pts <= t 인 마지막 프레임)을 찾는다."""
    target = Fraction(seconds).limit_denominator(10**9) * timescale
    lo, hi = 0, len(frames)
    while lo < hi:
        mid = (lo + hi) // 2
        if frames[mid]['pts'] <= target:
            lo = mid + 1
        else:
            hi = mid
    return frames[lo - 1] if lo else None


if __name__ == '__main__':
    out = [summarize(Path(p)) for p in sys.argv[1:]]
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    print()
