# Windows Python(numpy·scipy), 프로젝트 폴더에서: python -m analysis.calib65.test_tintegrate
import unittest
import numpy as np
from analysis.calib65 import tintegrate as M


class T(unittest.TestCase):
    def test_track_b_keeps_id_and_cuts(self):
        dets = {0: [[0, 0, 10, 20], [100, 0, 110, 20]], 1: [[101, 0, 111, 20], [1, 0, 11, 20]], 2: [[2, 0, 12, 20]], 3: [[3, 0, 13, 20]]}
        t = M.track_b(dets, cuts=[3])
        self.assertEqual(t[1], [t[0][1], t[0][0]])      # 순서가 바뀌어도 같은 번호
        self.assertEqual(t[2], [t[0][0]])
        self.assertNotIn(t[3][0], t[0])                 # 편집 구간이 바뀌면 새 번호

    def test_eligible_needs_enough_agreeing_frames(self):
        mk = lambda fr, ok: (fr, np.concatenate([[0], np.cumsum(ok)]))
        self.assertTrue(M.eligible(mk(list(range(30)), [1] * 30), 10))
        self.assertFalse(M.eligible(mk(list(range(10)), [1] * 10), 5))            # 함께 보인 프레임이 적다
        self.assertFalse(M.eligible(mk(list(range(30)), [1] * 15 + [0] * 15), 10))   # 절반만 맞는다
        self.assertFalse(M.eligible(mk(list(range(30)), [1] * 30), 200))          # 창 밖

    def test_offsets_fill_and_ramp(self):
        d = np.array([4.0, 0.0])
        off = M.offsets(list(range(0, 60)), {10: d, 20: d})
        self.assertTrue(np.allclose(off[15], d))                 # 틈은 이어 쓴다
        self.assertTrue(np.allclose(off[21], d * (1 - 1 / M.RAMP)))   # 끝은 천천히 0으로
        self.assertNotIn(20 + M.RAMP, off)
        self.assertNotIn(10, off)

    def test_merge_ball_prefers_b_and_carries_offset(self):
        A = {0: (10.0, 0.0), 5: (11.0, 0.0), 10: (12.0, 0.0)}
        B = {1: (10.5, 1.0)}                                      # 0번 A 공과 같은 때, 1.1 m 차이
        out = M.merge_ball(A, B)
        self.assertNotIn(0, out); self.assertEqual(out[1][2], 'B')
        self.assertEqual(out[5][2], 'Ao'); self.assertGreater(out[5][1], 0)    # 차이를 이어 쓴 A 공
        self.assertLess(out[10][1], out[5][1])

    def test_merge_ball_disagreement_keeps_the_continuing_one(self):
        A = {0: (10.0, 0.0), 5: (11.0, 0.0), 10: (12.0, 0.0)}
        out = M.merge_ball(A, {6: (40.0, 20.0)})                 # B 공이 30 m 밖: 이웃 A 공과 이어지는 A를 쓴다
        self.assertIn(5, out); self.assertNotIn(6, out)
        out = M.merge_ball({5: (11.0, 0.0)}, {6: (40.0, 20.0)})  # 가릴 이웃이 없으면 둘 다 뺀다
        self.assertEqual(out, {})


