"""File-stem level: 'ms' inside a stem means middle school, not the end of 'teams' or 'rams'.

Run:  python3 backend/tests/test_meet_level.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.school_catalog import meet_level  # noqa: E402


def test_teams_is_not_middle_school():
    """2007 Bowdoin College High School Relays (bowdoinboysteams): seniors filed to middle schools."""
    assert meet_level('bowdoinboysteams') is None
    assert meet_level('smaarams') is None


def test_ms_stems_still_middle_school():
    for s in ('conymsboys_oct6', 'bucksportms_may16-1', 'RBMS', 'pcms_may11', 'freeportmsboysteams_sept29',
              'scarboroughmsinvite'):
        assert meet_level(s) == 'ms', s


def test_middle_schoolers_leave_the_high_school_by_the_meets_company():
    """Almquist 2007: 21 middle schools and 'Calvary Chapel'; the sheet never says what level it is."""
    from backend import build_school_catalog as b
    schools, _ = b.seed_entries()

    def run(ids, raw='Calvary Chapel', sid='me-hs-calvary-chapel', hs_grades=0):
        gs = {}
        for i in ids + [sid]:
            g = gs[i] = b.Group('2007/Outdoor/x', raw if i == sid else i, 2007, 'Outdoor')
            g.decision, g.method, g.weak = i, 'exact', False
        gs[sid].hs_grades = hs_grades
        b.ms_race_twins(gs, schools)
        return gs[sid].decision
    ms = ['me-ms-harrison', 'me-ms-loranger']
    assert run(ms) == 'me-ms-calvary-chapel'
    assert run(ms, 'Fryeburg Academy', 'me-hs-fryeburg') == 'me-ms-molly-ockett'
    assert run(ms, hs_grades=2) == 'me-hs-calvary-chapel'
    assert run(ms + ['me-hs-bangor']) == 'me-hs-calvary-chapel'   # as many high schools: not a middle-school meet


def test_store_folder_of_a_new_school_finds_its_catalog_id():
    from backend import school_catalog as sc
    for n in ('Washburn_District_School_middle_grades', 'Washburn District School middle grades'):
        assert sc.id_for_store_name(n) == 'me-ms-washburn', n
    assert sc.id_for_store_name('SomersworthNH') is None


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
