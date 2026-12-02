"""#34 등번호 판독 규칙 2판(analysis/player_id.py read_valid·vote_v2) 단위 시험. 영상·opencv 없이 돈다."""
import unittest

from analysis import player_id as P


def rd(text, f=0, pmin=0.9, key='0:1'):
    return {'key': key, 'f': f, 'bb': [0, 0, 10, 10], 'text': text, 'pmin': pmin}


class ReadValidTests(unittest.TestCase):
    def test_two_digit_threshold(self):
        self.assertTrue(P.read_valid(rd('24', pmin=0.5), False))
        self.assertFalse(P.read_valid(rd('24', pmin=0.49), False))

    def test_single_digit_threshold(self):
        self.assertTrue(P.read_valid(rd('7', pmin=0.6), False))
        self.assertFalse(P.read_valid(rd('7', pmin=0.59), False))

    def test_one_needs_high_prob_and_stroke_filter(self):
        self.assertFalse(P.read_valid(rd('1', pmin=0.95), False))   # 줄무늬 거르기 실패
        self.assertFalse(P.read_valid(rd('1', pmin=0.79), True))
        self.assertTrue(P.read_valid(rd('1', pmin=0.8), True))

    def test_non_digits_rejected(self):
        for t in ('', 'A', '1A', '123'):
            self.assertFalse(P.read_valid(rd(t), True), t)


class VoteV2Tests(unittest.TestCase):
    def test_none_and_single(self):
        self.assertEqual(P.vote_v2([])['status'], 'none')
        self.assertEqual(P.vote_v2([rd('24')]), {'status': 'unconfirmed_single', 'valid': 1, 'top': 24})

    def test_two_digit_first_beats_partial_digits(self):
        v = P.vote_v2([rd('28', 0), rd('28', 5), rd('2', 9), rd('8', 12)])
        self.assertEqual((v['status'], v['number'], v['rule']), ('estimated', 28, 'two_digit_first'))
        self.assertEqual(v['conf'], 1.0)   # 2·8은 28의 일부라 분모에서 뺀다

    def test_two_digit_needs_two_reads_and_half(self):
        self.assertNotEqual(P.vote_v2([rd('28', 0), rd('26', 5)])['status'], 'estimated')
        v = P.vote_v2([rd('28', 0), rd('28', 5), rd('26', 9)])
        self.assertEqual((v['number'], v['conf']), (28, 0.67))

    def test_conflict(self):
        self.assertEqual(P.vote_v2([rd('7', 0), rd('6', 5), rd('5', 9)])['status'], 'unconfirmed_conflict')

    def test_one_needs_three_reads_over_one_second(self):
        weak = [rd('1', 0), rd('1', 10), rd('1', 20)]
        self.assertEqual(P.vote_v2(weak)['status'], 'unconfirmed_one_weak')
        ok = [rd('1', 0), rd('1', 10), rd('1', 25)]
        self.assertEqual((P.vote_v2(ok)['status'], P.vote_v2(ok)['number']), ('estimated', 1))

    def test_single_digit_majority(self):
        v = P.vote_v2([rd('6', 0), rd('6', 5), rd('6', 9)])
        self.assertEqual((v['status'], v['number'], v['rule']), ('estimated', 6, 'majority'))


if __name__ == '__main__':
    unittest.main()
