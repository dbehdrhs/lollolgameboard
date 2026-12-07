"""#23 구간별 오디오 정렬(analysis/sync23.align) 합성 시험: 정답 offset을 아는 편집본으로 잰다.

두 마이크가 같은 사건(공 차는 소리·휘슬 같은 짧은 소리)을 약하게 함께 듣고, 나머지는 각자 다른 잡음이라고 본다.
numpy·scipy가 필요하다(Windows 학습 Python으로 실행: python.exe -m unittest tests.test_sync23).
"""
import unittest

import numpy as np

from analysis import sync23 as S

SR = S.SR
FRAME = 1 / 25          # 최저 fps 25 기준 1프레임


def scene(seconds, seed):
    """짧은 사건 소리(평균 0.7초 간격)와 약한 배경. 기준 마이크 쪽 신호."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    x = 0.05 * rng.standard_normal(n).astype(np.float32)
    t = 0
    while True:
        t += rng.exponential(0.7)
        i = int(t * SR)
        if i >= n - SR:
            break
        L = int(rng.uniform(0.02, 0.25) * SR)
        burst = rng.standard_normal(L) * np.exp(-np.arange(L) / (0.3 * L)) * rng.uniform(0.3, 1.5)
        x[i:i + L] += burst.astype(np.float32)
    return x


def other_mic(shared, seed, gain=0.35):
    """다른 휴대폰: 같은 사건을 작게(거리) 듣고 자기 잡음이 더 크다."""
    rng = np.random.default_rng(seed)
    return (gain * shared + 0.12 * rng.standard_normal(len(shared))).astype(np.float32)


class AlignSynthetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = scene(300, 1)
        # 편집본: 기준 [10,100) + [113,200) + [205,290) 를 이어 붙임 → 편집본 컷 90, 177초, offset 10, 23, 28초
        parts = [(10, 100), (113, 200), (205, 290)]
        cls.truth = []
        t = 0.0
        for a, b in parts:
            cls.truth.append((t, t + (b - a), a - t))
            t += b - a
        cls.end = t
        cls.edt = other_mic(np.concatenate([cls.ref[int(a * SR):int(b * SR)] for a, b in parts]), 2)

    def check(self, segs):
        for (a, b, off) in self.truth:
            mid = (a + b) / 2
            sg = next(g for g in segs if g['src_start'] <= mid < g['src_end'])
            self.assertEqual(sg['status'], 'auto', sg)
            self.assertLess(abs(sg['offset'] - off), FRAME, (sg['offset'], off))

    def test_visual_cuts_given(self):
        segs, cuts, *_ = S.align(self.ref, self.edt, [{'t': 90.0, 'kind': 'video'}, {'t': 177.0, 'kind': 'video'}], self.end)
        self.assertEqual(len(segs), 3)
        self.check(segs)

    def test_hidden_cut_found_from_sound(self):
        """화면 컷을 하나 놓쳐도(177초) 소리 offset이 바뀌는 곳에서 나누고, 틀린 offset을 자동 확정하지 않는다."""
        segs, cuts, *_ = S.align(self.ref, self.edt, [{'t': 90.0, 'kind': 'video'}], self.end)
        steps = [c for c in cuts if c['kind'] == 'audio_step']
        self.assertEqual(len(steps), 1, cuts)
        self.assertLessEqual(abs(steps[0]['t'] - 177.0), S.WIN2_S, steps)
        for sg in segs:                               # 자동 확정된 구간 안의 모든 시각은 정답 offset과 1프레임 안
            if sg['status'] != 'auto':
                continue
            for (a, b, off) in self.truth:
                lo, hi = max(a, sg['src_start']), min(b, sg['src_end'])
                if hi - lo > S.WIN2_S:                # 경계 창 하나(±4초)는 앞뒤가 섞일 수 있다
                    self.assertLess(abs(sg['offset'] - off), FRAME, (sg, off))

    def test_unrelated_audio_not_confirmed(self):
        """기준에 없는 소리(편집 중 넣은 다른 소리)는 '불확실'. 틀린 확정 0."""
        foreign = other_mic(scene(30, 9), 10)
        edt = np.concatenate([self.edt[:int(90 * SR)], foreign])
        segs, *_ = S.align(self.ref, edt, [{'t': 90.0, 'kind': 'video'}], 120.0)
        self.assertEqual(segs[0]['status'], 'auto')
        self.assertLess(abs(segs[0]['offset'] - 10), FRAME)
        self.assertEqual(segs[1]['status'], 'uncertain', segs[1])

    def test_offset_decrease_flagged(self):
        """편집이 순서를 바꾸면(뒤 구간 offset이 더 작음) 그 구간은 '불확실'."""
        parts = [(150, 200), (20, 70)]
        edt = other_mic(np.concatenate([self.ref[int(a * SR):int(b * SR)] for a, b in parts]), 3)
        segs, *_ = S.align(self.ref, edt, [{'t': 50.0, 'kind': 'video'}], 100.0)
        self.assertEqual(segs[0]['status'], 'auto')
        self.assertEqual(segs[1]['status'], 'uncertain')
        self.assertEqual(segs[1].get('why'), 'offset_decrease')


if __name__ == '__main__':
    unittest.main()