class V(unittest.TestCase):
    def test_verdict_thresholds_and_missing_truth(self):
        from analysis.calib65 import judge65 as Jd
        pair = {'a': {'jump_rate': 0.015}, 'map': {'jump_rate': 0.019, 'AB_px': 100}, 'null': {'AB_px': 25}}
        ball = {'A': {'break_rate': 0.08, 'shown_frames': 1000}, 'map': {'break_rate': 0.09, 'shown_frames': 1100, 'b_near': (0.4, 10), 'b_near_null': (0.2, 10)}}
        cnt = {'truth_players': 557, 'A': {'missing': 117, 'excess': 2}, 'map': {'missing': 110, 'excess': 5}}
        sc = {'A': {'ball_hit': 1, 'ball_none': 17}, 'AB': {'ball_hit': 5, 'ball_none': 12}}
        self.assertTrue(Jd.verdict(pair, ball, cnt, sc)['adopt'])                       # 모두 문턱에 걸침
        cnt['map']['excess'] = 6
        v = Jd.verdict(pair, ball, cnt, sc)
        self.assertFalse(v['adopt']); self.assertFalse(v['judgments']['4_excess']['ok'])
        cnt.update(truth_players=700)                                                   # 정답 선수가 많은 경기는 문턱도 같은 비율로: round(6.3) = 6
        v = Jd.verdict(pair, ball, cnt, sc)
        self.assertEqual(v['judgments']['4_excess']['ref'], 6); self.assertTrue(v['adopt'])
        cnt.update(truth_players=500)                                                   # 4.5는 5로 올린다(짝수 반올림이면 4)
        self.assertEqual(Jd.verdict(pair, ball, cnt, sc)['judgments']['4_excess']['ref'], 5)
        cnt.update(truth_players=300)                                                   # 2.7 → 3
        self.assertFalse(Jd.verdict(pair, ball, cnt, sc)['judgments']['4_excess']['ok'])
        v = Jd.verdict(pair, ball, None, None)                                           # 정답이 없으면 정하지 않는다
        self.assertIsNone(v['adopt']); self.assertIsNone(v['judgments']['3_missing']['ok'])
        pair['map']['jump_rate'] = 0.021
        self.assertFalse(Jd.verdict(pair, ball, None, None)['adopt'])                    # 정답 없이도 어긴 판정이 있으면 채택 안 함

    def test_answers_give_judgments_3_4_8(self):
        from analysis.calib65 import judge65 as Jd
        qs = [{'id': f'P{k:02d}', 'kind': 'p'} for k in range(1, 7)] + [{'id': 'B01', 'kind': 'b', 'src': ['ab']}, {'id': 'B02', 'kind': 'b', 'src': ['a', 'ab']}]
        qdoc = {'qid': 'x', 'n_moments': 30, 'total': {'p': 6, 'b': 2}, 'asked': {'p': 6, 'b': 2}, 'questions': qs}
        none = {'a': 17, 'map': 12}
        good = {'qid': 'x', 'answers': {**{q['id']: 'new' for q in qs[:6]}, 'B01': 'yes', 'B02': 'na'}}
        j, info = Jd.from_answers(qdoc, good, none)                                      # 모두 새 선수, 공은 통합 쪽이 맞음
        self.assertEqual([j[k][2] for k in ('3_missing', '4_excess', '8_ball_truth')], [True, True, True]); self.assertEqual(info['ball_hit'], {'a': 0, 'ab': 2})
        bad = {'qid': 'x', 'answers': {**{q['id']: 'no' for q in qs[:6]}, 'B01': 'no', 'B02': 'ga'}}
        j, _ = Jd.from_answers(qdoc, bad, none)                                          # 모두 선수 아님, 공은 A 쪽이 맞음
        self.assertEqual([j[k][2] for k in ('3_missing', '4_excess', '8_ball_truth')], [False, False, False]); self.assertEqual(j['4_excess'][:2], (6, 3))
        edge = {'qid': 'x', 'answers': {**good['answers'], 'P01': 'dup', 'P02': 'no', 'P03': 'dup'}}
        self.assertTrue(Jd.from_answers(qdoc, edge, none)[0]['4_excess'][2])             # 3은 문턱에 걸침
        self.assertFalse(Jd.from_answers({**qdoc, 'total': {'p': 12, 'b': 2}}, edge, none)[0]['4_excess'][2])   # 절반만 뽑았으면 3 × 2 = 6 > 3
        self.assertEqual(Jd.from_answers({**qdoc, 'n_moments': 60}, edge, none)[0]['4_excess'][1], 6)           # 순간이 60개면 문턱 6
        j, info = Jd.from_answers(qdoc, {'qid': 'x', 'answers': {**good['answers'], 'P01': 'unknown', 'P02': 'unknown', 'B01': 'unknown'}}, none)
        self.assertIsNone(j['3_missing'][2]); self.assertEqual(info['unknown'], 3)       # 모르겠음 3/8 > 25%
        j, info = Jd.from_answers(qdoc, {'qid': 'x', 'answers': {**good['answers'], 'P01': 'unknown', 'B02': 'both'}}, none)
        self.assertEqual(j['3_missing'][0], 5); self.assertEqual(info['ball_hit'], {'a': 1, 'ab': 2})   # 모르겠음은 새 선수가 아니다. 둘 다 맞음은 양쪽에 1씩
        self.assertEqual(j['4_excess'][0], 1)                                             # 모르겠음은 넘친 점으로 센다
        qs9 = qs + [{'id': f'B{k:02d}', 'kind': 'b', 'src': ['ab']} for k in range(3, 9)]  # 질문 14개(26.12.26과 같은 수): 모르겠음 3개까지 판정이 나온다
        q14 = {**qdoc, 'total': {'p': 6, 'b': 8}, 'asked': {'p': 6, 'b': 8}, 'questions': qs9}
        a14 = {'qid': 'x', 'answers': {**good['answers'], **{q['id']: 'yes' for q in qs9[8:]}, 'P01': 'unknown', 'P02': 'unknown', 'P03': 'unknown', 'P04': 'dup'}}
        j, info = Jd.from_answers(q14, a14, none)
        self.assertEqual(j['4_excess'], (4, 3, False)); self.assertEqual(info['unknown'], 3)   # 모르겠음 3 + 같은 선수 1 = 4 > 3
        j, info = Jd.from_answers(qdoc, {'qid': 'x', 'answers': {**good['answers'], 'B01': 'unknown', 'B02': 'unknown'}}, none)
        self.assertEqual(info['ball_hit'], {'a': 1, 'ab': 0})                             # 공 모르겠음: A 후보가 있는 B02만 A 쪽 1. 통합에만 후보가 있는 B01은 안 센다
        self.assertFalse(Jd.from_answers(qdoc, good, {'a': 12, 'map': 12})[0]['8_ball_truth'][2])       # 공 점 없는 순간이 줄지 않으면 어김
        missing = {'qid': 'x', 'answers': {k: v for k, v in good['answers'].items() if k != 'B02'}}
        self.assertIsNone(Jd.from_answers(qdoc, missing, none)[0]['8_ball_truth'][2])    # 답 안 한 질문이 있으면 정하지 않는다
        with self.assertRaises(SystemExit):
            Jd.from_answers(qdoc, {'qid': 'y', 'answers': {}}, none)

    def test_question_sampling_and_blind_order(self):
        from analysis.calib65 import verify65 as Vq
        P, B = list(range(30)), list(range(100, 110))
        p, b = Vq.sample(P, B)
        self.assertEqual((len(p), len(b)), (15, 5)); self.assertEqual((p, b), Vq.sample(P, B)); self.assertEqual(p, sorted(p))   # 20개, 비율 유지, 같은 시드면 같은 결과
        self.assertEqual(Vq.sample(P[:6], B[:8]), (P[:6], B[:8]))                        # 상한 안이면 그대로
        sides = {Vq.ga_is_a('261206_01', f'M{k:02d}') for k in range(1, 31)}
        self.assertEqual(sides, {True, False})                                           # 30순간에서 가가 양쪽 출처로 다 나온다

    def test_view_b_polygon(self):
        import numpy as np
        from analysis.calib65 import tintegrate as TI
        cam = {'pan': -1.613236, 'tilt': 0.181885, 'roll': 0.015555, 'f': 1404.35, 'C': [44.42, 33.82, 4.97]}   # btrack 0번 프레임
        v = np.array(TI.view_b(cam)); r = np.hypot(*(v - cam['C'][:2]).T)
        self.assertEqual(v.shape, (16, 2)); self.assertTrue(np.isfinite(v).all() and (r <= 150.05).all())
        self.assertLess(r[:5].max(), r[8:13].min())                                       # 화면 아래 변이 위 변보다 가깝다
        up = np.array(TI.view_b({**cam, 'tilt': -0.3}))                                   # 하늘을 보면 모든 점이 far m 지점
        self.assertTrue(np.allclose(np.hypot(*(up - cam['C'][:2]).T), 150, atol=0.1))

    def test_bridge_closed_runs(self):
        from analysis.calib65 import bbridge as Bb
        cam = lambda pan, how: {'pan': pan, 'tilt': 0.18, 'roll': 0.0, 'f': 1400.0, 'how': how}
        # 출발 20 뒤쪽: 21–23 chain(프레임마다 0.001 + 쌓이는 오차 0.0005), 24 확정. 닫힘 오차 = 0.0015 × 1400 = 2.1 px
        fr = {str(i): cam(0.001 * i, 'players') for i in range(18, 21)}
        fr.update({str(20 + k): cam(0.001 * (20 + k) + 0.0005 * k, 'chain') for k in (1, 2, 3)}); fr['24'] = cam(0.024, 'line')
        fr.update({str(i): cam(0.0, 'line') for i in range(0, 18)})
        out, st = Bb.bridge(fr, 20, set())
        self.assertEqual((st['bridged'], out['22']['how']), (3, 'bridge'))
        self.assertAlmostEqual(out['23']['pan'], 0.023 + 0.0015 - 0.75 * 0.002, places=5)     # 닫힘 오차(0.024 − 예측 0.026)의 3/4만큼 고침
        self.assertEqual(Bb.bridge(fr, 20, {22})[1]['cut'], 3)                               # 컷이 낀 구간은 그대로
        self.assertEqual(Bb.bridge(fr, 20, set(), max_close=1.0)[1]['far'], 3)               # 닫힘 오차가 크면 그대로
        self.assertEqual(Bb.bridge(fr, 20, set(), max_run=2)[1]['long'], 3)
        # 출발 앞쪽 구간은 뒤에서 앞으로 이어 붙였다: 닫는 쪽이 앞 끝
        fr2 = {**{str(i): cam(0.0, 'line') for i in range(0, 5)}, '5': cam(0.004, 'chain'), '6': cam(0.002, 'chain'), **{str(i): cam(0.0, 'players') for i in range(7, 12)}}
        o2, s2 = Bb.bridge(fr2, 10, set(), max_close=20)
        self.assertEqual(s2['bridged'], 2); self.assertLess(abs(o2['5']['pan']), abs(fr2['5']['pan']))

    def test_handover_gap(self):
        from analysis.calib65 import handover65 as Hd
        B = lambda t, x, why=None: {'k': 'p', 'via': 'B', 'bt': t, 'X': x, 'Y': 0.0, **({'why': why} if why else {})}
        AB = lambda t, ax: {'k': 'p', 'via': 'AB', 'bt': t, 'X': ax + 0.3, 'Y': 0.0, 'aX': ax, 'aY': 0.0}
        frames = [{'i': 10, 'b': 'line', 'o': [B(1, 5.0), B(2, 20.0, 'w')]}, {'i': 12, 'b': 'line', 'o': [AB(1, 6.0)]},
                  {'i': 30, 'b': 'line', 'o': [AB(2, 23.0)]}, {'i': 40, 'b': 'bridge', 'o': [B(3, 1.0)]}, {'i': 41, 'b': 'line', 'o': [AB(3, 3.0)]}]
        self.assertEqual(sorted(Hd.events(frames)), [(1.0, False), (2.0, True)])              # 추적 2는 프레임 차 20이라 세지 않는다
        self.assertIsNone(Hd.judge(Hd.summary([1.0] * 40), Hd.summary([1.0] * 5)))            # 표본 부족
        self.assertTrue(Hd.judge(Hd.summary([1.0] * 40), Hd.summary([2.0] * 40)))
        self.assertFalse(Hd.judge(Hd.summary([1.0] * 40), Hd.summary([2.0] * 30 + [9.0] * 10)))   # 90% 값 9 m > 6 m
        self.assertTrue(Hd.judge(Hd.summary([3.0] * 40), Hd.summary([3.4] * 40)))             # 옛 점 + 0.5 m 안

    def test_new_moments_keep_away_from_old(self):
        from analysis.calib65 import moments65 as N
        segs = [{'src_start': 0, 'src_end': 400, 'offset': 10}, {'src_start': 420, 'src_end': 460, 'offset': 12}]
        old = [50.0, 200.0, 440.0]
        ms = N.pick(segs, old, n=10)
        ts = [m['match_t'] for m in ms]
        self.assertEqual((len(ms), ms[0]['id'], ms[-1]['id']), (10, 'N01', 'N10'))
        self.assertTrue(all(abs(t - o) >= N.OLD_GAP for t in ts for o in old))       # 옛 순간과 5초 이상
        one = [m['match_t'] for m in ms if m['b_seg'] == 1]
        self.assertTrue(all(b - a >= N.GAP for a, b in zip(one, one[1:])))           # 같은 구간 안에서 15초 이상
        self.assertGreaterEqual(sum(m['b_seg'] == 2 for m in ms), 1)                 # 짧은 구간도 1개
        self.assertEqual(ms, N.pick(segs, old, n=10))                                      # 같은 시드면 같은 목록


if __name__ == '__main__':
    unittest.main()
