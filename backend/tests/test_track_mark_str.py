"""mark_str turns log-scale values back into printed marks."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import track_postseason as tp  # noqa: E402


class MarkStr(unittest.TestCase):
    def test_whole_feet_do_not_print_twelve_inches(self):
        p = -math.log(84 - 1e-9)
        self.assertEqual(tp.mark_str(p, 'Pole Vault'), '7-00.00')

    def test_whole_minutes_do_not_print_sixty_seconds(self):
        p = math.log(120 - 1e-9)
        self.assertEqual(tp.mark_str(p, '800 Meter Run'), '2:00.00')

    def test_round_trip(self):
        for mark, ev in (('4-06.00', 'High Jump'), ('2:56.42', '800 Meter Run'), ('7.19', '55 Meter Dash'),
                         ('14:24.00', '2 Mile Run'), ('31-01.25', 'Shot Put')):
            self.assertEqual(tp.mark_str(tp.perf(mark, ev), ev), mark)


if __name__ == '__main__':
    unittest.main()
