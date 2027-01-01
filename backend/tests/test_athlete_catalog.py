"""Athlete catalog: how a surname-only or initial name joins a runner.

Run:  python3 backend/tests/test_athlete_catalog.py      (or pytest, if installed)

Rows are synthetic store rows (no store needed). Each test names the
failure it pins down.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import athlete_catalog as ac  # noqa: E402

UNIT = 'me-ms-marshwood'


def _row(name, year, meet, mark, sid=None, event='Boys 2 Mile Run CC', unit=UNIT, team='Marshwood Middle School'):
    sid = sid or (name.lower().replace(' ', '-') + '-' + unit)
    return (team.replace(' ', '_'), team, unit, year, 'XC', ac.academic_year(year, 'XC'),
            name, sid, event, mark, None, meet, f'{year}-10-01')


def _runners(rows):
    ents, _ = ac.build_entities(rows)
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), {})
    groups, _ = ac.link_across_schools(groups, ents)
    return [sorted(ents[k]['name'] for k in g) for g in groups]


def _together(groups, a, b):
    return any(a in g and b in g for g in groups)


def test_surname_joins_the_runner_named_a_season_away():
    # Saco MS meet 2009 prints surnames only; Jack Letellier's full name is
    # printed only in 2010 (and 2008 by another runner of another name)
    rows = [_row('Letellier', 2009, 'Saco MS Meet', '8:18'),
            _row('Jack Letellier', 2010, 'York County MS', '8:30'),
            _row('Jack Letellier', 2010, 'Wells MS Meet', '8:25')]
    assert _together(_runners(rows), 'Letellier', 'Jack Letellier')


def test_surname_twice_in_one_race_is_two_runners():
    # two Gibsons at 9:51 and 10:55 in one race: neither is Curtis alone
    rows = [_row('Gibson', 2009, 'Saco MS Meet', '9:51', sid='gibson'),
            _row('Gibson', 2009, 'Saco MS Meet', '10:55', sid='gibson'),
            _row('Curtis Gibson', 2009, 'York County MS', '9:58')]
    assert not _together(_runners(rows), 'Gibson', 'Curtis Gibson')


def test_surname_never_bridges_two_brothers():
    # "Zuke" in 2008 is Joe's season; a "Zuke" a season from Wyatt's must not
    # make Joe and Wyatt one runner
    rows = [_row('Zuke', 2008, 'TA MS Meet', '11:40', sid='zuke--2008-xc'),
            _row('Joe Zuke', 2008, 'York County MS', '11:30'),
            _row('Zuke', 2011, 'TA MS Meet', '12:10', sid='zuke--2011-xc'),
            _row('Wyatt Zuke', 2012, 'York County MS', '12:00')]
    assert not _together(_runners(rows), 'Joe Zuke', 'Wyatt Zuke')


def _meets(name, meets, mark):
    return [_row(name, 2009, m, mark, event=f'Boys {len(name)} Mile Run CC') for m in meets]


def test_two_names_side_by_side_in_two_meets_are_two_runners():
    # Windham's Marie and Melanie Delcourt entered different events at the same meets; a misprint
    # between the two names must not make them one runner
    rows = (_meets('Marie Delcourt', ['A', 'B', 'C'], '11:40') + _meets('Melanie Delcourt', ['A', 'B', 'D'], '12:40')
            + _meets('Marnie Delcourt', ['E'], '11:50') + _meets('Melnie Delcourt', ['F'], '12:30')
            + _meets('Melaie Delcourt', ['G'], '12:20') + _meets('Merie Delcourt', ['H'], '12:10'))
    assert not _together(_runners(rows), 'Marie Delcourt', 'Melanie Delcourt')


def test_middle_initials_side_by_side_are_two_runners():
    rows = _meets('Kevin A Smith', ['A', 'B'], '11:40') + _meets('Kevin J Smith', ['A', 'B'], '12:40')
    for r in range(2, 4):       # (their own events)
        rows[r] = rows[r][:8] + ('Boys 5K Run CC',) + rows[r][9:]
    assert not _together(_runners(rows), 'Kevin A Smith', 'Kevin J Smith')


def test_nickname_and_full_name_on_one_team_are_one_runner_unless_they_race():
    rows = [_row('Kaitlin Libby', 2009, 'A', '11:40', event='Girls 2 Mile Run CC'),
            _row('Katie Libby', 2009, 'B', '11:45', event='Girls 2 Mile Run CC')]
    assert _together(_runners(rows), 'Kaitlin Libby', 'Katie Libby')
    rows.append(_row('Kaitlin Libby', 2009, 'B', '11:50', event='Girls 2 Mile Run CC'))
    assert not _together(_runners(rows), 'Kaitlin Libby', 'Katie Libby')


def test_one_shared_meet_does_not_split_a_misprinted_name():
    rows = (_meets('Kelly Tynan', ['A', 'B', 'C'], '11:40')
            + [_row('Kelly Tanan', 2009, 'D', '11:45', event='Boys 1 Mile Run CC'),
               _row('Kelly Tyran', 2009, 'D', '11:50', event='Boys 2 Mile Run CC')])
    assert _together(_runners(rows), 'Kelly Tanan', 'Kelly Tyran')


def test_surname_after_the_runner_graduated_is_not_her():
    # Thornton 2010: 'Lessard' raced the fall after Lauren Lessard (class of 2010) graduated
    hs = dict(unit='me-hs-thornton', team='Thornton Academy', event='Girls 5K Cross Country')
    lauren = [r[:10] + (12,) + r[11:] for r in [_row('Lauren Lessard', 2009, 'SMAA', '21:10', **hs),
                                                _row('Lauren Lessard', 2009, 'Festival', '21:00', **hs)]]
    renee = [r[:10] + (9,) + r[11:] for r in [_row('Renee Lessard', 2010, 'SMAA', '23:10', **hs),
                                               _row('Renee Lessard', 2011, 'SMAA', '22:50', **hs)]]
    # (the store files a short name per season: one id each)
    rows = lauren + renee + [_row('Lessard', 2008, 'Thornton Invite', '21:30', sid='lessard--2008-xc', **hs),
                             _row('Lessard', 2010, 'Thornton Invite', '23:00', sid='lessard--2010-xc', **hs)]
    groups = _runners(rows)
    assert not _together(groups, 'Lauren Lessard', 'Renee Lessard')
    assert not any('Lauren Lessard' in g and len([n for n in g if n == 'Lessard']) > 1 for g in groups)
    # ... nor does the later 'Lessard' reach Lauren through the earlier one when no Renee is named
    groups = _runners(lauren + rows[-2:])
    assert not any('Lauren Lessard' in g and len([n for n in g if n == 'Lessard']) > 1 for g in groups)
    assert _together(groups, 'Lauren Lessard', 'Lessard')


def test_high_school_surname_before_the_runners_freshman_year_is_not_her():
    # Thornton: a 'Clark' raced the year before Kira Clark was a freshman; the 'Clark' of the year after may be Kira
    hs = dict(unit='me-hs-thornton', team='Thornton Academy', event='Girls 5K Cross Country')
    kira = [r[:10] + (9,) + r[11:] for r in [_row('Kira Clark', 2004, 'SMAA', '21:10', **hs), _row('Kira Clark', 2004, 'Festival', '21:00', **hs)]]
    assert not _together(_runners(kira + [_row('Clark', 2003, 'Thornton Invite', '21:30', sid='clark--2003-xc', **hs)]), 'Kira Clark', 'Clark')
    assert _together(_runners(kira + [_row('Clark', 2005, 'Thornton Invite', '21:05', sid='clark--2005-xc', **hs)]), 'Kira Clark', 'Clark')
    # nor by way of the 'Clark' of Kira's own season
    both = [_row('Clark', 2003, 'Thornton Invite', '21:30', sid='clark--2003-xc', **hs), _row('Clark', 2004, 'Thornton Invite', '21:05', sid='clark--2004-xc', **hs)]
    got = _runners(kira + both)
    assert len(got) == 2, got


def test_a_two_word_surname_alone_never_joins_two_sisters():
    # Erskine: Melissa St Amand 2003-04, Jessica 2005-06, a bare 'St. Amand' in 2004
    hs = dict(unit='me-hs-erskine', team='Erskine Academy', event='Girls 5K Cross Country')
    rows = [_row('Melissa St Amand', y, f'KVAC {y}', '21:10', **hs) for y in (2003, 2004)] + \
           [_row('Jessica St Amand', y, f'KVAC {y}', '21:40', **hs) for y in (2005, 2006)] + [_row('St. Amand', 2004, 'Cony', '21:05', **hs)]
    got = _runners(rows)
    assert _together(got, 'Melissa St Amand', 'St. Amand')
    assert not _together(got, 'Melissa St Amand', 'Jessica St Amand')


def test_two_schools_starting_one_year_join_in_either_order():
    # Riggs Peterson: Woodland XC in the fall of 2021, Union 122 from the spring of 2022 on
    w = dict(unit='me-ms-woodland', team='Woodland Elementary School')
    u = dict(unit='me-ms-union-122', team='Union 122 combined middleschool team')
    a = [_row('Riggs Peterson', 2021, 'ALMS 1', '13:10', **w)]
    b = [_row('Riggs Peterson', 2022, 'ALMS 1', '12:40', **u), _row('Riggs Peterson', 2023, 'ALMS 1', '12:20', **u)]
    b[0] = b[0][:4] + ('Outdoor', 2022) + b[0][6:8] + ('Boys 1600 Meter Run', '5:40') + b[0][10:]
    keep, ac.FEEDER_MIN = ac.FEEDER_MIN, 1     # (the real route has a dozen runners)
    try:
        for rows in (a + b, b + a):
            assert len(_runners(rows)) == 1
    finally:
        ac.FEEDER_MIN = keep

def test_typo_inside_a_hyphenated_surname():
    # first and last words agree, the middle word differs by one letter
    rows = [_row('Arianna Stilles-Martin', 2021, 'PVC Meet', '22:15'),
            _row('Arianna Stiles-Martin', 2022, 'Class C North', '22:35')]
    assert _together(_runners(rows), 'Arianna Stilles-Martin', 'Arianna Stiles-Martin')


def test_exhibition_x_is_not_an_initial():
    # MileSplit prints exhibition runners "X McGrath"
    rows = [_row('X McGrath', 2011, 'Kennebunk Meet', '18:40'),
            _row('Sean McGrath', 2011, 'York County MS', '18:20')]
    assert _together(_runners(rows), 'X McGrath', 'Sean McGrath')


def test_middle_school_to_its_high_school():
    # Bay School (Blue Hill) runners go on to George Stevens Academy (Blue Hill)
    g = 'Girls 5K Run CC'
    rows = [_row('Bella Cimeno', 2011, 'Coastal MS', '13:10', event=g, unit='me-ms-bay-school', team='Bay School'),
            _row('Bella Cimeno', 2012, 'Coastal MS', '12:55', event=g, unit='me-ms-bay-school', team='Bay School'),
            _row('Bella Cimeno', 2013, 'PVC Champs', '21:40', event=g, unit='me-hs-gsa', team='George Stevens Academy'),
            _row('Bella Cimeno', 2014, 'PVC Champs', '21:02', event=g, unit='me-hs-gsa', team='George Stevens Academy')]
    assert _together(_runners(rows), 'Bella Cimeno', 'Bella Cimeno') and len(_runners(rows)) == 1


def test_a_ruled_transfer_there_and_back_is_one_runner_and_keeps_the_middle_school():
    # Shauna Lynch: Ellsworth but for one spring at GSA; two pages until a reviewer rules them one
    g, t = 'Girls 5K Run CC', 'Girls 1600 Meter Run'
    e, s = dict(unit='me-hs-ellsworth', team='Ellsworth High School'), dict(unit='me-hs-gsa', team='George Stevens Academy')
    rows = [_row('Shauna Lynch', 2005, 'PVC Champs', '20:18', event=g, **e), _row('Shauna Lynch', 2006, 'MDI Meet', '5:37', event=t, **s),
            _row('Shauna Lynch', 2006, 'PVC Champs', '20:02', event=g, **e)]
    middle = [_row('Shauna Lynch', 2002, 'Coastal MS', '13:02', event=g, unit='me-ms-ellsworth', team='Ellsworth Middle School')]
    pk = ac.pair_key('me-hs-ellsworth|Girls|Shauna Lynch', 'me-hs-gsa|Girls|Shauna Lynch')

    def runners(rows, said=None):
        ents, _ = ac.build_entities(rows)
        dec = ac.fold_decisions({pk: dict(decision=said)}) if said else {}
        groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), dec)
        return len(ac.link_schools(groups, ents, rows, dec)[0])
    assert runners(rows) == 2 and runners(rows, 'different') == 2 and runners(rows, 'same') == 1
    assert runners(rows + middle, 'same') == 1       # (Ellsworth's middle school and high school: one town)


def _moves(rows, dec=None, fill=400):
    # (other runners of other names, so events have a scale and names a rarity)
    import random
    from backend import transfers
    # (and three more Shaunas: a rare name, not one that settles a pair by itself)
    rows, rnd = list(rows), random.Random(1)
    for i in range(fill):
        name = ' '.join(''.join(rnd.choice('bcdfgklmnprstvw') + rnd.choice('aeiou') for _ in range(4)).title() for _ in range(2))
        name = f'Shauna {name.split()[1]}' if i < 3 else name
        for ev, mid in (('Girls 1600 Meter Run', 380), ('Girls 800 Meter Run', 165), ('Girls Shot Put', None)):
            m = f'{mid + i % 90}.{i % 10}' if mid else f'{18 + i % 14}-0{i % 10}.00'
            rows.append(_row(name, 2006, f'Filler {i}', m,
                             event=ev, unit='me-hs-york', team='York High School'))
    dec = ac.fold_decisions(dec or {})
    ents, _ = ac.build_entities(rows)
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), dec)
    moved, waiting, doubles = transfers.find(groups, ents, rows, dec)
    assert len(transfers.merge(groups, moved)) >= len(groups) - len(moved)      # (three schools: three pairs)
    return [[o['name'] for o in L] for L in ([m[2] for m in moved], waiting, doubles)]


def _spring(name, year, unit, *marks, grade=None):
    out = []
    for n, (ev, m) in enumerate(marks):
        r = _row(name, year, f'{unit} meet {n}', m, event='Girls ' + ev, unit=unit, team=unit)
        out.append(r[:4] + ('Outdoor', ac.academic_year(year, 'Outdoor')) + r[6:10] + (grade,) + r[11:])
    return out


def test_a_lone_change_of_high_school_is_joined_by_events_and_marks():
    who, a, b = 'Shauna Lynchfield', 'me-hs-ellsworth', 'me-hs-gsa'
    runs = (('1600 Meter Run', '5:28.4'), ('800 Meter Run', '2:33.3'))
    there = _spring(who, 2005, a, *runs) + _spring(who, 2007, a, *runs)
    one = there + _spring(who, 2006, b, ('1600 Meter Run', '5:29.0'), ('800 Meter Run', '2:32.0'))
    assert _moves(one) == [['shauna lynchfield'], [], []]
    # a reviewer's 'different' keeps them apart, and off the list
    pk = ac.pair_key(f'{a}|Girls|{who}', f'{b}|Girls|{who}')
    assert _moves(one, {pk: dict(decision='different')}) == [[], [], []]
    # a thrower of the same name is not her: a reviewer sees the pair
    assert _moves(there + _spring(who, 2006, b, ('Shot Put', '20-01.00'))) == [[], ['shauna lynchfield'], []]
    # the state meet's file has one name every year: an event at it for each school is two races
    again = [r[:11] + ('classagirls',) + r[12:] for r in one]
    assert _moves(again)[0] == ['shauna lynchfield']
    # both schools in one season: never joined, listed as a doubtful school
    assert _moves(one + _spring(who, 2006, a, *runs[:1]))[0] == []
    # three schools' worth of the name: a reviewer decides
    assert _moves(one + _spring(who, 2008, 'me-hs-orono', *runs))[0] == []


def test_schools_that_share_runners_need_no_event_in_common():
    # Maine Coast Waldorf in one season, NYA in the next: the events say nothing, the other runners do
    a, b = 'me-hs-maine-coast-waldorf', 'me-hs-nya'
    def runner(name):
        return (_spring(name, 2005, a, ('1600 Meter Run', '5:40.0'), grade=10) + _spring(name, 2006, b, ('Shot Put', '22-00.00'), grade=11))
    others = [r for n in ('Tavira Quellen', 'Brisa Underhay', 'Oona Vexford') for r in runner(n)]
    assert _moves(runner('Shauna Lynchfield'))[:2] == [[], ['shauna lynchfield']]
    got = _moves(runner('Shauna Lynchfield') + others)
    assert len(got[0]) == 4 and got[1] == [], got
    # a ruling that joins one of the others leaves the rest joined
    got = _moves(runner('Shauna Lynchfield') + others, {ac.pair_key(f'{a}|Girls|Oona Vexford', f'{b}|Girls|Oona Vexford'): dict(decision='same')})
    assert sorted(got[0]) == ['brisa underhay', 'shauna lynchfield', 'tavira quellen'] and got[1] == [], got


def test_a_very_rare_name_is_one_athlete_unless_the_class_says_no():
    def pair(g1, g2):
        return _moves(_spring('Oona Vexford', 2005, 'me-hs-ellsworth', ('800 Meter Run', '2:40.0'), grade=g1)
                      + _spring('Oona Vexford', 2006, 'me-hs-gsa', ('Shot Put', '22-00.00'), grade=g2))
    assert pair(None, None) == [['oona vexford'], [], []] and pair(10, None) == pair(None, 11) == pair(10, 11) == pair(None, None)
    # three schools one after the other, and not when one of them has another class
    def three(grade):
        return _moves(_spring('Oona Vexford', 2005, 'me-hs-ellsworth', ('800 Meter Run', '2:40.0'), grade=10)
                      + _spring('Oona Vexford', 2006, 'me-hs-gsa', ('Shot Put', '22-00.00'))
                      + _spring('Oona Vexford', 2007, 'me-hs-orono', ('Shot Put', '23-00.00'), grade=grade), fill=1500)[0]
    assert len(three(12)) == 3 and three(9) == []
    # graduated before the other school's season, or in eighth grade then: a reviewer sees the pair
    assert pair(12, None) == pair(None, 9) == [[], ['oona vexford'], []]
    assert pair(10, 9)[0] == []


def test_printed_classes_settle_a_change_of_high_school():
    # one race at the new school is too little for the marks alone; one printed class settles a rare name
    who, a, b = 'Shauna Lynchfield', 'me-hs-ellsworth', 'me-hs-gsa'
    def pair(g1, g2):
        return _moves(_spring(who, 2005, a, ('800 Meter Run', '2:40.0'), ('Shot Put', '22-00.00'), grade=g1)
                      + _spring(who, 2006, b, ('800 Meter Run', '2:31.0'), grade=g2))
    assert pair(None, None) == [[], ['shauna lynchfield'], []]
    assert pair(10, 11) == [['shauna lynchfield'], [], []]
    assert pair(10, 9)[0] == [] and pair(9, 12) == [[], [], []]


def _shared(rows, dec=None):
    from backend import transfers
    dec = ac.fold_decisions(dec or {})
    ents, _ = ac.build_entities(rows)
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), dec)
    return len(transfers.merge(groups, transfers.at_home(groups, ents, rows, dec)))


def test_a_team_two_schools_share_is_not_a_change_of_school():
    who, coop, home = 'Oona Vexford', 'coop-limestone-mssm', 'me-hs-mssm'
    run, put = ('800 Meter Run', '2:40.0'), ('Shot Put', '22-00.00')
    there = _spring(who, 2005, coop, run)
    assert _shared(there + _spring(who, 2006, home, put)) == 1
    # one season on both pages is still one runner
    assert _shared(there + _spring(who, 2005, home, put)) == 1
    # another school, another class, a graduate, a ruling: apart
    assert _shared(there + _spring(who, 2006, 'me-hs-orono', put)) == 2
    assert _shared(_spring(who, 2005, coop, run, grade=12) + _spring(who, 2006, home, put, grade=9)) == 2
    assert _shared(_spring(who, 2005, coop, run, grade=12) + _spring(who, 2006, home, put)) == 2
    pk = ac.pair_key(f'{coop}|Girls|{who}', f'{home}|Girls|{who}')
    assert _shared(there + _spring(who, 2006, home, put), {pk: dict(decision='different')}) == 2
    # a ruled move from a third school to the shared team: the page at its own school still joins
    pk = ac.pair_key(f'{coop}|Girls|{who}', f'me-hs-orono|Girls|{who}')
    assert _shared(_spring(who, 2004, 'me-hs-orono', put) + there + _spring(who, 2006, home, put), {pk: dict(decision='same')}) == 1
    # the name at both of its schools: not settled here
    assert _shared(there + _spring(who, 2006, home, put) + _spring(who, 2007, 'me-hs-limestone', put)) == 3
    # two shared teams of one school, and the school
    assert _shared(_spring(who, 2005, 'coop-houlton-ghca', run) + _spring(who, 2005, 'coop-houlton-hodgdon', put)
                   + _spring(who, 2006, 'me-hs-houlton', put)) == 1


def test_one_name_at_two_schools_at_once_is_two_runners():
    g = 'Girls 5K Run CC'
    rows = [_row('Emma Smith', 2012, 'Coastal MS', '13:10', event=g, unit='me-ms-bay-school', team='Bay School'),
            _row('Emma Smith', 2012, 'PVC Meet', '21:40', event=g, unit='me-hs-gsa', team='George Stevens Academy')]
    assert len(_runners(rows)) == 2


def test_three_schools_two_spellings_one_runner():
    # Arianna Stiles-Martin: Bay School XC (fall 2018), Blue Hill track the same school year and
    # XC after it as 'Ariana', then George Stevens Academy
    g, t = 'Girls 5K Run CC', 'Girls 800 Meter Run'
    rows = [_row('Arianna Stiles-Martin', 2018, 'Coastal MS', '13:40', event=g, unit='me-ms-bay-school', team='Bay School'),
            _row('Ariana Stiles-Martin', 2019, 'Blue Hill Meet', '2:40', event=t, unit='me-ms-blue-hill',
                 team='Blue Hill Consolidated School'),
            _row('Arianna Stiles-Martin', 2019, 'Coastal MS', '13:05', event=g, unit='me-ms-blue-hill',
                 team='Blue Hill Consolidated School'),
            _row('Arianna Stiles-Martin', 2021, 'PVC Champs', '22:15', event=g, unit='me-hs-gsa', team='George Stevens Academy')]
    assert len(_runners(rows)) == 1


def test_unsupported_move_cuts_the_chain_not_the_town_link():
    # an Owen Bean at a South Portland middle school (2014 track) does not stop the Hall-Dale MS
    # Owen Bean (2015 XC) from joining the Hall-Dale HS Owen Bean (2017-19): same town
    g = 'Boys 5K Run CC'
    rows = [_row('Owen Bean', 2014, 'SMAA MS', '2:40', event='Boys 800 Meter Run', unit='me-ms-memorial-sp',
                 team='Memorial Middle School'),
            _row('Owen Bean', 2015, 'CAL MS', '10:51', event='Boys 3K Run CC', unit='me-ms-hall-dale', team='HallDale Middle School'),
            _row('Owen Bean', 2017, 'MVC', '20:17', event=g, unit='me-hs-hall-dale', team='HallDale High School'),
            _row('Owen Bean', 2018, 'MVC', '19:50', event=g, unit='me-hs-hall-dale', team='HallDale High School')]
    assert len(_runners(rows)) == 2


def test_surname_twice_in_one_race_joins_no_runner():
    # cape10_5 2007: 'Swiatek' 19:27 (Michaela) and 'Swiatek' 23:25 (another York girl) in one race;
    # the surname entry is two girls, so it joins neither Swiatek
    g = 'Girls 3.0 Mile Run CC'
    rows = [_row('Swiatek', 2007, 'Cape Meet', '19:27', sid='swiatek', event=g, unit='me-hs-york', team='York High School'),
            _row('Swiatek', 2007, 'Cape Meet', '23:25', sid='swiatek', event=g, unit='me-hs-york', team='York High School'),
            _row('Michaela Swiatek', 2007, 'WMC Meet', '19:40', event=g, unit='me-hs-york', team='York High School'),
            _row('Michaela Swiatek', 2008, 'WMC Meet', '19:10', event=g, unit='me-hs-york', team='York High School')]
    assert not _together(_runners(rows), 'Swiatek', 'Michaela Swiatek')



def test_display_name_keeps_a_surname_that_is_also_a_first_name_last():
    # 'Sylvia Rayn' (one row) beat 'Sylvia Ryan' (28), and 'Mitchell Dulcie' beat 'Dulcie Mitchell',
    # because Ryan and Mitchell are common first names
    from backend.athlete_catalog import display_name
    share = {'sylvia': (1.0, 90), 'ryan': (0.3, 400), 'rayn': (0.0, 1), 'dulcie': (1.0, 3), 'mitchell': (0.2, 300),
             'caleb': (0.98, 500), 'pelletier': (0.01, 300), 'spencer': (0.6, 200), 'drew': (0.7, 200), 'specer': (1.0, 1),
             'jenson': (0.4, 30), 'niejadlik': (0.6, 5), 'callahan': (0.3, 80), 'bryer': (0.5, 50), 'breyer': (1.0, 1)}
    assert display_name({'Sylvia Ryan': 28, 'Sylvia Rayn': 1}, share) == 'Sylvia Ryan'
    assert display_name({'Mitchell Dulcie': 6, 'Dulcie Mitchell': 4}, share) == 'Dulcie Mitchell'
    assert display_name({'Pelletier Caleb': 9, 'Caleb Pelletier': 2}, share) == 'Caleb Pelletier'
    # a misprint does not win on word order: 'Specer Drew', 'Callahan Breyer' (once) beside 40 'Callahan Bryer'
    assert display_name({'Spencer Drew': 12, 'Specer Drew': 1}, share) == 'Spencer Drew'
    assert display_name({'Callahan Bryer': 30, 'Bryer Callahan': 13, 'Callahan Breyer': 1}, share) != 'Callahan Breyer'
    # a rare surname's share is noise: the order printed most stands
    assert display_name({'Jenson Niejadlik': 9, 'Niejadlik Jenson': 3}, share) == 'Jenson Niejadlik'
    assert display_name({'Bailey Mercer': 4, 'Bailey. Mercer': 6}, share) == 'Bailey Mercer'
    assert display_name({'Brandon St. Germain': 29, 'Brandon StGermain': 1}, share) == 'Brandon St. Germain'
    assert display_name({'Abby St. Clair': 5, 'Clair Abby St': 1}, share) == 'Abby St. Clair'
    share.update({'harvey': (0.25, 300), 'crider': (0.0, 2)})
    assert display_name({'Harvey Crider': 58, 'Crider Harvey': 1}, share) == 'Harvey Crider'
    # initials give way to the full first name
    assert display_name({'S ALEXANDER': 5, 'Steven Alexander': 2}, share) == 'Steven Alexander'


def test_display_name_counts_hyphen_forms_together_and_weighs_meets():
    from backend.athlete_catalog import display_name
    # 'Manner-Wheeldon' and 'Manner Wheeldon' are one spelling (15 + 14 rows beat 'Wheelden' 20)
    assert display_name({'Ivy Manner-Wheelden': 20, 'Ivy Manner-Wheeldon': 15, 'Ivy Manner Wheeldon': 14}) \
        == 'Ivy Manner-Wheeldon'
    # a spelling seen at more meets beats one a timer repeats on many rows
    m = {'Orion Ouelette': {f'a{i}' for i in range(5)}, 'Orion Ouellette': {f'b{i}' for i in range(10)}}
    assert display_name({'Orion Ouelette': 11, 'Orion Ouellette': 10}, None, m) == 'Orion Ouellette'
    assert display_name({'Orion Ouelette': 11, 'Orion Ouellette': 10}) == 'Orion Ouelette'
    # initials still give way to the full first name, whatever the meet count
    m = {'C Greeley': {f'a{i}' for i in range(15)}, 'Cody Greeley': {f'b{i}' for i in range(8)}}
    assert display_name({'C Greeley': 28, 'Cody Greeley': 15}, None, m) == 'Cody Greeley'


def test_first_name_cut_at_the_column_is_written_out():
    from backend.athlete_catalog import whole_first
    assert whole_first('Jennif Russell-Bickford') == 'Jennifer Russell-Bickford'
    assert whole_first('Micha Jones') == 'Micha Jones' and whole_first('Jennif') == 'Jennif'


def test_class_year_settles_only_when_grades_agree():
    from collections import Counter
    hs = [dict(unit='me-hs-x', ays={2018, 2019, 2020})]
    assert ac.settle_class('a', Counter({2020: 5}), hs, {}) == ([2020], None)
    # two meets printing two class years: a reviewer decides
    split = [dict(unit='me-hs-x', ays={2018, 2019, 2020},
                  grad_meets={2020: {'m1|d1', 'm2|d2'}, 2021: {'m3|d3', 'm4|d4'}})]
    assert ac.settle_class('a', Counter({2020: 2, 2021: 2}), split, {}) == (None, 'grades disagree')
    dec = {'a': dict(decision='class', class_of=[2020])}
    assert ac.settle_class('a', Counter({2020: 2, 2021: 2}), split, dec) == ([2020], None)
    # a class year that makes a season grade 13, or grade 9 at a middle school, is an issue
    assert ac.settle_class('a', Counter({2019: 3}), hs, {}) == (None, 'grade out of range')
    ms = [dict(unit='me-ms-x', ays={2020, 2021})]
    assert ac.settle_class('a', Counter({2025: 2}), ms, {}) == ([2025], None)
    assert ac.settle_class('a', Counter({2024: 2}), ms, {}) == (None, 'grade out of range')
    # a reviewer overruling the only printed grade holds while the grades are those reviewed
    over = {'a': dict(decision='class', class_of=[2019], votes={'2020': 5})}
    assert ac.settle_class('a', Counter({2020: 5}), hs, over) == ([2019], None)
    # 'unsure' holds until the printed grades change
    uns = {'a': dict(decision='unsure', votes={'2020': 2, '2021': 2})}
    assert ac.settle_class('a', Counter({2020: 2, 2021: 2}), split, uns) == (None, None)
    assert ac.settle_class('a', Counter({2020: 3, 2021: 2}), split, uns) == (None, 'grades disagree')


def test_one_meet_out_of_place_adapts_to_the_rest():
    from collections import Counter
    # one sheet printed him a year off, in three events: the other meets outvote it
    es = [dict(unit='me-hs-x', ays={2018, 2019, 2020},
               grad_meets={2020: {'a|2019-05-01', 'b|2019-10-01'}, 2021: {'c|2020-05-02'}})]
    assert ac.settle_class('a', Counter({2020: 2, 2021: 3}), es, {}) == ([2020], None)


def test_four_high_school_years_name_the_class():
    from collections import Counter
    four = [dict(unit='me-ms-x', ays={2015}), dict(unit='me-hs-x', ays={2016, 2017, 2018, 2019})]
    assert ac.settle_class('a', Counter(), four, {}) == ([2019], None)
    split = [dict(unit='me-hs-x', ays={2016, 2017, 2018, 2019},
                  grad_meets={2019: {'a|1'}, 2020: {'b|2', 'c|3'}})]
    assert ac.settle_class('a', Counter({2019: 1, 2020: 2}), split, {}) == ([2019], None)
    # three high-school years say nothing on their own
    assert ac.settle_class('a', Counter(), [dict(unit='me-hs-x', ays={2017, 2018, 2019})], {}) == (None, None)


SURRY = dict(unit='me-ms-surry', team='Surry Elementary School')
GSA = dict(unit='me-hs-gsa', team='George Stevens Academy')
BROOKSVILLE = dict(unit='me-ms-brooksville', team='Brooksville Elementary School')
PENBROOK = dict(unit='me-ms-penbrook', team='Penbrook Middle unidentified')


def _graded(row, grade):
    return row[:10] + (grade,) + row[11:]


def _with_feeder_min(n, fn):
    keep, ac.FEEDER_MIN = ac.FEEDER_MIN, n
    try:
        return fn()
    finally:
        ac.FEEDER_MIN = keep


def test_nickname_at_middle_school_formal_name_at_high_school():
    # Charlie Bach ran for Surry 2021-24; Charles Bach for GSA from 2026
    rows = [_row('Charlie Bach', y, 'Coastal MS', '13:10', **SURRY) for y in (2021, 2022, 2023, 2024)] + \
           [_row('Charles Bach', 2026, 'PVC Champs', '22:37', event='Boys 5K Run CC', **GSA)]
    assert _with_feeder_min(1, lambda: len(_runners(rows))) == 1
    assert ac.formal_name('charlie bach', 'Girls') == 'charlotte bach'
    assert ac.formal_name('max bach', 'Boys') == 'max bach'


def test_one_team_printed_under_two_school_names():
    # fall 2022: most of Brooksville's runners also ran as 'Penbrook'; Mae Schultz ran for
    # both, then Penbrook through 2025 and GSA in 2026
    g = 'Girls 2 Mile Run CC'
    kids = ['Mae Schultz', 'Zoe Dow', 'Penny Lowry', 'Grace Nevells']
    rows = [_row(k, 2022, 'Small School MS', '15:00', event=g, **BROOKSVILLE) for k in kids] + \
           [_row(k, 2022, 'Coastal MS', '14:50', event=g, **PENBROOK) for k in kids] + \
           [_row('Mae Schultz', y, 'Coastal MS', '14:00', event=g, **PENBROOK) for y in (2023, 2024, 2025)] + \
           [_row('Mae Schultz', 2026, 'PVC Meet', '23:53', event='Girls 5K Run CC', **GSA)]
    groups = _with_feeder_min(1, lambda: _runners(rows))
    # (one entity per school: Mae at Brooksville, Penbrook and GSA; the others at both lists)
    assert sorted(len(g) for g in groups) == [2, 2, 2, 3]
    assert all(len(set(g)) == 1 for g in groups)


def test_one_runner_shared_by_two_schools_one_fall_is_still_two_runners():
    g = 'Girls 2 Mile Run CC'
    rows = [_row('Mae Schultz', 2022, 'Small School MS', '15:00', event=g, **BROOKSVILLE),
            _row('Zoe Dow', 2022, 'Small School MS', '15:10', event=g, **BROOKSVILLE),
            _row('Mae Schultz', 2022, 'Coastal MS', '14:50', event=g, **PENBROOK)]
    assert len([r for r in _with_feeder_min(1, lambda: _runners(rows)) if 'Mae Schultz' in r]) == 2


def test_most_of_a_small_schools_leavers_make_a_route():
    # 2 of Sedgwick's 2 runners who move on go to GSA: a route below FEEDER_MIN
    s = dict(unit='me-ms-sedgwick', team='Sedgwick Elementary School')
    rows = []
    for k in ('Clyde Haskell', 'Paige Carter'):
        rows += [_row(k, 2026, 'Bucksport MS', '6:20', event='Boys 1600 Meter Run', **s),
                 _row(k, 2026, 'PVC Meet', '21:30', event='Boys 5K Run CC', **GSA)]
        rows[-2] = rows[-2][:4] + ('Outdoor', 2026) + rows[-2][6:]
    assert len(_runners(rows)) == 2


def test_runners_on_the_same_teams_other_list_are_not_leavers():
    # four Brooksville girls also listed as Penbrook in fall 2022 have not left Brooksville:
    # the two boys who went on to GSA are all its leavers, a route
    g = 'Girls 2 Mile Run CC'
    kids = ['Mae Schultz', 'Zoe Dow', 'Penny Lowry', 'Grace Nevells']
    rows = [_row(k, 2022, 'Small School MS', '15:00', event=g, **BROOKSVILLE) for k in kids] + \
           [_row(k, 2022, 'Coastal MS', '14:50', event=g, **PENBROOK) for k in kids]
    for k in ('Owen Cannon', 'Nick Laszlo'):
        rows += [_row(k, 2021, 'Coastal MS', '12:30', **BROOKSVILLE),
                 _row(k, 2023, 'PVC Meet', '18:00', event='Boys 5K Run CC', **GSA)]
    assert len([r for r in _runners(rows) if 'Owen Cannon' in r]) == 1


def test_long_gap_only_from_middle_school_to_high_school():
    # Owen Cannon: Brooksville XC 2018-19, then nothing until GSA in 2023 (four school years)
    ms = [_row('Owen Cannon', y, 'Coastal MS', '12:30', **BROOKSVILLE) for y in (2018, 2019)]
    hs = [_row('Owen Cannon', y, 'PVC Meet', '18:00', event='Boys 5K Run CC', **GSA) for y in (2023, 2024)]
    assert _with_feeder_min(1, lambda: len(_runners(ms + hs))) == 1
    # a high school to another four years on is not the same allowance
    mdi = [_row('Owen Cannon', y, 'PVC Meet', '18:00', event='Boys 5K Run CC', unit='me-hs-mdi',
                team='Mount Desert Island High School') for y in (2027, 2028)]
    groups = _with_feeder_min(1, lambda: _runners(hs + mdi))
    assert len(groups) == 2


def test_printed_grades_in_two_classes_are_two_runners():
    # 8th grade in 2019 (class of 2023) and 9th grade in 2024 (class of 2028)
    ms = [_graded(_row('Owen Cannon', y, 'Coastal MS', '12:30', **BROOKSVILLE), 8 - (2019 - y)) for y in (2018, 2019)]
    hs = [_graded(_row('Owen Cannon', y, 'PVC Meet', '18:00', event='Boys 5K Run CC', **GSA), 9 + y - 2023)
          for y in (2023, 2024)]
    assert _with_feeder_min(1, lambda: len(_runners(ms + hs))) == 2


def _career(name, years, grade=None, unit='me-hs-madison', team='Madison High School'):
    """One XC row a fall; `grade` is the grade printed the first fall."""
    out = []
    for i, y in enumerate(years):
        r = _row(name, y, f'Meet {y}', '18:00', event='Boys 5K Cross Country', unit=unit, team=team)
        out.append(r[:10] + (grade + y - years[0] if grade else None,) + r[11:])
    return out


def _cuts(rows):
    ents, _ = ac.build_entities(rows)
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), {})
    return ac.find_namesakes(groups, ents)


def test_one_name_years_apart_is_two_people():
    # Bobby Vigue ran for Madison in 2002 and a freshman of that name in 2023
    rows = _career('Bobby Vigue', [2002]) + _career('Bobby Vigue', [2023, 2024], 9)
    table, stuck = _cuts(rows)
    assert table == {'bobby-vigue-me-hs-madison': [2024]} and not stuck


def test_three_people_of_one_name():
    rows = _career('Hung Nguyen', [2006, 2007, 2008]) + _career('Hung Nguyen', [2018]) + _career('Hung Nguyen', [2025, 2026], 10)
    assert _cuts(rows)[0] == {'hung-nguyen-me-hs-madison': [2019, 2026]}


def test_long_but_possible_careers_stay_whole():
    # a small school's 7th grader on the high-school team; a missing junior year; one misprinted grade
    assert _cuts(_career('Chris Tardie', range(2016, 2022))) == ({}, [])
    assert _cuts(_career('Ann Poe', [2010, 2011, 2013], 9)) == ({}, [])
    rows = _career('Ann Poe', [2010, 2011, 2012], 9) + _career('Ann Poe', [2013], 9)
    assert _cuts(rows) == ({}, [])
    # a K-8 school's 4th grader, two years missed; a 6th grader on the high-school list
    ms = dict(unit='me-ms-brooksville', team='Brooksville')
    assert _cuts(_career('Kalen Gray', [2018, 2019, 2022], **ms)) == ({}, [])
    assert _cuts(_career('Ethan Reinbach', [2013]) + _career('Ethan Reinbach', [2016, 2017, 2018], 9)) == ({}, [])
    # a 5th grader filed under the high school in 2018, its senior of 2025
    fa = dict(unit='me-hs-fryeburg', team='Fryeburg Academy')
    assert _cuts(_career('Luke Staires', [2017], 5, **fa) + _career('Luke Staires', [2023, 2024], 11, **fa))[0] == {}
    # an 8th grader's row two years on, at the middle school: a wrong school, not a second person
    ms = dict(unit='me-ms-greely', team='Greely Middle School')
    rows = _career('Connor Wyman', [2009, 2010], 7, **ms) + _career('Connor Wyman', [2012], **ms)
    assert _cuts(rows) == ({}, ['me-ms-greely|Boys|connor wyman'])


def test_printed_grades_of_two_classes_with_years_empty_between():
    # a senior in 2006, a freshman in 2009: five school years, but two people
    rows = _career('Mohamed Ibrahim', [2005, 2006], 11) + _career('Mohamed Ibrahim', [2009, 2010], 9)
    assert _cuts(rows)[0] == {'mohamed-ibrahim-me-hs-madison': [2010]}


def test_a_grade_school_child_in_a_high_school_meet_years_before_is_another_person():
    # Hermon's Emily Bell: results in 2003, then a freshman in 2007; next door in time, she may be an early starter
    assert _cuts(_career('Emily Bell', [2003], None) + _career('Emily Bell', [2007, 2008], 9))[0] == {'emily-bell-me-hs-madison': [2008]}
    assert _cuts(_career('Emily Bell', [2005], None) + _career('Emily Bell', [2007, 2008], 9))[0] == {}


def test_a_long_career_nothing_explains_is_reported_not_cut():
    table, stuck = _cuts(_career('Kevin Smith', range(2000, 2010)))
    assert table == {} and stuck == ['me-hs-madison|Boys|kevin smith']


def test_a_two_word_surname_is_one_token():
    """'St. Pierre' alone is a surname, and 'Luke StPierre' is 'Luke St. Pierre'."""
    assert ac.clean_name('St. Pierre') == ac.clean_name('StPierre') == ['stpierre']
    assert ac.clean_name('Luke St. Pierre') == ac.clean_name('Luke StPierre') == ['luke', 'stpierre']
    assert ac.clean_name('Van Dintel') == ['vandintel'] and ac.clean_name('Van Connor') == ['van', 'connor']
    assert ac.clean_name('Amy Van Dyke') == ['amy', 'vandyke']
    assert ac.clean_name('Van Lonkhuyzen Ben') == ['vanlonkhuyzen', 'ben']
    assert ac.clean_name('Clair Abby St') == ac.clean_name('Abby St. Clair') == ['abby', 'stclair']


def test_a_reviewed_split_cuts_where_the_years_alone_prove_nothing():
    # Mark Kelly of Elan: a senior in 2005, one race walk in 2010
    rows = _career('Mark Kelly', [2003, 2004], 11) + _career('Mark Kelly', [2005])
    ents, _ = ac.build_entities(rows)
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), {})
    sid = 'mark-kelly-me-hs-madison'
    assert ac.find_namesakes(groups, ents)[0] == {}
    assert ac.find_namesakes(groups, ents, {sid: {'years': [2006]}})[0] == {sid: [2006]}


def test_a_runner_is_listed_under_the_high_school():
    rows = _career('Abby Jones', [2008, 2009, 2010], 6, 'me-ms-marshwood', 'Marshwood Middle School') + \
        _career('Abby Jones', [2011], 9, 'me-hs-marshwood', 'Marshwood High School') + \
        _career('Abby Jones', [2012, 2013], 10, 'coop-it-marshwood-noble', 'Shared')
    es = list(ac.build_entities(rows)[0].values())
    assert ac.home_team(es) == 'Marshwood High School'
    assert ac.home_team([e for e in es if 'hs' not in e['unit'].split('-')]) == 'Marshwood Middle School'


def _to_feeder(*careers):
    """Which of the careers (name, years, first grade, unit) join, Marshwood MS feeding Marshwood HS."""
    rows = [r for name, years, grade, unit in careers for r in _career(name, years, grade, unit)]
    ents, _ = ac.build_entities(rows)
    groups = [[k] for k in sorted(ents)]
    got = ac.link_to_feeder_school(groups, ents, {'me-ms-marshwood': {'me-hs-marshwood'}}, {})
    return sorted((groups[i][0].split('|')[0], groups[j][0].split('|')[0]) for i, j, _ in got)


def test_a_middle_school_runner_joins_the_school_it_feeds_whoever_else_has_the_name():
    ms, hs = ('Abbey Morgan', [2009, 2010], 7, 'me-ms-marshwood'), ('Abbey Morgan', [2011, 2012], 9, 'me-hs-marshwood')
    other = ('Abbey Morgan', [2011, 2012], 9, 'me-hs-madison')
    assert _to_feeder(('Abbey Morgan', [2009, 2010], 6, 'me-ms-marshwood'), hs) == [('me-ms-marshwood', 'me-hs-marshwood')]     # a year off
    assert _to_feeder(('Abbey Morgan', [2009, 2010], 5, 'me-ms-marshwood'), hs) == []
    joined = [('me-ms-marshwood', 'me-hs-marshwood')]
    assert _to_feeder(ms, hs, other) == joined
    assert _to_feeder(ms, other) == []
    assert _to_feeder(ms, ('Abbey Morgan', [2011], 11, 'me-hs-marshwood')) == []     # another class
    assert _to_feeder(ms, ('Abbey Morgan', [2014, 2015], None, 'me-hs-marshwood')) == []     # after that class
    assert _to_feeder(ms[:2] + (None,) + ms[3:], ('Abbey Morgan', [2011], None, 'me-hs-marshwood')) == joined
    assert _to_feeder(ms[:2] + (None,) + ms[3:], ('Abbey Morgan', [2013], None, 'me-hs-marshwood')) == []


def test_a_stray_row_under_the_other_school_does_not_keep_a_runner_apart():
    joined = [('me-ms-marshwood', 'me-hs-marshwood')]
    eighth = ('Lucas Demarco', [2024, 2025], 7, 'me-ms-marshwood')     # falls of grade 7 and 8
    high = [r[:11] + ('High ' + r[11],) + r[12:] for r in _career('Lucas Demarco', [2025, 2026, 2027], 8, 'me-hs-marshwood')]
    ents, _ = ac.build_entities(_career(*eighth) + high)
    groups = [[k] for k in sorted(ents)]

    def got(dec=None):
        return sorted((groups[i][0].split('|')[0], groups[j][0].split('|')[0])
                      for i, j, _ in ac.link_to_feeder_school(groups, ents, {'me-ms-marshwood': {'me-hs-marshwood'}}, dec or {}))
    assert got() == joined
    assert got({ac.pair_key(*[g[0] for g in groups]): dict(decision='different')}) == []
    assert _to_feeder(eighth, ('Lucas Demarco', [2025, 2026], 8, 'me-hs-marshwood')) == []      # both in one race
    assert _to_feeder(eighth, ('Lucas Demarco', [2025, 2026], 11, 'me-hs-marshwood')) == []     # another class


def test_a_page_a_ruling_joined_takes_the_other_middle_school():
    own, team = ('Lucy Brien', [2017, 2018], 7, 'me-ms-lincolnville'), ('Lucy Brien', [2018], 8, 'me-ms-camden')
    rows = [r for x in (own, ('Lucy Brien', [2019, 2020], 9, 'me-hs-camden')) for r in _career(*x)]
    rows += [r[:11] + ('Team ' + r[11],) + r[12:] for r in _career(*team)]
    ents, _ = ac.build_entities(rows)
    k = {u: next(x for x in ents if x.startswith(u)) for u in ('me-ms-lincolnville', 'me-ms-camden', 'me-hs-camden')}
    feeds = {u: {'me-hs-camden'} for u in ('me-ms-lincolnville', 'me-ms-camden')}
    groups = [[k['me-ms-camden'], k['me-hs-camden']], [k['me-ms-lincolnville']]]
    assert [x[:2] for x in ac.link_to_feeder_school(groups, ents, feeds, {})] == [(1, 0)]
    assert ac.link_to_feeder_school([groups[0], groups[1]], ents, {}, {}) == []


def test_a_childs_own_school_and_its_combined_team_both_lead_to_the_high_school():
    def joined(meet):
        rows = _career('Nora Hubbell', [2009, 2010], 7, 'me-ms-conners') + _career('Nora Hubbell', [2011], 9, 'me-hs-mdi')
        r = _career('Nora Hubbell', [2010], None, 'me-ms-island')[0]
        rows.append(r[:11] + (meet,) + r[12:])
        ents, _ = ac.build_entities(rows)
        return len(ac.link_to_feeder_school([[k] for k in sorted(ents)], ents, {'me-ms-conners': {'me-hs-mdi'}, 'me-ms-island': {'me-hs-mdi'}}, {}))
    assert joined('Island Meet') == 2
    assert joined('Meet 2010') == 0     # both in one race: two runners


def test_grade_4_to_12_is_one_career_when_the_class_fits():
    def long(first_hs_grade):
        rows = _career("Rose O'Brien", [2013, 2014, 2017], None, 'me-ms-lincolnville')
        rows += _career("Rose O'Brien", [2018, 2019, 2020, 2021], first_hs_grade, 'me-hs-camden-hills')
        ents, _ = ac.build_entities(rows)
        es = sorted(ents.values(), key=lambda e: e['unit'])     # the high school first
        return ac._too_long(es)
    assert not long(9)
    assert long(8)        # printed class of 2022: grade 3 in the first meet
    assert long(None)     # no class named


def test_a_later_ruling_on_one_part_of_a_split_name_beats_the_older_one_on_the_name():
    u = 'me-hs-madison|Boys|'
    rows = _career('Josh Jones', [2007], 9) + _career('Joshua Jones', [2013], 12)
    late = [r[:7] + ('josh-jones-me-hs-madison--from-2011',) + r[8:] for r in _career('Josh Jones', [2011, 2012], 10)]
    ents, _ = ac.build_entities(rows + late)
    assert u + 'josh jones @2011' in ents, sorted(ents)
    dec = {ac.pair_key(u + 'josh jones', u + 'joshua jones'): dict(decision='different', date='2026-10-19'),
           ac.pair_key(u + 'josh jones @2011', u + 'joshua jones'): dict(decision='same', date='2027-01-01')}
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), dec)
    assert _together(groups, u + 'josh jones @2011', u + 'joshua jones')
    assert not _together(groups, u + 'josh jones', u + 'joshua jones')


def test_a_split_name_is_split_on_the_shared_team_too():
    # Jordan Brown of Gardiner: 2010-11, another from 2024, who ran indoors for a team shared with Lisbon
    rows = _career('Jordan Brown', [2010, 2011], 10) + _career('Jordan Brown', [2024, 2025], 9)
    shared = [r[:7] + ('jordan-brown-shared-indoor-track',) + r[8:] for r in _career('Jordan Brown', [2026], 11)]
    ents, _ = ac.build_entities(rows + shared)
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), {})
    assert ac.find_namesakes(groups, ents)[0] == {
        'jordan-brown-me-hs-madison': [2025], 'jordan-brown-shared-indoor-track': [2025]}


def test_the_two_people_of_a_name_stay_apart_and_keep_their_spellings():
    from backend import json_store as js
    old = js.namesakes()
    try:
        js.set_namesakes({'jon-mcnally-me-hs-madison': [2021]}, save=False)
        assert js.split_id('jon-mcnally-me-hs-madison', 2009) == 'jon-mcnally-me-hs-madison'
        assert js.split_id('jon-mcnally-me-hs-madison', 2022) == 'jon-mcnally-me-hs-madison--from-2021'
        rows = _career('Jon McNally', [2008, 2020]) + _career('Jonathan McNally', [2021, 2022])
        rows = [r[:7] + (js.split_id(r[7], r[5]),) + r[8:] for r in rows]
        ents, _ = ac.build_entities(rows)
        groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), {})
        got = sorted(sorted(g) for g in groups)
        u = 'me-hs-madison|Boys|'
        assert got == [[u + 'jon mcnally'], [u + 'jon mcnally @2021', u + 'jonathan mcnally']], got
    finally:
        js.set_namesakes(old, save=False)


def _t(name, meet, mark, event, year=2007):
    r = _row(name, year, meet, mark, sid=f'{name.lower().replace(" ", "-")}--{year}-outdoor-b', event=event,
             unit='me-hs-massabesic', team='Massabesic High School')
    return r[:4] + ('Outdoor', year) + r[6:]


def test_surname_joins_the_teams_one_initial_when_no_sheet_prints_a_first_name():
    ev = 'Boys Shot Put'
    e = [_t('E Roberts', 'Scarborough', '35-07.50', ev), _t('E Roberts', 'SMAA', '36-00', ev)]
    assert _together(_runners(e + [_t('Roberts', 'Windham', '34-02', ev)]), 'Roberts', 'E Roberts')
    # not when a second Roberts is on the team, a meet lists both, or the event is another one
    assert not _together(_runners(e + [_t('Roberts', 'Windham', '34-02', ev), _t('J Roberts', 'York', '30-00', ev)]),
                         'Roberts', 'E Roberts')
    assert not _together(_runners(e + [_t('Roberts', 'SMAA', '15.0', 'Boys 100 Meter Dash')]), 'Roberts', 'E Roberts')
    assert not _together(_runners(e + [_t('Roberts', 'Windham', '5:30.0', 'Boys 1600 Meter Run')]), 'Roberts', 'E Roberts')


def test_a_name_in_capitals_keeps_its_review_after_the_store_recases_it():
    # York 2016 prints 'CRONIN'; the reviewer said Brian, not Garrett. apply() then writes 'Cronin' in the
    # store, and the next build must give the same runners (they flipped on every other push)
    ev, u = 'Boys 110 Meter Hurdles', 'me-hs-massabesic|Boys|'
    dec = ac.fold_decisions({ac.pair_key(u + 'Brian Cronin', u + 'CRONIN'): dict(decision='same')})
    for printed in ('CRONIN', 'Cronin', 'cronin'):
        rows = [_t('Brian Cronin', 'Wells', '20.22', ev), _t('Garrett Cronin', 'Kennebunk', '21.0', ev),
                _t(printed, 'York', '19.94', ev)]
        ents, _ = ac.build_entities(rows)
        groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), dec)
        assert sorted(sorted(g) for g in groups) == [[u + 'brian cronin', u + 'cronin #2007 Outdoor'], [u + 'garrett cronin']], printed


def test_rulings_on_two_printings_of_one_name():
    def said(name, *ds):
        u = 'me-hs-york|Boys|'
        got = ac.fold_decisions({ac.pair_key(u + n, u + 'Brian Cronin'): dict(decision=d) for n, d in zip((name, name.upper()), ds)})
        return [d['decision'] for d in got.values()]
    assert said('Bryan Cronin', 'same', 'unsure') == ['same']
    assert said('Bryan Cronin', 'same', 'different') == ['different']
    assert said('Bryan Cronin', 'different', 'same') == ['different']


def test_an_old_ruling_gives_way_to_later_ones_that_contradict_it():
    rows = [_row('Conor Sullivan', 2010, 'm1', '11:00'), _row('Connan Sullivan', 2010, 'm2', '15:00'),
            _row('Sullivan', 2010, 'm3', '11:10')]
    ents, _ = ac.build_entities(rows)
    conor, connan, bare = (next(k for k in ents if n in k) for n in ('|conor s', '|connan s', '|sullivan'))

    def groups(day):
        dec = {ac.pair_key(connan, bare): dict(decision='different', date=day),
               ac.pair_key(conor, connan): dict(decision='same', date='2026-12-31'),
               ac.pair_key(conor, bare): dict(decision='same', date='2026-12-31')}
        return ac.cluster(ents, ac.candidate_pairs(ents), dec)[0]
    assert len(groups('2026-10-19')) == 1
    assert len(groups('2026-12-31')) == 2      # of one day: 'different' still holds


def test_the_later_of_two_rulings_that_cannot_both_hold_wins():
    rows = [_row('Sean Griffin', 2006, 'm1', '11:00'), _row('Travis Griffin', 2006, 'm1', '9:00'),
            _row('Griffin', 2006, 'm3', '9:05')]
    ents, _ = ac.build_entities(rows)
    sean, travis, bare = (next(k for k in ents if n in k) for n in ('|sean', '|travis', '|griffin'))
    for new, old in ((sean, travis), (travis, sean)):
        dec = {ac.pair_key(old, bare): dict(decision='same', date='2026-10-16'),
               ac.pair_key(new, bare): dict(decision='same', date='2026-12-31')}
        assert _together(ac.cluster(ents, ac.candidate_pairs(ents), dec)[0], new, bare)


def test_a_ruling_reaches_a_name_printed_only_in_a_relay():
    # John Bapst 2007: Margaret Lammert, one relay leg and no event of her own, is Molly Lammert
    u = UNIT + '|Girls|'
    four = 'Rebecca Cowan, Julia Stone, Margaret Lammert, Stesha Rudnicki'
    rows = [_row(n, 2009, f'Meet {i}', f'15:0{i}', event='Girls 2 Mile Run CC')
            for i, n in enumerate(('Molly Lammert', 'Rebecca Cowan', 'Julia Stone', 'Stesha Rudnicki'))]
    rows.append(_row(four, 2009, 'Relays', '11:47.26', event='Girls 4x880 Yard Relay'))

    def legs(said):
        dec = ac.fold_decisions({ac.pair_key(u + 'Margaret Lammert', u + 'Molly Lammert'): dict(decision=said)})
        ents, relays = ac.build_entities(rows)
        groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), dec)
        out, _, _ = ac.resolve_relays(relays, groups, ents, [], {}, dec)
        return out[0]['legs']
    molly = 'molly-lammert-' + UNIT
    assert molly in legs('same')
    assert molly not in legs('unsure') and molly not in legs('different')


def test_a_runner_printed_by_initial_takes_the_first_name_of_the_relays():
    # Sanford 2007: 'A Daigle' jumps, Alyssa Daigle runs the relays
    def named(name, *legs):
        a = dict(id='x', name=name)
        ac.name_from_legs([a], [([leg], ['x']) for leg in legs])
        return a
    assert named('A Daigle', 'Alyssa Daigle', 'Daigle') == dict(id='x', name='Alyssa Daigle', aka=['A Daigle'])
    assert named('Daigle', 'Alyssa Daigle')['name'] == 'Alyssa Daigle'
    assert named('A Daigle', 'Alyssa Daigle', 'Anna Daigle')['name'] == 'A Daigle'
    assert named('B Daigle', 'Alyssa Daigle')['name'] == 'B Daigle'
    assert named('Aly Daigle', 'Alyssa Daigle')['name'] == 'Aly Daigle'


def test_recasing_a_name_keeps_its_store_id():
    assert ac.same_letters('MIKE MCCOLLETT', 'Mike McCollett')
    assert not ac.same_letters('MIKE MC COLLETT', 'Mike McCollett')
    assert not ac.same_letters('ann SMITH JONES', 'Ann Smith-Jones')


def test_a_store_row_without_its_id_gets_the_same_one_everywhere():
    # chunk files leave the id out; a surname-only row must resolve like the catalog's
    from backend import json_store as js
    p = {'athlete_name': 'Smith', 'event': 'Boys 100 Meter Dash'}
    want = js.store_athlete_id('Smith', 'York', '2010', 'Outdoor', 'Boys 100 Meter Dash')
    assert js.row_athlete_id(p, 'York', '2010', 'Outdoor') == want == 'smith-york--2010-outdoor-b'


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
