import unittest
from scripts.ordercheck import visual_lines, reduced, check_line


class OrderTests(unittest.TestCase):
    def test_paragraph_context_survives_line_wrap(self):
        self.assertEqual(visual_lines(['نص ABC','123-45 نهاية']), ['ABC صن','ةياهن 123-45'])

    def test_wrong_digits_are_rejected(self):
        line={'text':'نص 123','glyphs':[{'text':c,'x0':i} for i,c in enumerate('123 صن')]}
        self.assertTrue(check_line('نص 123',line))
        self.assertFalse(check_line('نص 321',line))

    def test_reduction_keeps_letter_and_digit_distinctions(self):
        self.assertNotEqual(reduced('على 12'),reduced('علي 21'))


if __name__=='__main__': unittest.main()
