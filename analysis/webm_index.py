"""MediaRecorder WebM의 프레임 시각 목록(읽기 전용, 설치 없음). 탭 녹화 spike용(작업 qitem-20261117022302).

EBML을 최소한으로 읽는다: Segment → Info(TimecodeScale, Duration 유무) / Tracks(코덱·크기) / Cues 유무 / Cluster(Timecode) → SimpleBlock.
MediaRecorder는 Segment·Cluster 크기를 '모름(unknown size)'으로 쓰므로 그 경우 하위 요소로 이어서 읽는다.
사용: python3 analysis/webm_index.py <file.webm>
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

SEGMENT, CLUSTER, TIMECODE, SIMPLEBLOCK, BLOCKGROUP, BLOCK = 0x18538067, 0x1F43B675, 0xE7, 0xA3, 0xA0, 0xA1
INFO, TIMECODESCALE, DURATION, TRACKS, CUES, TRACKENTRY, CODECID, VIDEO, PIXW, PIXH = 0x1549A966, 0x2AD7B1, 0x4489, 0x1654AE6B, 0x1C53BB6B, 0xAE, 0x86, 0xE0, 0xB0, 0xBA
CONTAINERS = {SEGMENT, CLUSTER, INFO, TRACKS, TRACKENTRY, VIDEO, BLOCKGROUP}


def vint(b, i, keep_marker=False):
    first = b[i]
    n = 1
    while n <= 8 and not first & (0x80 >> (n - 1)):
        n += 1
    v = first if keep_marker else first & (0xFF >> n)
    for k in range(1, n):
        v = (v << 8) | b[i + k]
    unknown = not keep_marker and v == (1 << (7 * n)) - 1
    return v, n, unknown


def uint(b):
    return int.from_bytes(b, 'big')


def index(path):
    b = Path(path).read_bytes()
    info = {'bytes': len(b), 'timecode_scale_ns': 1_000_000, 'has_duration': False, 'has_cues': False, 'codec': None, 'size': None}
    frames, cluster_tc = [], 0

    def walk(i, end):
        nonlocal cluster_tc
        while i < end and i < len(b):
            eid, n1, _ = vint(b, i, keep_marker=True)
            size, n2, unknown = vint(b, i + n1)
            start = i + n1 + n2
            stop = len(b) if unknown else start + size
            if eid == CUES:
                info['has_cues'] = True
            if eid == DURATION:
                info['has_duration'] = True
            if eid == TIMECODESCALE:
                info['timecode_scale_ns'] = uint(b[start:stop])
            if eid == CODECID:
                info['codec'] = b[start:stop].decode('ascii', 'replace')
            if eid == PIXW:
                info['size'] = [uint(b[start:stop]), info['size'][1] if info['size'] else None]
            if eid == PIXH:
                info['size'] = [info['size'][0] if info['size'] else None, uint(b[start:stop])]
            if eid == TIMECODE:
                cluster_tc = uint(b[start:stop])
            if eid in (SIMPLEBLOCK, BLOCK):
                _, tn, _ = vint(b, start)
                rel = int.from_bytes(b[start + tn:start + tn + 2], 'big', signed=True)
                flags = b[start + tn + 2]
                frames.append({'t_ms': (cluster_tc + rel) * info['timecode_scale_ns'] / 1e6, 'key': bool(flags & 0x80), 'bytes': size})
            if eid in CONTAINERS:
                if unknown and eid == CLUSTER:
                    # 크기 모르는 Cluster: 다음 Cluster 시작 전까지 하위 요소. 다음 Cluster ID가 나오면 상위로 돌아간다.
                    i = walk_cluster(start)
                    continue
                walk(start, stop)
            i = stop
        return i

    def walk_cluster(i):
        nonlocal cluster_tc
        while i < len(b):
            eid, n1, _ = vint(b, i, keep_marker=True)
            if eid == CLUSTER:
                return i
            size, n2, unknown = vint(b, i + n1)
            start = i + n1 + n2
            if eid == TIMECODE:
                cluster_tc = uint(b[start:start + size])
            if eid in (SIMPLEBLOCK,):
                _, tn, _ = vint(b, start)
                rel = int.from_bytes(b[start + tn:start + tn + 2], 'big', signed=True)
                frames.append({'t_ms': (cluster_tc + rel) * info['timecode_scale_ns'] / 1e6, 'key': bool(b[start + tn + 2] & 0x80), 'bytes': size})
            i = start + size
        return i

    walk(0, len(b))
    return info, frames


def summary(path):
    info, frames = index(path)
    ts = sorted(f['t_ms'] for f in frames)
    d = [round(b - a, 3) for a, b in zip(ts, ts[1:])]
    out = {**info, 'frames': len(frames), 'keyframes': sum(f['key'] for f in frames), 'span_s': round((ts[-1] - ts[0]) / 1000, 3) if ts else None}
    if d:
        out.update({'mean_fps': round(len(d) / ((ts[-1] - ts[0]) / 1000), 3), 'dt_ms_median': statistics.median(d), 'dt_ms_min': min(d), 'dt_ms_max': max(d),
                    'dt_ms_p05_p95': [sorted(d)[int(.05 * len(d))], sorted(d)[int(.95 * len(d))]],
                    'gaps_over_50ms': sum(1 for x in d if x > 50), 'gaps_over_100ms': sum(1 for x in d if x > 100), 'distinct_dt': len(set(d))})
    return out, ts


if __name__ == '__main__':
    s, _ = summary(sys.argv[1])
    print(json.dumps(s, ensure_ascii=False, indent=1))
