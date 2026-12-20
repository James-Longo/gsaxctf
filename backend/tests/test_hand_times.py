"""Hand times keep their printed 'h' through the column parser (made-up names).

Run:  python3 -m pytest -q backend/tests/test_hand_times.py

Bug: Hy-Tek text pages ("caribou_may11.htm") print hand times as "11:15.9h";
the column parser cleaned every non-digit off a mark and dropped the 'h', so
the site treated a hand time as fully automatic.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'backend'))

from backend.parser import Sub5ColumnParser  # noqa: E402

HAND = """\
                        Sample High School - 5/11/2010
                                  Results

Event 1  Girls 4x800 Meter Relay
=======================================================================
    School                                               Finals  Points
=======================================================================
  1 Alpha High School  'A'                             11:15.9h     8
     1) Mary Sample                     2) Jane Example
     3) Ann Fake                        4) Kay Pretend
  2 Beta High School  'A'                              11:45.8h     6
     1) Pat Sample                      2) Lee Example
     3) Jo Fake                         4) Di Pretend

Event 2  Girls 100 Meter Hurdles
==========================================================================
    Name                    Year School                  Finals  H# Points
==========================================================================
  1 Sara Sample                  Alpha                    18.6h   1    8
  2 Kate Example                 Beta                     18.7h   1    6
  3 Pam Fake                     Alpha                    19.90   1    4

Event 3  Boys Long Jump
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Tom Sample                   Alpha                 17-04.50     8
  2 Lou Example                  Beta                  17-01.50     6
"""


def _results():
    res = Sub5ColumnParser('hand.htm', text=HAND).parse()
    by = {}
    for ev in res['events']:
        by[ev['event']] = [r['result'] for r in ev['results']]
    return by


def test_hand_time_h_kept_digits_unchanged():
    by = _results()
    relay = next(v for k, v in by.items() if '4x800' in k)
    hurdles = next(v for k, v in by.items() if 'Hurdles' in k)
    jump = next(v for k, v in by.items() if 'Long Jump' in k)
    assert relay == ['11:15.9h', '11:45.8h']
    assert hurdles == ['18.6h', '18.7h', '19.90']
    assert jump == ['17-04.50', '17-01.50']


if __name__ == "__main__":
    test_hand_time_h_kept_digits_unchanged()
    print("PASS test_hand_time_h_kept_digits_unchanged")
