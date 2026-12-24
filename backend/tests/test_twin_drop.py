"""Meets posted twice: a dropped copy keeps only the races no kept twin holds.

Run:  python3 backend/tests/test_twin_drop.py
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.scraper_v2 import twin_drop_rule, xc_copy_by_row  # noqa: E402


def _p(meet, event, season='Outdoor'):
    return dict(year=2009, season=season, meet_name=meet, event=event)


def _rows(*keys):
    return set(keys)


def test_sheet_keeps_races_its_milesplit_copy_left_out():
    sheet, ms = (2009, 'Outdoor', 'sheet'), (2009, 'Outdoor', 'ms')
    shared = _rows('a', 'b', 'c', 'd')
    by_season = {(2009, 'Outdoor'): [(sheet, shared | {'rw'}), (ms, shared)]}
    collector = {'T': [_p('sheet', 'Girls 100'), _p('sheet', 'Girls Race Walk'), _p('ms', 'Girls 100')]}
    dropped = twin_drop_rule({sheet}, {sheet: {ms}}, by_season, collector)
    assert dropped(_p('sheet', 'Girls 100'))
    assert not dropped(_p('sheet', 'Girls Race Walk'))
    assert not dropped(_p('ms', 'Girls 100'))


def test_combined_copy_checks_every_twin():
    # one combined file posted beside a boys sheet and a girls sheet; paired only with the boys
    comb, boys, girls = ((2005, 'Outdoor', n) for n in ('comb', 'boys', 'girls'))
    b, g = _rows('b1', 'b2', 'b3'), _rows('g1', 'g2', 'g3')
    by_season = {(2005, 'Outdoor'): [(comb, b | g), (boys, b), (girls, g)]}
    p = lambda m, e: dict(year=2005, season='Outdoor', meet_name=m, event=e)  # noqa: E731
    collector = {'T': [p('boys', 'Boys 300H'), p('girls', 'Girls 300H'), p('comb', 'Girls 300H')]}
    dropped = twin_drop_rule({comb}, {comb: {boys}}, by_season, collector)
    assert dropped(p('comb', 'Girls 300H'))
    assert dropped(p('comb', 'Boys 300H'))


def test_xc_drops_whole():
    a, b = (2009, 'XC', 'a'), (2009, 'XC', 'b')
    by_season = {(2009, 'XC'): [(a, _rows(1, 2, 3)), (b, _rows(1, 2, 3))]}
    collector = {'T': [_p('b', 'Girls 5K', 'XC')]}
    dropped = twin_drop_rule({a}, {a: {b}}, by_season, collector)
    assert dropped(_p('a', 'Girls Section 2', 'XC'))


def test_dropped_without_twin_goes_whole():
    a = (2009, 'Outdoor', 'a')
    dropped = twin_drop_rule({a}, {}, {(2009, 'Outdoor'): [(a, _rows(1))]}, {})
    assert dropped(_p('a', 'Girls 100'))


def test_a_sub5_xc_sheet_is_never_dropped_whole_for_a_milesplit_copy_of_that_day():
    sheet, ms, other = (2011, 'XC', 'sanfordboys_sept23'), (2011, 'XC', 'ms-smaa-sanford-2011'), (2011, 'XC', 'repost')
    days = {sheet: Counter({'2011-09-23': 61}), ms: Counter({'2011-09-23': 92}), other: Counter({'2011-09-23': 61})}
    assert xc_copy_by_row(sheet, ms, days) and xc_copy_by_row(ms, sheet, days)
    assert not xc_copy_by_row(sheet, other, days)                      # two sub5 posts: the larger one stays
    days[ms] = Counter({'2011-09-24': 92})
    assert not xc_copy_by_row(sheet, ms, days)                         # the row pass only looks within one day
    track = [(2011, 'Outdoor', k[2]) for k in (sheet, ms)]
    assert not xc_copy_by_row(*track, {k: Counter({'2011-05-01': 9}) for k in track})


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
