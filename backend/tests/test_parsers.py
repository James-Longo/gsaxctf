"""Parser regression checks (no network, no archive files needed).

Run:  python3 backend/tests/test_parsers.py      (or pytest, if installed)

Fixtures are small synthetic copies of real sub5 layouts; athlete names are
made up. Each test names the layout and the bug it pins down.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'backend'))

from backend.parser import Sub5ColumnParser  # noqa: E402
from backend.parsers.xcscores import parse_xc_team_scores  # noqa: E402
from backend.parsers.meetreport import MeetReportParser  # noqa: E402
from backend.parsers.xcrun import XCRunParser  # noqa: E402
from backend.parsers.looselist import LooseListParser  # noqa: E402
from backend.scraper_v2 import split_gender_suffix, hytek_header_meta  # noqa: E402
import qaqc  # noqa: E402


# Hy-Tek .txt export: no "Name Year School" ruler, a per-mile pace column on
# some rows, record/annotation marks, a garbled grade, unplaced DNF rows and
# the official Team Scores block.
HEADERLESS_TXT = """\
                      2025 Southern Regional  XC Championships - 10/25/2025
                                            Twin Brook
                                             Results

  Event 2  Boys 2.1 Mile Run CC

  1 Alden Fairweather         12 Marshwood       5:10.1   16:13.74R   1  *course record
  2 Bram Holloway             12 Deering         5:14.0   16:26.70    2
  3 Cyrus Pembrook            11 Scarborough     5:20.0   16:56.26    3
  4 Dorian Wexley             11 Deering         5:22.0   17:05.89    4
  5 Emmett Quarles            12 Marshwood       5:24.0   17:10.05    5
  6 Felix Ashgrove  *          FR Scarborough     5:25.0   17:19.87    6
  7 Gideon Thornbury          11 Deering         5:26.0   17:19.98    7
  8 Hollis Vantreese           9 Marshwood       5:27.0   17:21.28    8
  9 Ivo Brackenridge          S0 Scarborough     5:28.0   17:25.97    9
 10 Jasper Kettleworth        10 Deering         5:29.0   17:31.24   10
 11 Kellan Mossgrove          12 Marshwood       5:30.0   17:40.27   11
 12 Lucan Featherstone        11 Scarborough     5:31.0   17:41.82   12
 13 Milo Danforth             11 Deering         5:32.0   17:44.26   13
 14 Nash Ellery               10 Marshwood       5:33.0   17:45.93   14
 15 Otto Ravensworth          10 Scarborough     5:34.0   17:47.00   15
 -- Piers Wainfleet            9 Deering                     DNF

                                   Team Scores

   *1 Deering High School         36    2    4    7   10   13
      Total Time:  1:25:31.27
         Average:    17:06.25
   *2 Marshwood High School       39    1    5    8   11   14
      Total Time:  1:26:09.00
         Average:    17:13.80
    3 Scarborough HS 2025         45    3    6    9   12   15
"""


def test_headerless_hytek_txt():
    res = Sub5ColumnParser('south-a-boys.txt', text=HEADERLESS_TXT).parse()
    assert len(res['events']) == 1, res['events']
    ev = res['events'][0]
    # "2.1 Mile Run" must not collapse to the standard "1 Mile Run"
    assert ev['event'] == '2.1 Mile Run CC', ev['event']
    rows = ev['results']
    assert len(rows) == 16, len(rows)                      # 15 finishers + DNF
    assert rows[0]['result'] == '16:13.74'                 # not the 5:10.1 pace
    assert rows[0]['school'] == 'Marshwood'                # pace kept out of school
    assert rows[0]['grade'] == '12'
    assert rows[5]['athlete'] == 'Felix Ashgrove'          # stray '*' dropped
    assert rows[5]['school'] == 'Scarborough' and rows[5]['grade'] == 'FR'
    assert rows[8]['school'] == 'Scarborough'              # garbled 'S0' grade cell
    assert rows[-1]['result'] == 'DNF' and rows[-1]['school'] == 'Deering'
    assert all(r['school'] in ('Marshwood', 'Deering', 'Scarborough') for r in rows)


def test_xc_team_scores_and_verification():
    blocks = parse_xc_team_scores(HEADERLESS_TXT)
    assert len(blocks) == 1 and blocks[0]['gender'] == 'Boys'
    teams = blocks[0]['teams']
    assert [t['score'] for t in teams] == [36, 39, 45]
    # a team name ending in digits keeps them; the total is found by the sum
    assert teams[2]['team'] == 'Scarborough HS 2025' and teams[2]['places'][0] == 3
    res = Sub5ColumnParser('south-a-boys.txt', text=HEADERLESS_TXT).parse()
    parsed = {'events': res['events'], 'team_rankings': blocks}
    v = qaqc.xc_verify_parsed(parsed)
    assert v['status'] == 'verified', v
    # dropping a runner must break verification
    parsed['events'][0]['results'].pop(3)
    assert qaqc.xc_verify_parsed(parsed)['status'] == 'mismatch'


MEET_REPORT = """\
TEST XC MEET                                                                    MEET OFFICIALS
Somewhere, ME                                                                   Timing:
Host: Test High School                                                                                      OFFICIAL MEET REPORT
Friday, September 06, 2024                                                                                     printed: 9/6/2024 6:28 PM

 Race #1
 MEN (Varsity) • 5 Kilometers (3.11 Miles)                                                              Final Results
TEAM SCORING SUMMARY
Final Standings                   Score     Scoring Order                        Total     Avg.    Spread
  1   Alpha High School           15      1-2-3-4-5                            1:25:00 17:00        1:00.0   6   ROWE, Ned (CJ)   JR Beta Academy      6   18:00.10 5:47.0   3:36.0
  2   Beta Academy                40      6-7-8-9-10                           1:31:00 18:12        1:00.0

INDIVIDUAL RESULTS
Athlete                            YR Team                       Score   Time     Avg. Mile       Avg. kM
  1   ABBOT, Al                    SR Alpha High School          1     16:24.37 5:16.5          3:16.9
  2   BAKER, Bo                    JR Alpha High School          2     16:25.81 5:17.0          3:17.2
  3   CARR, Cy                        Alpha High School          3     16:44.46 5:23.0          3:20.9
  4   DUNN, Di                     SO Alpha High School          4     16:50.38 5:24.9          3:22.1
  5   EVANS, Ed                    SR Alpha High School          5     16:51.22 5:25.1          3:22.2
  7   GRAY, Gus                    SR Beta Academy               7     18:02.95 5:48.9          3:36.6
  8   HART, Hal                    JR Beta Academy               8     18:03.35 5:49.0          3:36.7
  9   IVES, Ike                    SR Beta Academy               9     18:07.73 5:50.5          3:37.5
 10   JONES, Jo                    SO Beta Academy              10     18:08.73 5:50.8          3:37.7
 11   KING, Kit                    SO Gamma School               -     18:16.81 5:53.4          3:39.4
"""


def test_meet_report_two_column_and_pace():
    p = MeetReportParser()
    assert MeetReportParser.matches(MEET_REPORT)
    res = p.parse(MEET_REPORT, 'bangor6sept2024.pdf', 'XC')
    ev = res['events'][0]
    assert ev['gender'] == 'Boys' and ev['event'] == '5k Run CC Varsity'
    rows = ev['results']
    assert len(rows) == 11, len(rows)
    assert rows[0]['result'] == '16:24.37'                 # not the pace columns
    assert rows[5]['athlete'] == 'Rowe, Ned'                # right-hand column, nickname
    assert rows[0]['athlete'] == 'Abbot, Al'                # dropped, capitals re-cased
    assert rows[5]['school'] == 'Beta Academy'
    assert rows[2]['grade'] == '' and rows[2]['school'] == 'Alpha High School'
    v = qaqc.xc_verify_parsed(res)
    assert v['status'] == 'verified', v


XCRUN = """\
                                 TEST MIDDLE SCHOOL
                                          BOYS RACE

                                     OFFICIAL RESULTS
                                          09/16/2025
  Readfield, ME                                                             MAR-MS-2

PLC BIB    PTS          NAME                               TEAM            TIME         PACE
 1   179    1    ABEL ACORN                   8   WINDSOR               :11:52.8          6:36
 2   165    2    BEN BIRCH                    7   READFIELD             :11:56.7          6:38
 3   182    3    CAL CEDAR                    8   WINDSOR               :12:50.0          7:07
 4   155    4    DAN DOGWOOD                  8   READFIELD             :13:01.7          7:14
 5   158    5    ELI ELM                      8   READFIELD             :13:04.3          7:15
 6   156    6    FINN FIR                     8   WINDSOR               :13:11.0          7:19
 7   154    7    GUS GUM                      7   READFIELD             :13:34.3          7:32
 8   185    0    HAL HAZEL                    8   GARDINER              :14:13.8          7:54
 9   162    8    IAN IVY                      7   WINDSOR               :14:16.9          7:56
10   176    9    JON JUNIPER                  6   READFIELD             :14:35.7          8:06
11   180   10    KAI KAPOK                    8   WINDSOR               :14:50.1          8:14
       11 COMPETITORS

        Place TEAM               Points     SCORES                                      Ave Time       Spread
          1   READFIELD              27        2     4     5     7     9           :12:54         2:39
          2   WINDSOR                28        1     3     6     8    10           :12:58         2:57
"""


def test_xcrun_layout():
    assert XCRunParser.matches(XCRUN)
    res = XCRunParser().parse(XCRUN, '9-16-25-Maranacook-Boys.pdf', 'XC')
    ev = res['events'][0]
    assert ev['gender'] == 'Boys'
    rows = ev['results']
    assert len(rows) == 11
    assert rows[0]['school'] == 'Windsor' and rows[0]['result'] == '11:52.8'
    assert rows[0]['athlete'] == 'Abel Acorn'           # capitals re-cased
    assert res['date'] == '2025-09-16'
    v = qaqc.xc_verify_parsed(res)
    assert v['status'] == 'verified', v
    # a stray PDF glyph on a name ('KingstonÊ Lavallee', 'AbbyÊ\\ Hopkins') is not part of it
    first = XCRUN.split('ABEL', 1)
    glued = XCRunParser().parse(first[0] + 'ABEL\u00ca\\' + first[1], '9-16-25-Maranacook-Boys.pdf', 'XC')
    assert glued['events'][0]['results'][0]['athlete'] == 'Abel Acorn', glued['events'][0]['results'][0]


def test_gender_suffix_split():
    flat = {'events': [
        {'athlete_name': f'A{i}', 'school': f"Morse {'F' if i % 3 == 0 else 'M'}",
         'event': 'Boys 4k Run CC Varsity', 'mark': '15:00.0', 'gender': 'Boys'}
        for i in range(12)]}
    moved = split_gender_suffix(flat)
    assert moved == 4
    girls = [r for r in flat['events'] if r['event'].startswith('Girls')]
    assert len(girls) == 4 and all(r['school'] == 'Morse' for r in flat['events'])
    grouped = {'events': [{'event': '4k Run CC', 'gender': 'Boys', 'is_relay': False,
                           'results': [{'athlete': f'A{i}', 'school': f"Lawrence {'F' if i < 3 else 'M'}",
                                        'result': '15:00.0'} for i in range(8)]}]}
    assert split_gender_suffix(grouped) == 3
    assert [e['gender'] for e in grouped['events']] == ['Boys', 'Girls']
    # 2021 spelling: "Mt. Blue HS B" / "Mt. Blue HS G" / "Monmouth Girls"
    mixed = {'events': [{'event': '3900 Yard Run CC', 'gender': 'Boys', 'is_relay': False,
                         'results': [{'school': s} for s in
                                     ['Mt. Blue HS B', 'Mt. Blue HS G', 'Monmouth Girls',
                                      'Monmouth Boys', 'Morse B', 'Morse G', 'Gardiner B']]}]}
    assert split_gender_suffix(mixed) == 3
    assert {r['school'] for e in mixed['events'] for r in e['results']} == \
        {'Mt. Blue HS', 'Monmouth', 'Morse', 'Gardiner'}
    # an ordinary race with one "... M" school is left alone
    plain = {'events': [{'event': '5k', 'gender': 'Boys', 'is_relay': False,
                         'results': [{'school': 'Camden Hills'}] * 7 + [{'school': 'Team M'}]}]}
    assert split_gender_suffix(plain) == 0


def test_header_meta_without_license_line():
    meta = hytek_header_meta(HEADERLESS_TXT)
    assert meta['venue'] == 'Twin Brook'
    assert meta['meet'] == '2025 Southern Regional  XC Championships'


def test_looselist_three_digit_places_and_scores_block():
    # places >= 100 lose their leading space; the Team Scores block that
    # follows must not turn into rows (school "Average:")
    names = ['Gideon Walters', 'Ames Brook', 'Carl Dune', 'Dov Eton', 'Ed Fyfe',
             'Fay Gold', 'Gus Hale', 'Hal Ives', 'Ike Jones', 'Jo Kent']
    text = 'Boys 5k Run CC\n' + '\n'.join(
        f"{' ' if i < 100 else ''}{i} {n:24} 11 Portland   18:{i - 90:02d}.00"
        for i, n in zip(range(95, 105), names)) + \
        '\nTeam Scores\n1 Portland High School 75 10 12 16 18 19\nAverage: 17:45.74\n'
    res = LooseListParser().parse(text, 'x.htm', 'XC')
    rows = [r for e in res['events'] for r in e['results']]
    assert len(rows) == 10, len(rows)
    assert not any('Average' in (r.get('school') or '') for r in rows)


def test_proper_case():
    from backend.parsers.base import proper_case_name, proper_case_team
    assert proper_case_name('MCDONALD, Ryan') == 'McDonald, Ryan'
    assert proper_case_name("O'NEIL-SMITH, PAT") == "O'Neil-Smith, Pat"
    assert proper_case_name('KING III, Bob') == 'King III, Bob'
    assert proper_case_team('MT. ARARAT') == 'Mt. Ararat'
    assert proper_case_team('MDI') == 'MDI' and proper_case_team('Bates') == 'Bates'


def test_track_points_accounting():
    # "Eddies" (nickname) + the relay's full name = one official team
    raw = {'Eddies': 40.0, 'Edward Little High School': 10.0, 'Cony': 30.0}
    official = [{'team': 'Edward Little HS', 'score': 50.0},
                {'team': 'Cony High School', 'score': 30.0}]
    worst, aliases = qaqc._assign_by_points(raw, official)
    assert worst == 0.0 and aliases['Eddies'] == 'Edward Little HS', (worst, aliases)



# ---------------------------------------------------------------------------
# XC zero-failure round (2026-10): one fixture per distinct fix
# ---------------------------------------------------------------------------

def _verify(res, blocks):
    return qaqc.xc_verify_parsed({'events': res['events'], 'team_rankings': blocks})


# Junior Olympic export: the gender comes after the distance, a Year (birth
# year) and Avg Mile column, X-prefixed exhibition (unattached) finishers.
YOUTH = """\
 Brewer High School                                          Hy-Tek's Meet Manager
            2003 Region 1 USATF Junior Olympic XC Champs - 11/23/2003
                               Last Completed Event

Event 6  4k Run CC Youth Boys
==================================================================================
    Name                    Year Team                  Avg Mile     Finals  Points
==================================================================================
  1 Ari Quill                 89 Unattached LI           5:18.2     X13:11
  2 Bo Dace                   89 Bay Bullets             5:27.7      13:35    1
  3 Cy Erne                   89 Pal Cruisers            5:28.7      13:37    2
  4 Di Foss                   89 Bay Bullets             5:32.5      13:47    3
  5 Ed Gant                   89 Pal Cruisers            5:36.5      13:57    4
  6 Fy Holt                   90 Bay Bullets             5:38.0      14:01    5
  7 Gil Ivo                   89 Pal Cruisers            5:38.5      14:02    6
  8 Hal Jex                   89 Bay Bullets             5:39.1      14:03    7
  9 Ian Kell                  89 Pal Cruisers            5:39.4      14:04    8
 10 Jo Lusk                   89 Bay Bullets             5:40.2      14:06    9
 11 Kip Mott                  90 Pal Cruisers            5:40.4      14:07   10

                                   Team Scores
=================================================================================
Rank Team                      Total    1    2    3    4    5   *6   *7   *8   *9
=================================================================================
   1 Bay Bullets                  25    1    3    5    7    9
   2 Pal Cruisers                 30    2    4    6    8   10
"""


def test_late_gender_event_header_and_exhibition():
    res = Sub5ColumnParser('youthb.htm', text=YOUTH).parse()
    assert len(res['events']) == 1
    ev = res['events'][0]
    assert ev['gender'] == 'Boys' and ev['event'] == '4k Run CC Youth', ev
    r0 = ev['results'][0]
    assert r0['result'] == '13:11' and r0.get('exhibition') and r0['school'] == 'Unattached LI'
    assert ev['results'][1]['school'] == 'Bay Bullets' and ev['results'][1]['result'] == '13:35'
    assert _verify(res, parse_xc_team_scores(YOUTH))['status'] == 'verified'


# KVAC championship: per-class sections inside one event, places restart
# at 1; the Team Scores block is split the same way; a Mixed JV event
# splits by gender ("Class A Results - Women").
KVAC = """\
Event 3  Mixed 5k Run CC
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
Class A Results - Women
  1 Ames, Ann                 FR Alpha High          20:00.00    1
  2 Bean, Bea                 SO Beta High           20:10.00    2
  3 Cole, Cat                 JR Alpha High          20:20.00    3
  4 Dodd, Di                  SR Beta High           20:30.00    4
  5 Eddy, Em - V              FR Alpha High          20:40.00    5
  6 Fisk, Flo                 SO Beta High           20:50.00    6
  7 Gale, Gia                 JR Alpha High          21:00.00    7
  8 Hart, Hal                 SR Beta High           21:10.00    8
  9 Ince, Ivy                 FR Alpha High          21:20.00    9
 10 Jory, Jo                  SO Beta High           21:30.00   10
Class A Results - Men
  1 Kay, Kit                  FR Beta High           17:00.00    1
  2 Lamb, Lu                  SO Beta High           17:10.00    2
  3 Moss, Mo                  JR Alpha High          17:20.00    3
  4 Nash, Ned                 SR Beta High           17:30.00    4
  5 Orr, Oz                   FR Beta High           17:40.00    5
  6 Pike, Pat-1               SO Alpha High          17:50.00    6
  7 Quin, Q                   JR Beta High           18:00.00    7
  8 Rusk, Ray                 SR Alpha High          18:10.00    8
  9 Sams, Sy                  FR Alpha High          18:20.00    9
 10 Tull, Ty                  SO Alpha High          18:30.00   10

                                   Team Scores
=================================================================================
Rank Team                      Total    1    2    3    4    5   *6   *7   *8   *9
=================================================================================
Class A Results - Men
   1 Beta High School             19    1    2    4    5    7
   2 Alpha High School            36    3    6    8    9   10
Class A Results - Women
   1 Alpha High School            25    1    3    5    7    9
   2 Beta High School             30    2    4    6    8   10
"""


def test_class_sections_split_and_pair():
    from backend.scraper_v2 import _pair_xc_blocks
    res = Sub5ColumnParser('kvac04jv.htm', text=KVAC).parse()
    assert [(e['gender'], e.get('section'), len(e['results'])) for e in res['events']] == \
        [('Girls', 'Class A', 10), ('Boys', 'Class A', 10)], res['events']
    girls = res['events'][0]['results']
    assert girls[4]['athlete'] == 'Eddy, Em'          # "- V" tag dropped
    assert res['events'][1]['results'][5]['athlete'] == 'Pike, Pat'   # "-1" tag: kept row
    blocks = parse_xc_team_scores(KVAC)
    assert [(b['gender'], b['section']) for b in blocks] == [('Boys', 'Class A'), ('Girls', 'Class A')]
    _pair_xc_blocks(res['events'], blocks)
    assert [b['event_idx'] for b in blocks] == [1, 0]
    assert _verify(res, blocks)['status'] == 'verified'


# 2010 WMC: no "Event N", a bib-first ruler between the title and the rule
BIBFIRST = """\
Boys 3 Mile Run CC Varsity
      Comp#  Name                            School                           Time Points
=========================================================================================
    1   654  Ames, Al                        Fryeburg Academy             16:18.80
    2   861  Bean, Bo                        Waynflete School             16:25.00
    3   579  Cole, Cy                        Falmouth High School         16:28.00
    4   713  Dunn, Di                        Greely High School           16:57.00
    5   777  Eck, Ed                         Fryeburg Academy             17:11.00
"""


def test_bib_first_layout():
    res = Sub5ColumnParser('wmcvboys.htm', text=BIBFIRST).parse()
    rows = res['events'][0]['results']
    assert len(rows) == 5 and rows[0]['athlete'] == 'Ames, Al', rows[0]
    assert rows[0]['school'] == 'Fryeburg Academy' and rows[0]['result'] == '16:18.80'


def test_most_rows_parser_prefers_column_for_flat_hytek():
    from backend.scraper_v2 import _MostRowsParser
    from backend.parsers.column import ColumnStrategyParser
    from backend.parsers.hytek import HyTekSMAAParser
    r = _MostRowsParser([ColumnStrategyParser(), HyTekSMAAParser()]).parse(BIBFIRST, 'x.htm', 'XC')
    assert r['parser'] == 'ColumnStrategyParser' and len(r['events'][0]['results']) == 5


# Hy-Tek ties ("32" twice) whose team-place order is only in the points
# column; an individual entry with a blank points cell; A/B squads.
TIES = """\
Event 5  Girls 5k Run CC Class A
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Ames, Ann                    Alpha                 20:00.00    1
  2 Bean, Bea                    Beta                  20:10.00    2
  3 Cole, Cat                    Alpha                 20:20.00    3
  4 Dodd, Di                     Beta                  20:30.00    4
  5 Eddy, Em                     Alpha                 20:40.00    5
  6 Fisk, Flo                    Beta                  20:50.00    6
  7 Gale, Gia                    Alpha                 21:00.00    7
  8 Hart, Hal                    Beta                  21:10.00    8
  9 Ince, Ivy                    Beta                  21:15.00
  9 Jory, Jo                     Alpha                 21:20.00   10
  9 Kemp, Kai                    Beta                  21:20.00    9

                                   Team Scores
=================================================================================
Rank Team                      Total    1    2    3    4    5   *6   *7   *8   *9
=================================================================================
   1 Alpha                        26    1    3    5    7   10
   2 Beta                         29    2    4    6    8    9
"""


def test_tie_order_and_individual_entry():
    res = Sub5ColumnParser('ties.htm', text=TIES).parse()
    rows = res['events'][0]['results']
    assert [r.get('team_place') for r in rows] == [1, 2, 3, 4, 5, 6, 7, 8, None, 10, 9]
    blocks = parse_xc_team_scores(TIES)
    assert _verify(res, blocks)['status'] == 'verified'
    # losing a scorer still fails
    del rows[3]
    assert _verify(res, blocks)['status'] != 'verified'


def test_ab_squads_by_printed_places():
    rows = [{'athlete': f'R{i}', 'school': s, 'result': f'20:{i:02d}.00', 'place': i, 'team_place': tp}
            for i, (s, tp) in enumerate([('MTA', 1), ('MTA', 2), ('Morse', 3), ('MTA', 4), ('MTA', 5),
                                         ('MTA', 6), ('Morse', 7), ('MTA', 8), ('MTA', 9), ('MTA', 10),
                                         ('Morse', 11), ('Morse', 12), ('Morse', 13), ('MTA', 14)], 1)]
    block = {'kind': 'xc', 'gender': 'Boys', 'teams': [
        {'team': 'MTA HIGH SCHOOL A', 'score': 18.0, 'places': [1, 2, 4, 5, 6]},
        {'team': 'MORSE HIGH SCHOOL A', 'score': 46.0, 'places': [3, 7, 11, 12, 13]},
        {'team': 'MTA HIGH SCHOOL B', 'score': 49.0, 'places': [8, 9, 10, 14]}]}
    ev = {'event': '5k Run CC', 'gender': 'Boys', 'results': rows}
    v = qaqc.xc_verify_parsed({'events': [ev], 'team_rankings': [block]})
    assert v['status'] == 'verified', v
    # a gap in the printed places (a scorer lost) must fail
    del rows[3]
    assert qaqc.xc_verify_parsed({'events': [ev], 'team_rankings': [block]})['status'] != 'verified'


def test_checker_fillers_truncation_and_merged_spellings():
    # one team printed two ways ("Hall-Dale High Schoo" / "Hall-Dale High")
    schools = ['Alpha', 'Alpha', 'Beta', 'Hall-Dale High Schoo', 'Alpha', 'Beta', 'Alpha',
               'Hall-Dale High', 'Beta', 'Alpha', 'Beta', 'Hall-Dale High Schoo', 'Beta',
               'Hall-Dale High', 'Hall-Dale High Schoo']
    rows = [{'athlete': f'R{i}', 'school': s, 'result': f'20:{i:02d}.00', 'place': i}
            for i, s in enumerate(schools, 1)]
    merged = [dict(r, school='Hall-Dale High') for r in rows if r['school'].startswith('Hall')]
    places = qaqc._xc_team_places([dict(r, school='Hall-Dale High') if r['school'].startswith('Hall')
                                   else r for r in rows], 7, 5)
    assert len(merged) == 5 and places['Hall-Dale High'] == [4, 8, 12, 14, 15]
    block = {'kind': 'xc', 'gender': 'Boys', 'teams': [
        {'team': t, 'score': float(sum(v[:5])), 'places': v} for t, v in places.items()]}
    ev = {'event': '5k Run CC', 'gender': 'Boys', 'results': rows}
    assert qaqc.xc_verify_parsed({'events': [ev], 'team_rankings': [block]})['status'] == 'verified'
    # a fixed-width line that lost its last place ("... 33 34 3")
    blocks = parse_xc_team_scores("""
Event 2  Boys 5k Run CC
                                   Team Scores
   1 Alpha                        25    1    2    5    7   10   13   2
""")
    t = blocks[0]['teams'][0]
    assert t.get('truncated') and t['places'] == [1, 2, 5, 7, 10, 13], t
    # filler places for a short team ("1 2 3 16 16") are not runners
    short = {'kind': 'xc', 'gender': 'Boys', 'teams': [{'team': 'X', 'score': 38.0, 'places': [1, 2, 3, 16, 16]}]}
    rows2 = [{'athlete': f'Q{i}', 'school': 'X' if i < 4 else f'S{i}', 'result': f'19:{i:02d}.0', 'place': i}
             for i in range(1, 16)]
    assert qaqc._xc_verify_block(short, rows2)['status'] == 'verified'


# XCRun: girls page 2 (DNF only) then the boys race; ages not grades;
# PTS column; distance from time / PACE; junior-high meet level.
XCRUN_TWO = """\
                                       EDWARD LITTLE TEST MEET
  RACE ID: ELXC-1                                       GIRLS
                                              OFFICIAL RESULTS
PLC BIB     PTS              NAME                           TEAM                  TIME     PACE
  1    83     1    ANN AMES                   16   EL                         :19:07.7      6:10
  2    70     2    BEA BEAN                   15   MT ARARAT                  :20:44.3      6:41
  3    75     3    CAT COLE                   17   EL                         :21:28.7      6:55
  4    85     4    DI DODD                     0   MT ARARAT                  :21:49.2      7:02
  5   103     5    EM EDDY                     0   EL                         :21:57.5      7:05
  6    92     6    FLO FISK                    0   MT ARARAT                  :22:49.1      7:21
                                       EDWARD LITTLE TEST MEET
  RACE ID: ELXC-1                                       GIRLS
                                              OFFICIAL RESULTS
PLC BIB     PTS              NAME                           TEAM                  TIME
DNF   100     0    GIA GALE                    0   EL                         :   : 0.0
                                       EDWARD LITTLE TEST MEET
                                                                  BOYS
                                              OFFICIAL RESULTS
PLC BIB   PTS        NAME               TEAM              TIME
 1    7    1    HAL HART             MT ARARAT         :17:38.9
 2   23    2    IAN INCE             MT ARARAT         :17:51.7
 3    5    3    JO JORY              EL                :17:53.7
"""


def test_xcrun_race_split_ages_and_distance():
    res = XCRunParser().parse(XCRUN_TWO, 'elxc2018-2.pdf', 'XC')
    assert [(e['gender'], len(e['results'])) for e in res['events']] == [('Girls', 7), ('Boys', 3)]
    g = res['events'][0]
    assert (g['results'][-1]['athlete'], g['results'][-1]['result']) == ('Gia Gale', 'DNF')   # the DNF page joins its race
    assert g['event'] == '5k Run CC', g['event']            # 19:07.7 / 6:10 per mile
    assert all(r['grade'] == '' for r in g['results'])      # 15-17 = ages
    assert g['results'][0]['team_place'] == 1 and g['results'][0]['place'] == 1


XCRUN_JH = """\
                                      BRUNSWICK JUNIOR HIGH XC
 RACE ID: 20180918-1                              GIRLS RACE
                                             OFFICIAL RESULTS
PLC BIB    PTS              NAME                         TEAM                    TIME     PACE
 1   389     1    ZOE ADAMS                   8   BRUNSWICK                   :13:18.4     7:23
 2   374     2    KAY BELL                    7   BRUNSWICK                   :13:38.1     7:34
 3   362     3    GEN COLE                    7   MT ARARAT                   :13:50.5     7:41
 3   363     3    LIV DOW                     6   MT ARARAT                   :13:50.5     7:41
 5   388     5    HAN EVE                     8   BRUNSWICK                   :14:00.7     7:47
"""


def test_xcrun_junior_high_grades_distance_and_ties():
    res = XCRunParser().parse(XCRUN_JH, 'Girls-Results-9-18-18-1.pdf', 'XC')
    ev = res['events'][0]
    assert res.get('meet_level') == 'ms'
    assert ev['event'] == '1.8 Mile Run CC', ev['event']
    assert [r['grade'] for r in ev['results']] == ['8', '7', '7', '6', '8']
    assert len(ev['results']) == 5                          # tied place 3 kept twice


# Spreadsheet export: two sheets (boys, girls) each First | Last | School |
# Time, a summary sheet repeating the rows, a constant "TIME OUT" column.
SHEETS = """<html><body>
<h1>Sheet 1: <em>Ind. Boys</em></h1>
<table>
<tr><td>Place</td><td>First</td><td>Last</td><td>School</td><td>Time Out</td><td>Time</td></tr>
<tr><td>1</td><td>Jeremy</td><td>Sands</td><td>Fal</td><td>0:00:00</td><td>17:08</td></tr>
<tr><td>2</td><td>John</td><td>Auer</td><td>Fal</td><td>0:00:00</td><td>17:30</td></tr>
<tr><td>3</td><td>Benjamin</td><td>Wyman</td><td>Lew</td><td>0:00:00</td><td>17:35</td></tr>
<tr><td>4</td><td>Michael</td><td>Piers</td><td>Lew</td><td>0:00:00</td><td>0:17:38</td></tr>
</table>
<h1>Sheet 2: <em>Ind. Girls</em></h1>
<table>
<tr><td>Place</td><td>First</td><td>Last</td><td>School</td><td>Time</td></tr>
<tr><td>1</td><td>Sarah</td><td>Pasch</td><td>Fal</td><td>19:03</td></tr>
<tr><td>2</td><td>Emily</td><td>Teklu</td><td>Lew</td><td>19:33</td></tr>
<tr><td>3</td><td>Jessica</td><td>Wynn</td><td>Fal</td><td>19:58</td></tr>
</table>
<h1>Sheet 3: <em>Summary</em></h1>
<table>
<tr><td>1</td><td>Jeremy</td><td>Sands</td><td>Fal</td><td>17:08</td></tr>
<tr><td>2</td><td>John</td><td>Auer</td><td>Fal</td><td>17:30</td></tr>
<tr><td>3</td><td>Benjamin</td><td>Wyman</td><td>Lew</td><td>17:35</td></tr>
</table>
</body></html>"""


def test_spreadsheet_sheets_first_last_and_constant_columns():
    from backend.parsers.spreadsheet import SpreadsheetTableParser
    res = SpreadsheetTableParser().parse(SHEETS, 'meet.html', 'XC')
    assert [(e['gender'], len(e['results'])) for e in res['events']] == [('Boys', 4), ('Girls', 3)]
    b = res['events'][0]['results']
    assert b[0] == {'athlete': 'Sands, Jeremy', 'school': 'Fal', 'result': '17:08',
                    'grade': '', 'type': 'Finals', 'place': 1}, b[0]      # (the Place column, read)
    assert b[3]['result'] == '17:38'                        # 0:17:38 h:mm:ss


def test_event_gender_fixes_and_sibling_drop(tmp=None):
    import json, tempfile
    from backend.scraper_v2 import (fix_event_gender_from_label, fix_event_gender_from_names,
                                    drop_sibling_gender_events)
    data = {'events': [{'event': '3k Run CC 9-10 Division Boys', 'gender': 'Girls', 'results': []}]}
    fix_event_gender_from_label(data)
    assert data['events'][0]['gender'] == 'Boys'
    names = ['Ian Moss', 'Luca Reed', 'Cameron Holt', 'John Ames', 'Peter Bell', 'Ryan Cole',
             'Kevin Dodd', 'Thomas Eck', 'Mark Fisk']
    data = {'events': [{'event': '5K Cross Country', 'gender': 'Girls',
                        'results': [{'athlete': n} for n in names]}]}
    fix_event_gender_from_names(data)
    assert data['events'][0]['gender'] == 'Boys' and data['events'][0]['gender_from_names']
    d = tempfile.mkdtemp()
    for fn in ('falmouthboys_august26.html', 'falmouthgirls_august26.html'):
        open(os.path.join(d, fn), 'w').close()
    data = {'events': [{'event': 'x', 'gender': 'Boys', 'results': [{}] * 6},
                       {'event': 'x', 'gender': 'Girls', 'results': [{}] * 6},
                       {'event': 'x', 'gender': 'Girls', 'results': [{}]}], 'team_rankings': []}
    drop_sibling_gender_events(data, os.path.join(d, 'falmouthboys_august26.html'))
    # the sibling's whole race goes; a stray girl in the boys' race stays
    assert [e['gender'] for e in data['events']] == ['Boys', 'Girls']


# Page 2 of a Hy-Tek PDF: the column positions drift right, so the page-1
# ruler slices marks; a long name pushes year and school over; the event
# header repeats without the "...." continuation mark.
DRIFT = """\
  Event 3   Boys 3.1 Mile Run CC VARSITY
=======================================================================
    Name                    Year School                   Finals Points
=======================================================================
  1 Al Ames                   JR Orono High School     17:33.04    1
  2 Bo Bean                   JR Caribou High School   17:38.75    2
  3 Cy Cole                   SR Orono High School     17:46.57    3
  4 Di Dunn                   SR Caribou High School   17:56.31    4
  5 Ed Eck                    SO Orono High School     18:00.30    5
  6 Nicholas Dieffenbacher-Krall FR Caribou High School  18:10.30    6
Event 3    Boys 3.1 Mile Run CC VARSITY
  7 Fy Fisk                        SR Orono High School          18:20.23       7
  8 Gil Gale                       SR Caribou High School        18:30.58       8
  9 Hal Hart                       SR Orono High School          18:40.55       9
 10 Ian Ince                       JR Caribou High School        18:50.55      10
"""


def test_page_drift_overflow_and_split_header():
    res = Sub5ColumnParser('ot.pdf', text=DRIFT).parse()
    assert len(res['events']) == 1, [len(e['results']) for e in res['events']]
    rows = res['events'][0]['results']
    assert len(rows) == 10
    assert rows[5]['athlete'] == 'Nicholas Dieffenbacher-Krall' and rows[5]['school'] == 'Caribou High School'
    assert rows[5]['grade'] == 'FR'
    assert rows[6]['result'] == '18:20.23' and rows[6]['school'] == 'Orono High School'
    assert [r['team_place'] for r in rows] == list(range(1, 11))


UNTIMED = """\
Event 2  Boys 1 Mile Run CC 6TH
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Chrimes, Luke                Wells
  2 Mann, Blake               FR York Middle School                1
  3 Stauble, Harper              Kittery                           2
  4 Fitz, Van                    Kittery                           3
  5 McKellar, Wyatt              Kennebunk
  6 Legere, Cale                 York Middle School                4
"""


def test_untimed_race_rows():
    res = Sub5ColumnParser('Results-F1.htm', text=UNTIMED).parse()
    rows = res['events'][0]['results']
    assert len(rows) == 6 and rows[1] == {'athlete': 'Mann, Blake', 'school': 'York Middle School',
                                          'result': '', 'grade': 'FR', 'type': 'Finals',
                                          'place': 2, 'team_place': 1}, rows[1]


RACETAB = """\
                    Varsity Boys Three Mile Run Finals
==========================================================================
    Name                      Yr Team                           Time   Pts
==========================================================================
  1 Tim Ames                     Falmouth                   16:12.00     1
  2 Tom Bean                     Cape Elizabeth             16:19.00     2
  3 Jon Cole                     Falmouth                   16:50.00     3

                 Varsity Boys Three Mile Run Team Scores
==========================================================================
                   Varsity Girls Three Mile Run Finals
==========================================================================
    Name                      Yr Team                           Time   Pts
==========================================================================
  1 Kel Dodd                  12 Cape Elizabeth             19:40.00     1
  2 Meg Eck                      Falmouth                   20:19.00     2
  3 Emma Fisk                    Cape Elizabeth             20:51.00     3
"""


def test_racetab_headers_and_number_words():
    res = Sub5ColumnParser('cape_sept3.html', text=RACETAB).parse()
    assert [(e['gender'], e['event'], len(e['results'])) for e in res['events']] == \
        [('Boys', '3 Mile Run Varsity', 3), ('Girls', '3 Mile Run Varsity', 3)], res['events']


ALUMNI = """\
  Event 1 Mixed 2.7 Mile Run CC
=======================================================================
    Name                     Age Team                    Finals Points
=======================================================================
  1 Teanne Ewings            W12 ghca                  12:05.10
  2 Thomas Beck              M40 Beck Strong           13:31.70
  3 Leanne Ross              W13 ghca                  14:44.10
  4 Dylan Marr               M18 Dark Tag              15:27.90
  5 Jamie Bell               M   Bells                 18:39.20
"""


def test_mixed_race_split_by_sex_cell():
    res = Sub5ColumnParser('alumni.pdf', text=ALUMNI).parse()
    assert [(e['gender'], [r['athlete'] for r in e['results']]) for e in res['events']] == [
        ('Girls', ['Teanne Ewings', 'Leanne Ross']),
        ('Boys', ['Thomas Beck', 'Dylan Marr', 'Jamie Bell'])], res['events']
    assert res['events'][0]['results'][0]['school'] == 'ghca'


def test_meet_report_team_place_suffix_and_quotes():
    text = MEET_REPORT.replace('SR Alpha High School          1     16:24',
                               'SR Alpha High School (1)      1     16:24').replace(
        'BAKER, Bo   ', 'O"DEA, Bo   ')
    res = MeetReportParser().parse(text, 'x.pdf', 'XC')
    rows = res['events'][0]['results']
    assert rows[0]['school'] == 'Alpha High School' and rows[0]['team_place'] == 1
    assert rows[1]['athlete'] == "O'Dea, Bo", rows[1]


def test_scores_block_bare_results_split():
    blocks = parse_xc_team_scores("""
                                    Team Scores
Results
   1 Bangor Christian Schools     38    3    5    8    9   13   20
   2 Orono High School            54    2    4   10   16   22   26
Results
   3 Lee Academy                 107   12   17   23   25   30   31
Results
   1 Caribou High School          41    4    5    8   10   14   22   28
   2 Ellsworth High School        46    1    9   11   12   13   16   18
""")
    assert [[t['team'] for t in b['teams']] for b in blocks] == [
        ['Bangor Christian Schools', 'Orono High School', 'Lee Academy'],
        ['Caribou High School', 'Ellsworth High School']]


def test_normalize_grade_middle_school():
    from backend.parser import normalize_grade
    assert [normalize_grade(g) for g in ('6', '7', '8t', '8th', '16', 'Jr', '4')] == \
        ['6', '7', '8', '8', '', 'JR', '']



# ---------------------------------------------------------------------------
# Long-tail layouts (zero-error round 2)

def _rows(res, i=0):
    return res['events'][i]['results']


def test_ruler_table_columns_and_sex_split():
    """RunScore "=====" ruler: columns cut by the ruler; a co-ed list with a
    sex column becomes a Girls and a Boys race; distance from the title."""
    from backend.parsers.rulertable import RulerTableParser
    text = (
        "                 County Middle School XC Festival\n"
        "                              2 Miles\n"
        "Place TmPl No.  Name                          G School                    Mtime\n"
        "===== ==== ==== ============================= = ========================= =====\n"
        "    1    1  738 ANDREW WILSOM                 M BRUNSWICK MIDDLE SCHOOL   12:35\n"
        "    2    1  691 CLARA JACKMOND                F BRUNSWICK MIDDLE SCHOOL   13:24\n"
        "    3    2  692 PETER JACKMOND                M FALMOUTH MIDDLE SCHOOL    13:30\n")
    res = RulerTableParser(None).parse(text, 'festival.htm', 'XC')
    by_g = {e['gender']: e for e in res['events']}
    assert by_g['Boys']['event'] == '2 Mile Run CC', by_g['Boys']['event']
    assert [r['place'] for r in by_g['Boys']['results']] == [1, 3]
    assert by_g['Girls']['results'][0]['athlete'] == 'Clara Jackmond'
    assert by_g['Boys']['results'][0]['team_place'] == 1


def test_easter_team_table_block():
    """Randy Easter pages: the team table lists every team's scoring places,
    paired to the race (event_idx 0); distance read off time / pace."""
    from backend.parsers.easter import EasterParser
    text = (
        "Leavitt Boys / Sept. 14, 2007 / Sunny Results by Randy Easter\n"
        "PLACE  TEAM       POINTS  PLACES OF FINISHERS     AVG. TIME  SPREAD\n"
        "  1   Mt. Blue      15    1    2    3    4    5   18:08   2:01\n"
        "  2   Leavitt       40    6    7    8    9   10   19:08   2:01\n"
        "      PLACE SCORE     FINISHER          TIME    PACE        TEAM\n"
        + ''.join(f"  {300 + k}  {k}  {k}  Runner{chr(65 + k)} Smith   {16 + k}:00   {5 + k // 10}:{(k * 7) % 60:02d}  "
                  f"{'Mt. Blue' if k <= 5 else 'Leavitt'}\n" for k in range(1, 11)))
    res = EasterParser(None).parse(text, 'leavittboys.htm', 'XC')
    assert res['events'][0]['gender'] == 'Boys'
    assert len(_rows(res)) == 10 and _rows(res)[0]['team_place'] == 1
    b = res['team_rankings'][0]
    assert b['event_idx'] == 0 and b['teams'][0]['places'] == [1, 2, 3, 4, 5]


def test_header_table_implicit_place_finish_and_dotted_times():
    """Sheets with no place header ("First Name Last Name School TIME"),
    a FINISH place column beside TIME, and minutes.seconds typed with dots."""
    from backend.parsers.headertable import HeaderTableParser
    h = HeaderTableParser(None)
    a = ("            First Name Last Name          School               TIME\n"
         "       1    Jilly       Richards          Edward Little      12:29:00\n"
         "       2    Molly       McGrain           Maranacook         12:51:00\n"
         "       3    Kara        Cullen            Mt. Blue           12:58:00\n")
    r = h.parse(a, 'relaysgirls.pdf', 'XC')
    assert [(x['place'], x['athlete'], x['result']) for x in _rows(r)][:2] == [
        (1, 'Richards, Jilly', '12:29'), (2, 'McGrain, Molly', '12:51')], _rows(r)
    b = ("FINISH      ATHLETE                 SCHOOL        TIME         SCORES\n"
         "          1 Erin Jensen             Waterville           10.02 Carrabec 53\n"
         "          2 Bria Lespere            Carrabec             10.51 Sandy River 54\n"
         "          3 Jade Grey               Lawrence              11.3 Waterville 67\n")
    r = h.parse(b, 'msgirls.pdf', 'XC')
    assert [(x['athlete'], x['school'], x['result']) for x in _rows(r)] == [
        ('Erin Jensen', 'Waterville', '10:02'), ('Bria Lespere', 'Carrabec', '10:51'),
        ('Jade Grey', 'Lawrence', '11:30')], _rows(r)


def test_header_table_fixed_width_wrap_and_side_by_side():
    """Hy-Tek individual report: names run into the school (one space or
    none), long names wrap the row; and two lists side by side that both
    start at 1 are two races, gendered by the titles over them."""
    from backend.parsers.headertable import HeaderTableParser
    h = HeaderTableParser(None)
    a = (" Place   Name     Year   School                                                 Final        Points\n"
         "   1     Erin Jensen     Waterville Junior High School                      10:32.40            1\n"
         "   2     Regan Billings Skowhegan Middle School                             13:56.25            2\n"
         "   3     Elizabeth Morrisset\n"
         "                         Waterville Junior High School                      14:16.88            3\n"
         "   4     Miranda SullivanWaterville Junior High School                      16:35.34            4\n")
    r = h.parse(a, 'msgirls_oct12.pdf', 'XC')
    got = [(x['athlete'], x['school'], x.get('team_place')) for x in _rows(r)]
    assert got == [('Erin Jensen', 'Waterville Junior High School', 1),
                   ('Regan Billings', 'Skowhegan Middle School', 2),
                   ('Elizabeth Morrisset', 'Waterville Junior High School', 3),
                   ('Miranda Sullivan', 'Waterville Junior High School', 4)], got
    b = ("  Girls Results                                     Boys Results\n"
         "  Name                 School      Time             Name                  School      Time\n"
         " 1 Rhia LaPlant        Skowhegan      22:10:00    1 Eben Hodgkin          EA           16:32:00\n"
         " 2 Marisa Bovey        EA             22:33:00    2 Jarod Lenfast         EA           18:48:00\n"
         " 3 Tess Morin          MCI            23:01:00    3 Sam Gachaga           MCI          18:50:00\n"
         "                                                  4 Ted Wiles             EA           19:02:00\n")
    r = h.parse(b, 'erskine.pdf', 'XC')
    assert [(e['gender'], len(e['results'])) for e in r['events']] == [('Girls', 3), ('Boys', 4)], r['events']


def test_xclist_columns_pages_and_typed_times():
    """Hand-typed lists: a girls' title heading the right column of a
    two-column page; a race continued over a page break under its title
    again; "20;03" and "23:07:00" times; team code first ("M-W  J. Pierce")."""
    from backend.parsers.xclist import XCListParser
    x = XCListParser(None)
    left = [f"  {k} Runner{chr(64 + k)}, Bob      Y {17 + k // 3}:{(k * 7) % 60:02d}" for k in range(1, 10)]
    right = ["", "GIRLS' RESULTS", ""] + [f"  {k} Lady{chr(64 + k)}, Ann     T {22 + k}:1{k}" for k in range(1, 7)]
    page = ["BOYS' RESULTS"] + [l.ljust(40) + (right[i] if i < len(right) else '') for i, l in enumerate(left)]
    r = x.parse('\n'.join(page), 'meet.pdf', 'XC')
    assert [(e['gender'], len(e['results'])) for e in r['events']] == [('Boys', 9), ('Girls', 6)], r['events']
    text = ("Boys\n" + ''.join(f"{k}. Runner{chr(64 + k)}  Gorham   {16 + k}:{10 + k}\n" for k in range(1, 6))
            + "\fBoys\n" + ''.join(f"{k}. Runner{chr(64 + k)}  Gorham   {16 + k}:{10 + k}\n" for k in range(6, 9)))
    r = x.parse(text, 'gorham.pdf', 'XC')
    assert len(r['events']) == 1 and len(_rows(r)) == 8
    text = ("Place  Points  Team   Name           Time\n"
            " 1      1       W     A. Hororr      16:52\n"
            " 2      2      M-W    J. Pierson     16;54\n"
            " 3      3      NYA    E. Kendal      17:06:00\n"
            " 4      4      NYA    C. Regin       17:48\n"
            " 5      5       W     J. Espey       17:51\n")
    r = x.parse(text, 'nyaboys.pdf', 'XC')
    assert [(q['athlete'], q['school'], q['result']) for q in _rows(r)][:3] == [
        ('A. Hororr', 'W', '16:52'), ('J. Pierson', 'M-W', '16:54'), ('E. Kendal', 'NYA', '17:06')], _rows(r)


def test_xclist_relay_totals_and_name_team_cells():
    """Relay meets: the teams' combined times are no runners; the legs'
    "Name, Team" cells split at the comma."""
    from backend.parsers.xclist import XCListParser
    text = ("2006 SMAA Relays\n"
            "       Girls Team Results            Girls Indiv. Results\n"
            "      Team         Time              Name,Team Time\n"
            "1.     Scarboro         49:47   1. Jessemin, Scarboro            8:47\n"
            "2.     McAuly           53:06   2. Pagani, Bonny Eagle           9:20\n"
            "3.     Kennebunk        53:26   3. Saldana, Scarboro             9:31\n"
            "4.     Cheverus         54:12   4. Lemay, Thornton Academy       9:40\n"
            "5.     Westbrook        56:14   5. Groth, Cheverus               9:52\n")
    r = XCListParser(None).parse(text, 'smaarelaysteam.pdf', 'XC')
    assert len(r['events']) == 1, r['events']
    assert [(q['athlete'], q['school']) for q in _rows(r)][:2] == [('Jessemin', 'Scarboro'), ('Pagani', 'Bonny Eagle')]


def test_direct_athletics_college_results():
    from backend.parsers.directathletics import DirectAthleticsParser
    text = (
        "Brewer Timing Services                                   DirectAthletics MeetPro\n"
        "                     State Cross-Country Championship\n"
        "Women's 5000 Meters\n"
        "   1 Bates                     15       18:00      1:30:00      0:20.0   1    2    3    4    5\n"
        "   2 Colby                     40       19:00      1:35:00      0:20.0   6    7    8    9   10\n"
        "==========================================================================================\n"
        "  Pl Athlete                 Yr Team                      Score       Time  Avg. Mile    Avg. kM\n"
        "==========================================================================================\n"
        + ''.join(f"  {k:2d} {'RUNNER, Ann' + chr(64 + k):23s} SO {'Bates' if k <= 5 else 'Colby':25s}{k:5d}   "
                  f"{17 + k // 2}:{10 + k}.00     5:40.0     3:30.0\n" for k in range(1, 11))
        + "  -- LATE, Kim                FR Colby                                 DNS        ---        ---\n")
    r = DirectAthleticsParser(None).parse(text, 'Womens-State.txt.htm', 'XC')
    ev = r['events'][0]
    assert ev['gender'] == 'Girls' and ev['event'] == '5k Run CC' and len(ev['results']) == 10
    assert ev['results'][0]['athlete'].startswith('Runner, Ann') and ev['results'][0]['grade'] == 'SO'
    assert ev['results'][0]['team_place'] == 1 and ev['results'][0]['school'] == 'Bates'
    assert r['team_rankings'][0]['teams'][1]['places'] == [6, 7, 8, 9, 10]


def test_team_place_grid_blocks():
    """Team scores printed as a grid of places ("1st 14 1 5 / TOTAL"),
    one column per team; a team name may run one space into the next."""
    from backend.parsers.teamgrid import team_grid_blocks
    text = (
        "PLACE   NAME            SCHOOL        TIME            TEAM SCORES\n"
        "1       Southerd        Gorham        18:41    SCHOOL Gorham Bonny Eagle   Cheverus\n"
        "2       Foshey          Cheverus      18:57    1st    1       5            2\n"
        "3       Fostor          Gorham        18:59    2nd    3       6            4\n"
        "4       Dundes          Cheverus      19:00    3rd    7       15           10\n"
        "5       Swet            Bonny Eagle   19:15    4th    8       18           12\n"
        "6       Hugo            Bonny Eagle   19:33    5th    9       19           14\n"
        "7       Colett          Gorham        19:42\n"
        "8       Rossignal       Gorham        19:55    TOTAL   28     63           42\n")
    b = team_grid_blocks(text, 'Boys')
    assert len(b) == 1 and b[0]['gender'] == 'Boys'
    assert [(t['team'], t['places']) for t in b[0]['teams']] == [
        ('Gorham', [1, 3, 7, 8, 9]), ('Cheverus', [2, 4, 10, 12, 14]), ('Bonny Eagle', [5, 6, 15, 18, 19])]


def test_xcrun_oa_location_layout_sections():
    """XCRun "PLC NAME LOCATION BIB OA-PLC TEAM TIME BEHIND" pages split by
    "HSG - H.S. GIRLS" sections; a one-runner wheelchair section printed
    last does not take the race's team-score page."""
    text = (
        "  OFFICIAL RESULTS\n  TRIPP MIDDLE SCHOOL\n  BOYS RACE                                09/28/2017\n"
        "                                                  OA\n"
        "PLC     NAME                 LOCATION      BIB    PLC TEAM                    TIME            BEHIND\n"
        "\n                         MSB - MIDDLE SCHOOL BOYS\n"
        + ''.join(f" {k}    RUNNER NUMBER{chr(64 + k)}                      {200 + k}     {k} "
                  f"{'BRUNSWICK' if k % 2 else 'AUBURN':20s}:1{k}:08.8        : 1:14.0\n" for k in range(1, 9))
        + "\n                         WCH - Wheelchair Divison\n"
          "  1   ROLLING RUNNER                        253     9 TRIPP               :20:01.6        :    : 0.0\n"
          "\n 09/28/2017                              BOYS RACE\n"
          "        Place TEAM              Points     SCORES                                    Ave Time       Spread\n"
          "          1   BRUNSWICK             25      1      3     5         7      9           :12:27         2:01\n")
    r = XCRunParser(None).parse(text, 'TrippBoysResults.pdf', 'XC')
    assert [len(e['results']) for e in r['events']] == [8, 1], r['events']
    assert r['events'][0]['results'][0]['athlete'] == 'Runner Numbera' or \
        r['events'][0]['results'][0]['athlete'].lower() == 'runner numbera'
    assert r['team_rankings'][0]['event_idx'] == 0


def test_spreadsheet_block_split_under_race_heading():
    """An Excel sheet with VARSITY GIRLS | VARSITY BOYS side by side and the
    JV races below under "JV girls" / "JV boys": four races, each gendered
    by the heading over its columns."""
    from backend.parsers.spreadsheet import SpreadsheetTableParser
    def tr(cells):
        return '<tr>' + ''.join(f'<td>{c}</td>' for c in cells) + '</tr>'
    rows = [tr(['', 'VARSITY GIRLS', '', '', '', '', 'VARSITY BOYS', '', '']),
            tr(['place', 'name', 'school', 'time', '', 'place', 'name', 'school', 'time'])]
    sch = ['matt', 'Schenck', 'La', 'Stearns', 'PCHS']
    for k in range(1, 5):
        rows.append(tr([k, f'Ann {chr(64 + k)}lder', sch[k], f'2{k}:00', '', k, f'Bob {chr(64 + k)}lder', sch[k - 1], f'1{k + 5}:00']))
    rows.append(tr(['JV girls', '', '', '', '', 'JV boys', '', '', '']))
    rows.append(tr(['place', 'name', 'school', 'time', '', 'place', 'name', 'school', 'time']))
    for k in range(1, 4):
        rows.append(tr([k, f'Cat {chr(64 + k)}lden', sch[k + 1], f'22:{k}0', '', k, f'Dan {chr(64 + k)}lden', sch[k], f'17:{k}5']))
    html = '<html><body><table>' + ''.join(rows) + '</table></body></html>'
    r = SpreadsheetTableParser(None).parse(html, 'lynxinvitational.htm', 'XC')
    got = sorted((e['gender'], len(e['results'])) for e in r['events'])
    assert got == [('Boys', 3), ('Boys', 4), ('Girls', 3), ('Girls', 4)], got


def test_spreadsheet_keeps_text_excel_hid_in_a_span():
    """Excel hides the overflow of a narrow cell: "McElwai<span
    style='display:none'>n</span>" is McElwain, not McElwai."""
    from backend.parsers.spreadsheet import SpreadsheetTableParser
    def tr(cells):
        return '<tr>' + ''.join(f'<td>{c}</td>' for c in cells) + '</tr>'
    rows = [tr(['place', 'name', 'school', 'time'])]
    sch = ['Ells', 'Bucks', 'MDI', 'GSA']
    for k in range(1, 5):
        rows.append(tr([k, f"{chr(64 + k)}nn McElwai<span style='display:none'>n</span>", sch[k - 1], f'1{k + 5}:00']))
    html = '<html><body><table>' + ''.join(rows) + '</table></body></html>'
    r = SpreadsheetTableParser(None).parse(html, 'ellsworthboysvarsity.htm', 'XC')
    names = [x['athlete'] for e in r['events'] for x in e['results']]
    assert names == [f'{chr(64 + k)}nn McElwain' for k in range(1, 5)], names


def test_late_gender_division_header_and_mile_typo():
    """USATF JO Hy-Tek: "2000 Meter Run CC 8 & Under Division Girls" with no
    "Event N"; a meet report's "5000 Miles" is 5,000 m."""
    text = ("2000 Meter Run CC 8 & Under Division Girls\n"
            "===================================================================================\n"
            "    Name                    Year Team                    Seed     Finals  H# Points\n"
            "===================================================================================\n"
            "Results - Women\n"
            "  1 Lindon, Bree              07 New York Nov                    7:21.91   1\n"
            "  2 Flake, Emma               07 Scarborough                     7:48.38   1\n"
            "  3 Simon, Dani               08 Foundation T                    7:50.09   1\n")
    r = Sub5ColumnParser('jo.htm', text='<pre>' + text + '</pre>').parse()
    ev = r['events'][0]
    assert ev['gender'] == 'Girls' and ev['event'].startswith('2000 Meter Run CC'), ev['event']
    assert len(ev['results']) == 3
    from backend.parsers.meetreport import _event_name
    assert _event_name('5000 Miles (8046.7 Kilometers)', '').startswith('5k'), _event_name('5000 Miles (8046.7 Kilometers)', '')


def test_post_processing_relays_duplicates_and_name_order():
    """Two-runner relays are relay events; a race re-listed by age group is
    dropped (block indices kept); a "Surname Given" list is read from its
    last word for gender; a partly suffixed mixed list splits by suffix,
    then names, the rest Mixed."""
    from backend.scraper_v2 import (drop_relay_team_totals, drop_duplicate_events,
                                    split_mixed_by_names)
    from backend.parsers.namegender import last_first_order, gender_evidence
    data = {'events': [{'event': '1.5 Mile Run CC', 'gender': 'Boys', 'results': [
        {'athlete': f'smith{k} / JONES{k}', 'school': 'MSSM', 'result': f'19:{k:02d}'} for k in range(6)]}]}
    drop_relay_team_totals(data, 'Houlton Relays', 'HoultonRelayResults.pdf')
    assert data['events'][0]['is_relay'] and data['events'][0]['event'].endswith('Relay')
    full = [{'athlete': f'Runner{k}, Al', 'result': f'1{k}:00'} for k in range(8)]
    data = {'events': [{'event': 'Age 15-16', 'gender': 'Girls', 'results': full[:4]},
                       {'event': '5k 15-18', 'gender': 'Girls', 'results': full}],
            'team_rankings': [{'kind': 'xc', 'event_idx': 1, 'teams': []}]}
    drop_duplicate_events(data)
    assert [e['event'] for e in data['events']] == ['5k 15-18'] and data['team_rankings'][0]['event_idx'] == 0
    rows = [{'athlete': n} for n in ['Ek Josephine', 'Fortin Heidi', 'Horne Lily', 'Lorrey Amelia',
                                     'Chidsey Ellie', 'Mayone Sophia']]
    assert last_first_order(rows) and gender_evidence(rows)[1] >= 5
    names = ['John', 'Mary', 'Peter', 'Sarah', 'Michael', 'Emily', 'David', 'Hannah'] * 3 + ['Zzyx'] * 2
    data = {'events': [{'event': 'Mixed 4k Run CC', 'gender': 'Mixed',
                        'results': [{'athlete': f'{n} Smith', 'result': f'1{k % 10}:00'} for k, n in enumerate(names)]}]}
    split_mixed_by_names(data)
    got = sorted((e['gender'], len(e['results'])) for e in data['events'])
    assert got == [('Boys', 12), ('Girls', 12), ('Mixed', 2)], got
    assert len({e['combined_race'] for e in data['events']}) == 1



def test_header_table_rosters_bib_and_clock_hundredths():
    """"Count | Last | First | Grade | B/G | Team | Bib # | Race Time" pages:
    the roster by bib (times in no order) is dropped, the finish list kept and
    split by the B/G column; "Finish Order  BIB#" and 19:01:18 (mm:ss:hh)."""
    from backend.parsers.headertable import HeaderTableParser
    h = HeaderTableParser(None)
    hdr = "Count     Last Name           First Name    Grade   B/G     Team       Bib #   Race Time\n"
    roster = [("Brown", "Al", 10, "Boys", 101, "22:15.1"), ("Cumming", "Cal", 11, "Boys", 105, "16:57.0"),
              ("Dees", "Hay", 12, "Boys", 106, "23:21.8"), ("Fey", "Nol", 9, "Boys", 107, "18:45.3"),
              ("Hend", "Reed", 12, "Boys", 108, "16:58.7"), ("Lehm", "Jo", 12, "Boys", 110, "17:13.7")]
    def rows(rs):
        return ''.join(f"  {k + 1:<9} {a:<19} {b:<13} {g:<7} {x:<7} Gorham     {bib:<7} {t}\n"
                       for k, (a, b, g, x, bib, t) in enumerate(rs))
    fin = sorted(roster, key=lambda r: r[5]) + [("Loran", "Liz", 11, "Girls", 120, "20:44.5"),
                                                  ("Cum", "Rachel", 10, "Girls", 121, "20:46.4"),
                                                  ("Libb", "Tess", 9, "Girls", 122, "21:27.4")]
    text = hdr + rows(roster) + "\nRunners\n" + hdr + rows(fin)
    r = h.parse(text, 'meet.pdf', 'XC')
    got = [(e['gender'], [x['athlete'] for x in e['results']][:2]) for e in r['events']]
    assert got == [('Boys', ['Cumming, Cal', 'Hend, Reed']), ('Girls', ['Loran, Liz', 'Cum, Rachel'])], got
    text = ("  Finish Order        BIB#   Name                    School   Finish Time\n"
            "        1               86   Joe Crocket             MON             19:01:18\n"
            "        2               88   Bros Comeau             MON            19:47:36\n"
            "        3               97   James Cogna             WIN            20:31:42\n")
    r = h.parse(text, 'Boys-Results.pdf', 'XC')
    assert [(x['athlete'], x['result']) for x in r['events'][0]['results']][:2] == [
        ('Joe Crocket', '19:01.18'), ('Bros Comeau', '19:47.36')], r['events']



def test_team_score_coverage_formats():
    """Score tables beyond the Hy-Tek block: a 'Results - Men <Division>'
    line splits one Team Scores section into division blocks; RunScore
    '*** BOYS TEAM SCORE ***' sections; totals-only lists ("1 Yarmouth 26",
    "18:12 Morse 36" beside runners, inline "Team scores- Matt 17 , Schenck
    38"); columns of places under team names; checked by totals."""
    from backend.parsers.teamgrid import vertical_grid_blocks
    hy = ("                                   Team Scores\n"
          "=================================================================================\n"
          "Rank Team                      Total    1    2    3    4    5   *6   *7   *8   *9\n"
          "=================================================================================\n"
          "Results - Men Large School\n"
          "   1 Brewer High School           20    1    2    4    6    7\n"
          "   2 Bangor High School           35    3    5    8    9   10\n"
          "Results - Men Small School\n"
          "   1 Orono High School            15    1    2    3    4    5\n"
          "   2 Bucksport High School        40    6    7    8    9   10\n")
    b = parse_xc_team_scores(hy)
    assert [(x['gender'], x.get('division'), x['teams'][0]['score']) for x in b] == [
        ('Boys', 'Large School', 20.0), ('Boys', 'Small School', 15.0)], b
    rs = ("                     *********** BOYS TEAM SCORE **********\n"
          "  1. Falmouth\n            3    4    5    6    9  (13) (16) =    27\n"
          "         Sean Soucy, Ben Wyman\n"
          "  2. Greely\n            2    7    8   10   11  (12) (15) =    38\n")
    b = parse_xc_team_scores(rs)
    assert b[0]['gender'] == 'Boys' and b[0]['teams'][1]['places'] == [2, 7, 8, 10, 11, 12, 15]
    tot = ("12  Ann Bee   Cony   18:12   Morse 36\n13  Cy Dee   Cony  18:20   Cony 39\n" )
    b = parse_xc_team_scores("TEAM SCORES\n" + tot + "\nNotes\n")
    assert b and b[0].get('totals_only') and [t['score'] for t in b[0]['teams']] == [36.0, 39.0], b
    b = parse_xc_team_scores("Team scores- Matt 17 , Schenck 38\n1 Ann Bee matt 20:27\n")
    assert [(t['team'], t['score']) for t in b[0]['teams']] == [('Matt', 17.0), ('Schenck', 38.0)], b
    grid = ("Place Name   School  Time    Team Scores\n"
            "  1 Al Ames   MW   18:00      Marshwood Cheverus\n"
            + ''.join(f"  {k} Runner{chr(64 + k)}   MW   1{k}:00      {a:<10}{c}\n"
                      for k, (a, c) in enumerate([(1, 3), (2, 5), (4, 6), (7, 9), (8, 10)], start=2)))
    b = vertical_grid_blocks(grid)
    assert [(t['team'], t['places']) for t in b[0]['teams']] == [
        ('Marshwood', [1, 2, 4, 7, 8]), ('Cheverus', [3, 5, 6, 9, 10])], b
    rows = [{'athlete': f'R{k}', 'school': s, 'result': f'1{k // 10}:{k % 10}0', 'place': k}
            for k, s in enumerate(['A', 'A', 'B', 'A', 'B', 'A', 'B', 'A', 'B', 'B'], start=1)]
    v = qaqc._xc_verify_block({'totals_only': True, 'teams': [
        {'team': 'A', 'score': 21.0, 'places': []}, {'team': 'B', 'score': 34.0, 'places': []}]}, rows)
    assert v['status'] == 'verified', v


def test_round5_team_score_layouts():
    """Score-table layouts read this round (each from a real sub5 page)."""
    from backend.parsers.xcscores import (_split_side_tables, parse_team_totals, _team_lists,
                                          _indented_team_lists, _html_scores_grid)
    # two tables side by side under their own titles; a column's second
    # column of teams (WMC 2020); the plain list stops at the runner rows
    side = ("         BOYS TEAM SCORES                          GIRLS TEAM SCORES\n"
            "Greely     38    Poland   172                Cape       62    York     91\n"
            "Cape       58    GNG      177                Yarmouth 64      GNG      166\n"
            "York       115                                1   101 Ann Bee   19:49.18 6:24 Cape   9\n"
            "1    13 Al Ames    16:26.34 5:18 Greely   12  2   37 Cy Dee  20:16.73 6:32 Yarmouth 12\n")
    b = parse_team_totals(side)
    assert [(x['gender'], [t['score'] for t in x['teams']]) for x in b] == [
        ('Boys', [38.0, 58.0, 115.0, 172.0, 177.0]), ('Girls', [62.0, 64.0, 91.0, 166.0])], b
    # "Team Scores: Deering: 15    Portland: 52 Cheverus: 59" / "Girls:  JB 25, Her 30"
    b = parse_team_totals("Team Scores: Deering: 15    Portland: 52 Cheverus: 59\n")
    assert [t['score'] for t in b[0]['teams']] == [15.0, 52.0, 59.0], b
    b = parse_team_totals("Team Scores: Girls:  JB 25, Her 30\n")
    assert b[0]['gender'] == 'Girls' and [t['team'] for t in b[0]['teams']] == ['JB', 'Her'], b
    # score first: "Team Score: 32 Hermon, 34 Schenck, 63 Lee."; "1-LEW 24  2 LEAV 41 ... TEAM SCORE"
    b = parse_team_totals("Team Score: 32 Hermon, 34 Schenck, 63 Lee.\n")
    assert [(t['team'], t['score']) for t in b[0]['teams']] == [('Hermon', 32.0), ('Schenck', 34.0), ('Lee', 63.0)]
    b = parse_team_totals("1-LEW 24   2 LEAV 41   3 POL 65   TEAM SCORE\n")
    assert [t['score'] for t in b[0]['teams']] == [24.0, 41.0, 65.0], b
    # ordinal place words, "NO SCORE", typeset hyphens, "points" suffix
    b = parse_team_totals("Team scores:\n1.) JB: First Place, 26\n2.) SU: Second Place, 62\n"
                          "3.) GSA: NO SCORE\nBoys Team Scores\n1 Orono – 25 points\n2 Lee Academy- 43 points\n")
    assert [[t['score'] for t in x['teams']] for x in b] == [[26.0, 62.0], [25.0, 43.0]], b
    # rank, team, places then the total ("1  PIMS  2, 4, 5, 8, 9, (10, 11)  28") and
    # dash places with bracketed displacers, the total first
    b = parse_xc_team_scores("Team Results\n1. MSSM   1, 2, 6, 9, 10, 11, 12   28\n"
                             "2. Houlton/GHCA   3, 4, 5, 7, 16   35\n")
    assert [(t['score'], t['places'][:5]) for t in b[0]['teams']] == [(28.0, [1, 2, 6, 9, 10]), (35.0, [3, 4, 5, 7, 16])], b
    b = parse_xc_team_scores("******* Team Scores *******\n 1.   Bonny Eagle   35   4-5-6-7-13-[17-20]\n"
                             " 2.   Gorham   48   3-9-10-11-15-[18-24]\n 1.   Windham   54   8-9-10-12-15-[17-19]\n"
                             " 2.   Noble   99   1-14-22-26-36-[37-38]\n")
    assert [[t['score'] for t in x['teams']] for x in b] == [[35.0, 48.0], [54.0, 99.0]], b
    # RunScore two-line rows without stars; "WOMEN'S TEAM SCORE"; two teams, one slip
    b = parse_xc_team_scores("TEAM SCORES\n1. YORK\n2    4    5    6    9 (11) (12) =     26\n"
                             "2. Greely\n1    7    8   10    14 (15) (17) =    40\n")
    assert [t['score'] for t in b[0]['teams']] == [26.0, 40.0], b
    b = parse_xc_team_scores("   *********** WOMEN'S TEAM SCORE **********\n  1. Endicott\n"
                             "       2    4    6    8    9  (10) (12) =    29\n  2. Colby\n"
                             "       1    3    5    7   15  (16) (18) =    30\n")
    assert b and b[0]['gender'] == 'Girls' and [t['score'] for t in b[0]['teams']] == [29.0, 31.0 - 1], b
    # a side table right of the runner rows, its rows only from its own column
    rows = ("18:17   16   10    Tuttle, Stephanie   GHCA     -                               Team Scores\n"
            "18:20   17   26    Walsh, Makenna      PIMS     -                Boys\n"
            "18:24   18   1      Drake, Amelia      GHCA     -          1          PIMS    2, 4, 5, 8, 9, (10, 11)     28\n"
            "18:27   19   24    O'Donnell, Neve     PIMS     -          2       GHCA       1, 3, 6, 7, 12, (13)        29\n")
    b = parse_xc_team_scores(rows)
    assert b and b[0]['gender'] == 'Boys' and [t['score'] for t in b[0]['teams']] == [28.0, 29.0], b
    # per-team runner lists beside the finish list ("Bangor / Name Points / ... / Total 26")
    tl = ["Place Name     Team   Time    Points          Team Score"]
    tl += [f"  {k} Runner{k}   BAN   1{k}:00  {k}          {'Bangor' if k == 1 else 'Name     Points' if k == 2 else ''}"
           for k in range(1, 3)]
    tl += ["                                              Al Ames      2", "                                              Bo Bee       4",
           "                                              Cy Cee       5", "                                              Di Dee       6",
           "                                              Ed Eee       9", "                                              Total        26",
           "                                              Messalonskee", "                                              Fa Eff       1",
           "                                              Gi Gee       7", "                                              Ha Hay      13",
           "                                              Io Eye      18", "                                              Ju Jay      22",
           "                                              Total        61"]
    b = _team_lists(tl)
    assert [(t['team'], t['score']) for t in b[0]['teams']] == [('Bangor', 26.0), ('Messalonskee', 61.0)], b
    # "Team Scores   Scores" with the scorers indented under each team
    il = ["Boys Team Scores", "Team Scores           Scores", "  Cony                         35",
          "    Casey Gallant               2", "    Jacob Pelletier             5", "    Jack Begin                  8",
          "    Sam Coffin                  9", "    Aidan Coulombe             11", "  MESS                         21",
          "   Dylan Flewelling             1", "   Caden Cote                   3", "   Tieran Croft                 4",
          "   Evan DeMott                  6", "   Zach Ross                    7"]
    b = _indented_team_lists(il)
    assert [(t['team'], t['places']) for t in b[0]['teams']] == [('MESS', [1, 3, 4, 6, 7]), ('Cony', [2, 5, 8, 9, 11])], b
    # an HTML SCORES column: a team's name in one row, its places and total in the next
    html = ("<table><tr><td>Boys</td><td>Time</td><td>Name</td><td>Team</td><td>SCORES</td></tr>"
            "<tr><td>1</td><td>17:54</td><td>A</td><td>BE</td><td></td></tr>"
            "<tr><td>2</td><td>18:29</td><td>B</td><td>P</td><td>Bonny Eag le</td></tr>"
            "<tr><td>3</td><td>18:50</td><td>C</td><td>TA</td><td></td><td>1</td><td>7</td><td>14</td><td>24</td><td>25</td><td></td><td>71</td></tr>"
            "<tr><td>4</td><td>19:29</td><td>D</td><td>S</td><td>Sanford</td></tr>"
            "<tr><td>5</td><td>19:48</td><td>E</td><td>P</td><td></td><td>2</td><td>5</td><td>8</td><td>11</td><td>15</td><td></td><td>41</td></tr>"
            "</table>")
    b = _html_scores_grid(html)
    assert [(t['team'], t['score']) for t in b[0]['teams']] == [('Sanford', 41.0), ('Bonny Eag le', 71.0)], b
    # two unlabelled total columns under "See below team scores:"
    lines = ["  See below team scores:", "Erskine Academy:       28                     Erskine Academy:        15",
             "Skowhegan              57                     Gardiner:               58",
             "Gardiner:              62                     MCI:                    87",
             "MCI:                   84                     Skowhegan:             130"]
    out = _split_side_tables(lines)
    b = parse_team_totals("\n".join(lines))
    assert [[t['score'] for t in x['teams']] for x in b] == [[28.0, 57.0, 62.0, 84.0], [15.0, 58.0, 87.0, 130.0]], (out, b)


def test_round5_grids_and_checker_variants():
    from backend.parsers.teamgrid import vertical_grid_blocks
    # a totals row inside the grid, the 6th runner under it; right-aligned
    # numbers under one-space team names ("Telstar St. Dom's Dirigo")
    t = ("         Boys Team\n          Telstar St. Dom's Dirigo   Madison Carrabec\n"
         + "".join(f"       {k}    {a:>2}        {b:>2}      0        0        0\n"
                   for k, (a, b) in enumerate([(1, 3), (2, 4), (5, 7), (6, 8), (10, 9)], start=1))
         + "Total:      24        31      0        0        0\n       6    11\n")
    b = vertical_grid_blocks(t)
    assert [(x['team'], x['score'], x['places'][:5]) for x in b[0]['teams']] == [
        ('Telstar', 24.0, [1, 2, 5, 6, 10]), ("St. Dom's", 31.0, [3, 4, 7, 8, 9])], b
    # a single-letter team in the header after a runner's cells
    g = ("Place    Time     Name     Team   Scores\n        1 16:53   Morris   SC\n"
         "        2 16:37   Nadeau   B      Deering        Scarb.        Sanford        B\n"
         + "".join(f"        {k} 1{k}:00   R{k}       SC  {a:>13}{b:>14}{c:>15}{d:>9}\n"
                   for k, (a, b, c, d) in enumerate([(4, 1, 3, 2), (9, 5, 12, 10), (13, 6, 17, 24),
                                                    (15, 7, 18, 25), (16, 8, 19, 26)], start=3)))
    b = vertical_grid_blocks(g)
    assert sorted((x['team'], x['score']) for x in b[0]['teams']) == [
        ('B', 87.0), ('Deering', 57.0), ('Sanford', 69.0), ('Scarb.', 27.0)], b
    # checker: time order for a hand-timed list printed out of order, only the
    # table's teams placing, a transposed-letter code, 4 scorers
    rows = [{'athlete': f'R{k}', 'school': s, 'result': f'{t}', 'place': k}
            for k, (s, t) in enumerate([('A', '18:00'), ('B', '18:10'), ('A', '18:30'), ('B', '18:20'),
                                        ('A', '18:40'), ('B', '18:50'), ('A', '19:00'), ('B', '19:10'),
                                        ('A', '19:20'), ('B', '19:30')], start=1)]
    v = qaqc._xc_verify_totals({'teams': [{'team': 'A', 'score': 25.0}, {'team': 'B', 'score': 30.0}]}, rows)
    assert v['status'] == 'verified', v          # (B's 18:20 runner ahead of A's 18:30 one)
    rows = [{'athlete': f'R{k}', 'school': s, 'result': f'1{k:02d}:00'[-5:], 'place': k}
            for k, s in enumerate(['BC', 'LA', 'X', 'BC', 'LA', 'BC', 'X', 'BC', 'LA', 'BC', 'X',
                                   'LA', 'X', 'LA', 'X'], start=1)]
    blk = {'teams': [{'team': 'Bangor Christian', 'score': 1 + 3 + 5 + 6 + 8.0},
                     {'team': 'Lee Academy', 'score': 2 + 4 + 7 + 9 + 10.0}]}
    assert qaqc._xc_listed_teams_rows(blk, rows) is not None
    assert qaqc._xc_verify_totals(blk, rows)['status'] == 'verified'
    rows = [{'athlete': f'R{k}', 'school': s, 'result': '', 'place': k}
            for k, s in enumerate(['GHCA', 'FK', 'GCHA', 'FK', 'GHCA', 'FK', 'GHCA', 'FK', 'GHCA', 'FK'], start=1)]
    mc = qaqc._xc_merge_codes(rows)
    assert mc and mc[2]['school'] == 'GHCA', mc


def test_round5_row_readers():
    from backend.parsers.xclist import XCListParser
    from backend.parsers.headertable import HeaderTableParser, _header_fields
    from backend.parsers.spreadsheet import SpreadsheetTableParser
    x = XCListParser.__new__(XCListParser)
    # "1.) Name - Team - 15:12", "58 . Name", a pace before the finish time
    r = x.parse("Results:\n" + "".join(f"{k}.) Runner {chr(64 + k)} - Sumner - 1{k}:12\n" for k in range(1, 7)),
                'b.htm', 'XC')
    assert [y['place'] for y in r['events'][0]['results']] == [1, 2, 3, 4, 5, 6], r
    r = x.parse("".join(f"{k} . Runner {chr(64 + k)}     Lee      1{k}:05\n" for k in range(1, 7)), 'b.pdf', 'XC')
    assert len(r['events'][0]['results']) == 6, r
    r = x.parse("".join(f"  {k} Runner {chr(64 + k)}   SR Hampden Academy   5:3{k}.0   17:1{k}.44   2   {k}\n"
                        for k in range(1, 7)), 'ne.htm', 'XC')
    assert r['events'][0]['results'][0]['result'] == '17:11.44', r
    # "time  name  place  team" rows; "place bib name time pace team grade" side by side
    r = x.parse("Time   Name   Place   School\n" + "".join(
        f"{10 + k}:11       Runner {chr(64 + k)}             {k}          Calais\n" for k in range(1, 11)), 'l.pdf', 'XC')
    assert [y['place'] for y in r['events'][0]['results']][:3] == [1, 2, 3], r
    # two unlabelled sheets: the faster one is the boys' race
    two = ("".join(f"{k}. Girl{chr(64 + k)}   YAR   2{k}:00\n" for k in range(1, 7)) + "\n\n" +
           "".join(f"{k}. Boy{chr(64 + k)}   YAR   1{k}:00\n" for k in range(1, 7)))
    r = x.parse(two, 'gnggirls_sept21.pdf', 'XC')
    g = {e['results'][0]['athlete'][:3]: e['gender'] for e in r['events']}
    assert g in ({'Gir': 'Girls', 'Boy': 'Boys'}, {'Gir': 'Girls'}), g
    # HeaderTable: "Overall"-less "Boys  Time  Name  Team" place column, a
    # second "team" column = team points
    assert _header_fields('place  time  name  school  team') == ['place', 'time', 'name', 'school', 'team_place']
    assert HeaderTableParser._headers('Boys    Time    Name    Team    SCORES')[0][1][:4] == ['place', 'time', 'name', 'school']
    # spreadsheet: a Place column left of the name is read; a surname-only
    # Last/First row is kept
    html = ("<table><tr><td>Place</td><td>Name</td><td>High School</td><td>Time</td></tr>"
            + "".join(f"<tr><td>{k}</td><td>Runner {chr(64 + k)}</td><td>Winslow</td><td>2{k}:26</td></tr>"
                      for k in range(1, 6)) + "</table>")
    res = SpreadsheetTableParser().parse(html, 'w.html', 'XC')
    assert [y['place'] for y in res['events'][0]['results']] == [1, 2, 3, 4, 5], res


def test_track_sex_letter_labels_and_name_relabel():
    """A hand-made dual-meet sheet ("M 400m" / "F 400m") read entirely as
    girls; a truncated "oys 800 Meter Run" header; an initial is not a first
    name; on track a list that reads mixed is relabelled, never split."""
    from backend.scraper_v2 import fix_event_gender_from_label, fix_event_gender_from_names
    from backend.parsers.namegender import name_gender
    data = {'events': [{'event': 'M 400m', 'gender': 'Girls', 'results': []},
                       {'event': 'F 400m', 'gender': 'Boys', 'results': []},
                       {'event': 'Mile Run', 'gender': 'Girls', 'results': []}]}
    fix_event_gender_from_label(data)
    assert [e['gender'] for e in data['events']] == ['Boys', 'Girls', 'Girls']
    assert name_gender('B Bradley') is None and name_gender('J. Smith') is None
    assert name_gender('Bradley, B') is None and name_gender('Ian Moss') == 'Boys'
    boys = ['Ian Moss', 'Luca Reed', 'Cameron Holt', 'John Ames', 'Peter Bell']
    girls = ['Emma Ames', 'Olivia Bell', 'Sophia Cole', 'Grace Dodd', 'Hannah Eck',
             'Abigail Fisk', 'Chloe Gale', 'Lily Hart', 'Ella Ince', 'Ava Jory',
             'Mia Kemp', 'Zoe Lane', 'Julia Moss', 'Sarah Nye', 'Anna Orr']
    data = {'events': [{'event': 'oys 800 Meter Run', 'gender': 'Girls',
                        'results': [{'athlete': n} for n in boys]},
                       {'event': '100 Meter Hurdles', 'gender': 'Girls',
                        'results': [{'athlete': n} for n in girls + boys]}]}
    fix_event_gender_from_names(data, split=False)
    assert [e['gender'] for e in data['events']] == ['Boys', 'Girls']
    assert len(data['events']) == 2


def test_multi_day_web_date_keeps_the_files_own_day():
    """The season index dates a two-day meet "December 28/29, 2021"; the file
    for day two says 12/29 and keeps it (KVAC 4C), day one keeps 12/28."""
    from backend.scraper_v2 import Sub5ScraperV2
    s = Sub5ScraperV2.__new__(Sub5ScraperV2)
    assert s.web_date_days('December 28/29, 2021') == {'2021-12-28', '2021-12-29'}
    assert s.web_date_days('June 3-4, 2005') == {'2005-06-03', '2005-06-04'}
    assert s.web_date_days('October 25, 2008') == {'2008-10-25'}
    assert s.web_date_days('June 3 & 10, 2006') == {'2006-06-03', '2006-06-10'}  # Class A states, rained out June 3


def test_team_scores_reader_formats():
    """Score blocks the parser missed: a meet label inside the Hy-Tek header,
    a 'Through Event' table with a code column and a split decimal, an
    inline list, a number on its own line."""
    from backend.parsers.teamscores import extract_team_scores
    t = """
                 Women - 2B - Team Rankings - 14 Events Scored
===============================================================================
    1) Alpha High School         111        2) Beta High School         97
    3) Gamma HS                   28
"""
    b = extract_team_scores(t)
    assert [(x['gender'], [(y['team'], y['score']) for y in x['teams']]) for x in b] == \
        [('Girls', [('Alpha High School', 111.0), ('Beta High School', 97.0), ('Gamma HS', 28.0)])]
    t = """Team Rankings - Through Event 38
                    Female Team Scores
    Place   School                                 Points
      1     Alpha High School         ALP              99
      2     Beta Track Team           BETA             64 .50
                    Male Team Scores
      1     Beta Track Team           BETA            103 .50
      2     Alpha High School         ALP              59
"""
    b = {x['gender']: [(y['team'], y['score']) for y in x['teams']] for x in extract_team_scores(t)}
    assert b == {'Girls': [('Alpha High School', 99.0), ('Beta Track Team', 64.5)],
                 'Boys': [('Beta Track Team', 103.5), ('Alpha High School', 59.0)]}, b
    b = extract_team_scores('Girls Team Scores: Alpha 116, Beta Academy 46.5, Gamma 37.5')
    assert [(y['team'], y['score']) for y in b[0]['teams']] == [('Alpha', 116.0), ('Beta Academy', 46.5), ('Gamma', 37.5)]
    b = extract_team_scores('Male Team Scores\n1 Alpha High School  -\n162\n2 Beta High School -\n129\n')
    assert [(y['team'], y['score']) for y in b[0]['teams']] == [('Alpha High School', 162.0), ('Beta High School', 129.0)]


def test_printed_points_by_column():
    """The Points column, not the mark or a wind reading next to it."""
    from backend.parser import printed_points
    h = '    Name                    Year School                  Finals  Wind  H#  Points'
    assert printed_points('  1 Al Ames                    Alpha                     12.30   +1.2   1      10', h) == 10.0
    assert printed_points('  9 Bo Bean                    Beta                      13.03   -0.4   3', h) is None
    h = '    Name                    Year School                  Finals  Points'
    assert printed_points('  3 Cy Cole                    Gamma                     20.67     2.50', h) == 2.5


def test_track_audit_fixes_event_names():
    """From the 2026-10 track audit: a 500m is not a 50 Meter Dash, yard
    races (440, 880) are kept, a 3x relay is not a 4x."""
    from backend.event_canon import canonical_event
    assert canonical_event('Men 500 Meter Dash', 'Boys') == ('Boys', '500 Meter Run')
    assert canonical_event('55 Meter Dash', 'Boys') == ('Boys', '55 Meter Dash')
    assert canonical_event('880 Yard Run', 'Girls') == ('Girls', '880 Yard Run')
    assert canonical_event('440 Yard Dash In-7th', 'Girls') == ('Girls', '440 Yard Dash')
    assert canonical_event('3x1600 Meter Relay', 'Boys') == ('Boys', '3x1600 Meter Relay')
    assert canonical_event('4x800 Meter Relay', 'Boys') == ('Boys', '4x800 Meter Relay')


TRACK_AUDIT = """\
                    Hy-Tek's Meet Manager 5/5/2013 06:39 AM
                            KVAC Meet #3 - 5/3/2013
Event 1  Girls 1760 Sprint Medley Long
==========================================================================
    School                                               Finals  H# Points
==========================================================================
  1 Alpha High School  'A'                              4:37.12   2   10
     1) Ann Ames                        2) Bea Bean
  2 Beta High School  'A'                               4:45.86   2    8
     1) Cat Cole                        2) Di Dodd
Event 2  Girls 100 Meter Dash
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Haji-Hersi, Mairiam          Alpha                    12.00     10
 2 Massengale, Lacey            Beta                     12.10      8
Event 3  Boys Discus Throw
=======================================================================
    Name                    Year School                    Seed    Finals  Points
=======================================================================
  1 Al Ames                   12 Alpha                   110-02    120-04    10
 -- Bo Ellington              11 Beta                    105-02     XFOUL
"""


def test_xc_relay_leg_with_no_distance_is_not_a_5k():
    """A relay meet's legs printed with no distance stay distance-unknown:
    a 9:31 leg is not a 5K PR. A plain high-school race still defaults to 5K."""
    from backend.event_canon import canonical_event
    assert canonical_event('Run CC', 'Girls', season='XC', level='hs', relay=True) == ('Girls', 'Cross Country')
    assert canonical_event('2.03 Mile Run CC', 'Girls', season='XC', relay=True) == ('Girls', '2.03 Mile Cross Country')
    assert canonical_event('Run CC', 'Girls', season='XC', level='hs') == ('Girls', '5K Cross Country')


def test_track_audit_fixes_parser():
    """A medley relay is a relay; a row printed one column left keeps the
    first letter of its name; XFOUL is a foul, not the seed mark; the
    meet date is the title's, not the Hy-Tek print stamp's."""
    res = Sub5ColumnParser('audit.htm', text='<pre>' + TRACK_AUDIT + '</pre>').parse()
    ev = {e['event']: e for e in res['events']}
    med = [e for k, e in ev.items() if 'Medley' in k][0]
    assert med['is_relay'] and [r['school'] for r in med['results']] == ['Alpha High School', 'Beta High School']
    assert [r['athlete'] for r in ev['100 Meter Dash']['results']] == ['Haji-Hersi, Mairiam', 'Massengale, Lacey']
    assert [r['result'] for r in ev['Discus']['results']] == ['120-04', 'FOUL']
    assert res.get('date') == '2013-05-03', res.get('date')


def test_split_mark_sheet():
    """Telstar 2010-11 sheets: the mark split over Min/Ft and Sec/Inchs."""
    from backend.parsers.splitmark import SplitMarkParser
    t = """Place Athlete                  Team       Event        Min/Ft Sec/Inchs   Points
  1 Ames, Al                    StD     Racewalk            9 04.0          8
  1 Bean, Bo                    MtV     100 Dash                 11.7        8
  2 Cole, Cy                    Lis     400 Dash            0 57.1          6
  1 Dodd,Eck,Fisk,Gale          Lis     1600 Relay          3 54.8          8
  3 Hart, Hal                   StD     Long Jump          16 04.5          4
  8                                     Racewalk
"""
    assert SplitMarkParser.matches(t)
    r = SplitMarkParser(None).parse(t, 'telstarboys_may3.pdf', 'Outdoor')
    got = {e['event']: [(x.get('athlete') or x['school'], x['result']) for x in e['results']] for e in r['events']}
    assert got == {'1600 Meter Race Walk': [('Ames, Al', '9:04.0')], '100 Meter Dash': [('Bean, Bo', '11.7')],
                   '400 Meter Dash': [('Cole, Cy', '57.1')], '4x400 Meter Relay': [('Lis', '3:54.8')],
                   'Long Jump': [('Hart, Hal', '16-04.50')]}, got
    assert all(e['gender'] == 'Boys' for e in r['events'])


def test_split_mark_wrapped_relay_legs():
    """Relay legs over two lines: the row is the last line."""
    from backend.parsers.splitmark import SplitMarkParser
    t = """ Place 3200 Relay             Team      Event       Min/Ft Sec/Inchs        Points
       Ames, Bean,
   1 Cole, Dodd                W      3200 Relay         12 20.2              10
       Eck, Fisk, De
   2 Gale, Hart (Alt: Ives)    D      3200 Relay         12 33.1               8
       Judd, Kay             LF       High Jump             NHC
   3 Lowe, Moss, Nye, Orr*     MV     3200 Relay         12 40.0               6
   1 Pope, Pat                 MV     110 Hurdles          19.4              10
"""
    r = SplitMarkParser(None).parse(t, 'telstargirls_may7.pdf', 'Outdoor')
    assert [x['athletes'] for x in r['events'][0]['results']] == [
        ['Ames', 'Bean', 'Cole', 'Dodd'], ['Eck', 'Fisk', 'De Gale', 'Hart'], ['Lowe', 'Moss', 'Nye', 'Orr']]
    assert (r['events'][1]['event'], r['events'][1]['gender']) == ('100 Meter Hurdles', 'Girls')


def test_score_divisions_and_checker_races():
    """Divisions scored on their own keep one block each; the checker sums
    them. A prelim section is not a race when the event has finals, and a
    report printed twice is one race."""
    from backend.parsers.teamscores import extract_team_scores
    from backend.track_verify import _races
    t = """Men - Junior Division - Team Rankings - 5 Events Scored
==============================================
    1) Alpha High School         37        2) Beta High School   20
Men - Senior Division - Team Rankings - 5 Events Scored
==============================================
    1) Beta High School         50        2) Alpha High School   12
"""
    b = extract_team_scores(t)
    assert [(x['division'], x['teams'][0]['score']) for x in b] == [('Junior Division', 37.0), ('Senior Division', 50.0)]
    fin = [{'athlete': 'A', 'school': 'X', 'result': '11.0', 'type': 'Finals', 'place': 1}]
    pre = [{'athlete': 'A', 'school': 'X', 'result': '11.2', 'type': 'Prelims', 'place': 1}]
    parsed = {'events': [{'event': '100 Meter Dash', 'gender': 'Boys', 'results': pre},
                         {'event': '100 Meter Dash', 'gender': 'Boys', 'results': fin},
                         {'event': '100 Meter Dash', 'gender': 'Boys', 'results': list(fin)}]}
    races = _races(parsed)
    assert list(races.values()) == [fin], races



ROUND2_STATUS = """Boys 100 Meter Dash 7th/8th grade
===================================================================
    Name                    Year Team                    Finals  H#
===================================================================
  1 Ellis, Issac                 MDI Elementa             13.61   1
  2 Smith, Carter                Brewer CS                13.69   1
 -- Bernaiche, Isaiah            Brewer CS                   NT   3
Boys Long Jump 7th/8th grade
================================================================
    Name                    Year Team                    Finals
================================================================
  1 Leies, Isaac                 MDI Elementa          14-04.00
  2 Look, Jacob                  Brewer CS             14-00.00
 -- Avellar, Colby               Piscataquis                 ND
"""

GLUED_HEADER = """Event 43  Girls 200 Meter Dash Meet B
==========================================================================
EMITL Record: R 25.61  2/11/2013   Teal Jackson, Brewer                            Name                    Year School                  Finals  H# Points
==========================================================================
  1 Ashley Anderson           SR Mt. Desert               27.00   7  10
  2 Mackenzie Lambert         SO Bangor                   28.40   7   8
Event 47  Girls 4x200 Meter Relay
=======================================================================
    School                                               Finals  Points
=======================================================================
  1 Mt.  Desert Island H.S.  'A'                       1:38.19      10
     1) Ann Ames SO  2) Bea Bean JR
"""


def test_round2_status_rows_glued_header_and_relay_names():
    """Unplaced rows keep their status (NT, ND); a column header that a Word
    export ran onto the record line still finds its columns; a school
    printed with a double space ("Mt.  Desert") stays whole."""
    res = Sub5ColumnParser('brewerms.htm', text='<pre>' + ROUND2_STATUS + '</pre>').parse()
    got = {e['event']: [r['result'] for r in e['results']] for e in res['events']}
    assert got['100 Meter Dash'] == ['13.61', '13.69', 'NT'], got
    assert got['Long Jump'] == ['14-04.00', '14-00.00', 'ND'], got
    word = '<html xmlns:o="urn:schemas-microsoft-com:office:office"><body>'   # (a Word export)
    res = Sub5ColumnParser('emitl.htm', text=word + '<pre>' + GLUED_HEADER + '</pre></body></html>').parse()
    ev = {e['event']: e for e in res['events']}
    assert [(r['athlete'], r['school'], r['result']) for r in ev['200 Meter Dash']['results']] == [
        ('Ashley Anderson', 'Mt. Desert', '27.00'), ('Mackenzie Lambert', 'Bangor', '28.40')]
    relay = ev['4x200 Meter Relay']['results'][0]
    assert relay['school'] == 'Mt. Desert Island H.S.', relay
    from backend.scraper_v2 import strip_leg_grades, split_glued_grades
    d = {'events': [{'results': [{'athlete': 'McKechnic, Nicholas SR', 'grade': ''},
                                 {'athlete': '--- Fillion, Cam SO', 'grade': '', 'result': 'DNF'}]}]}
    split_glued_grades(d)
    assert [(r['athlete'], r['grade']) for r in d['events'][0]['results']] == [
        ('McKechnic, Nicholas', 'SR'), ('Fillion, Cam', 'SO')]
    d = {'events': [{'results': [dict(relay, athletes=['Ann Ames SO', 'Bea Bean JR'])]}]}
    strip_leg_grades(d)
    assert d['events'][0]['results'][0]['athletes'] == ['Ann Ames', 'Bea Bean']
    from backend.scraper_v2 import clean_leg_grades
    assert clean_leg_grades(['Emily Craft SO', 'Linsey House', 'Taylor True', 'Faith Shaw FR']) == [
        'Emily Craft', 'Linsey House', 'Taylor True', 'Faith Shaw']
    assert clean_leg_grades(['Christopher Bowden', 'James Wheatley Jr', 'Fred Thompson', 'Jon Murray']) == [
        'Christopher Bowden', 'James Wheatley Jr', 'Fred Thompson', 'Jon Murray']



FIELD_RELAYS = """Event 2  Boys Pole Vault Relay
================================================================
    Name                    Year School                  Finals
================================================================
Finals
  1 Alec James                JR Scarborough           12-00.00
  2 Alex Johnson              JR Gorham                11-00.00
  3 Troy Lambert              JR Gorham               J11-00.00
 -- Thomas White              JR Winslow                     NH
Event 32  Boys Shot Put Relay
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Central A   (Rob Hall/Brett White/Rob Musinski)   107-08.75    10
  2 Bangor A                     Bangor               107-03.25     8
  3 Brewer A                     Brewer               105-02.50     6
"""


def test_field_relay_jumpers_keep_their_names():
    """A field "relay" that lists each jumper is individual marks; one that
    lists team totals ("Bangor A") stays a relay."""
    res = Sub5ColumnParser('usmrelays.htm', text='<pre>' + FIELD_RELAYS + '</pre>').parse()
    ev = {e['event']: e for e in res['events']}
    pv = ev['Pole Vault']
    assert not pv['is_relay'] and [(r['athlete'], r['result']) for r in pv['results']] == [
        ('Alec James', '12-00.00'), ('Alex Johnson', '11-00.00'), ('Troy Lambert', '11-00.00'),
        ('Thomas White', 'NH')], pv
    assert ev['Shot Put']['is_relay']


def test_meet_level_ignores_milesplit_prefix():
    """'ms-<slug>' names a MileSplit transcription, not a middle-school meet; real MS names still read as MS,
    and 'St. Doms' is a school, not an MS code."""
    from backend import school_catalog as sc
    assert sc.meet_level('ms-smaa-boys-portland-thornton-academy-bonny-eagle-2014') is None
    assert sc.meet_level('ms-mvc-st-doms-carrabec-madison-mt-valley-telstar-2014') is None
    assert sc.meet_level('ms-madison-junior-high-cross-country-invitational-meet-2026') == 'ms'
    assert sc.meet_level('MS_MEET_10_12_2017') == 'ms'
    assert sc.meet_level('ms-girls-78 Southern Maine Middle School XC Festival Meet') == 'ms'
    # Waterville's junior-high files put XC before JH ('XCJH21.09.29results-1', '19.09.11XCJHBOYS')
    assert sc.meet_level('XCJH21.09.29results-1 GIRLS RESULTS') == 'ms'
    assert sc.meet_level('19.09.11XCJHBOYS') == 'ms'
    assert sc.meet_level('XCHSWtvlWins22.09.09GIRLSFINAL') is None
    assert sc.meet_level('watervilljuniorhigh_sept11') == 'ms'


def test_xc_course_model_keeps_milesplit_meets():
    """The course model / postseason predictions drop middle-school meets by name; a MileSplit file's 'ms-' prefix
    is not one (it dropped every 2026 MileSplit meet from the predictions)."""
    from backend import xc_course_model as cm
    assert not cm.NON_HS_MEET.search('ms-ellsworth-invitational-2026')
    assert cm.NON_HS_MEET.search('ms-tripp-ms-meet-2026')
    assert cm.NON_HS_MEET.search('ms-madison-junior-high-cross-country-invitational-meet-2026')


def test_milesplit_newspaper_summary():
    """A newspaper's one-line-per-event summary: codes read off the score line, an ambiguous code by the runner's
    other events, typed marks put right, the walk (no distance) and marks past the winner's left out."""
    from backend import milesplit_news as n
    t = """Marshwood 60, McAuley 40, Deering 50
High jump 1. Nguyen (D) 4-8; 2. Little (Mar) 4-6.
Triple jump 1. Little (M) 30-11 1/2; 2. Cole (D) 28-2.
Long jump 1. Little (M) 15-1; 2. Nguyen (D) 14-0; 3. Moe (D) 19-3.
400 1. Cole (D) 104.1; 2. Nguyen (D) 1:08.2.
800 1. Moe (D) 2;38; 2. Cole (D) 2:40.1.
1,600 1. Moe (D) 5.38; 2. Cole (D) 5:50.
Racewalk 1. Moe (D) 8:10; 2. Cole (D) 9:00.
3,200 relay 1. Deering, 11:04; 2. Marshwood, 11:08."""
    assert n.is_news(t) and not n.is_news('1 Moe Deering 5:38')
    ev, un = n.parse(t, 'Girls'); E = {e['event']: e['results'] for e in ev}
    assert [(r['school'], r['result']) for r in E['Girls Triple Jump']] == [('Marshwood', '30-11.50'), ('Deering', '28-02.00')]
    assert [r['result'] for r in E['Girls 400 Meter Dash']] == ['1:04.1', '1:08.2']
    assert E['Girls 800 Meter Run'][0]['result'] == '2:38' and E['Girls 1600 Meter Run'][0]['result'] == '5:38'
    assert E['Girls 4x800 Meter Relay'][0]['school'] == 'Deering' and len(E['Girls Long Jump']) == 2
    assert 'Girls 1600 Meter Race Walk' not in E and any('better than the winner' in u for u in un)


def test_milesplit_news_bare_racewalk_is_1600_walk_outdoors():
    """A recap's bare 'Racewalk' line (no distance printed, 2010 WMC @ Sacopee Valley) is the 1600 m walk at a
    high-school Outdoor meet, as event_canon reads it; at a middle-school meet it stays out, as before."""
    from backend import milesplit_news as n
    t = """Wells 70, Lake Region 50, Gray-New Gloucester 40
High jump 1. Smith (W) 5-8; 2. Jones (LR) 5-6.
Long jump 1. Smith (W) 19-1; 2. Jones (LR) 18-0.
400 1. Brown (W) 54.1; 2. Green (GNG) 55.2.
800 1. Brown (W) 2:08; 2. Green (GNG) 2:10.1.
1,600 1. White (LR) 4:48; 2. Black (W) 4:50.
Racewalk 1. Eldridge (W) 9:10; 2. Roche (LR) 9:40.
3,200 relay 1. Wells, 9:04; 2. Lake Region, 9:08."""
    ev, un = n.parse(t, 'Boys', season='Outdoor')
    E = {e['event']: e['results'] for e in ev}
    assert [(r['athlete'], r['school'], r['result']) for r in E['Boys 1600 Meter Race Walk']] == \
        [('Eldridge', 'Wells', '9:10'), ('Roche', 'Lake Region', '9:40')]
    assert not any('race walk' in u for u in un)
    ev, un = n.parse(t, 'Boys', season='Outdoor', level='ms')
    assert not any('Walk' in e['event'] for e in ev) and 'race walk (no distance printed)' in un


def test_milesplit_tab_hms_time_is_mm_ss_hh():
    """A typed table time printed h:mm:ss for mm:ss.hh ("5:04:00" in a 1600, "3:55:00" in a 4x400; 2013 Greely and
    Sacopee MileSplit tables) is read as 5:04.00, the first and last name cells joined; a field mark is untouched."""
    from backend import milesplit as ms
    lines = ['Varsity Boys 1600m', 'Place\tFirst Name\tLast Name\tTeam\tFinals\t',
             '1\tLiam\tCampbell\tGreely\t4:38.1\t', '2\tConnor\tRog\tGreely\t5:04:00\t',
             'Varsity Boys 4x400m Relay', 'Place\tFirst Name\tLast Name\tTeam\tFinals\t',
             '1\t\t\tLisbon\t3:50.2\t', '2\t\t\tSacopee Valley\t3:55:00\t',
             'Varsity Boys Long Jump', 'Place\tFirst Name\tLast Name\tTeam\tFinals\t',
             '1\tKyle\tParker\tWells\t20-01\t', '2\tAl\tBee\tWells\t19:10:00\t']
    t = 'Results\n' + '\n'.join(ms.tab_row(l) for l in ms.names_table(lines))
    ev, _ = ms.parse_tab(t); E = {e['event']: e['results'] for e in ev}
    run = [k for k in E if '1600' in k][0]; rel = [k for k in E if '4x400' in k][0]; lj = [k for k in E if 'Long' in k][0]
    assert [(r['athlete'], r['school'], r['result']) for r in E[run]] == [('Liam Campbell', 'Greely', '4:38.1'), ('Connor Rog', 'Greely', '5:04.00')]
    assert [(r['school'], r['result']) for r in E[rel]] == [('Lisbon', '3:50.2'), ('Sacopee Valley', '3:55.00')]
    assert [r['result'] for r in E[lj]] == ['20-01']
    t2 = 'Event 3  Girls 400 Meter Dash\n1\tAnn Keys\tNoble\t1:03:00\n2\tBea Pratt\tNoble\t1:11.00'
    ev2, _ = ms.parse_tab(t2)
    assert [r['result'] for r in ev2[0]['results']] == ['1:03.00', '1:11.00']


def test_milesplit_racetab_xc():
    """RaceTab sheets: the level leads the race title, points can carry a flag letter ("z7"), "--" marks a
    non-scoring runner, and "<title> Team Scores" heads that race's team block."""
    from backend import milesplit as ms
    text = '''RaceTab 3 by MileSplit                    Registered to: x

                Middle School Boys 3000 Meter Run
=================================================================
    Name                  Yr Team                      Time   Pts
-----------------------------------------------------------------
  1 Daniel Lyons             Brunswick Jr. High    11:10.00     1
  2 Shaub Noh                Oxford Hills Middle   11:16.20     2
  3 Temple Miller-Hodgkin    Mt. Ararat Middle Sc  12:03.90    z3
  4 Aiden Simmons            Unattached            12:39.49    --

          Middle School Boys 3000 Meter Run Team Scores
=================================================================
    Team                   Pts     1    2    3    4    5   (6)  (7)
=================================================================
  1 Brunswick Jr. High     25      1    3    4    8    9   10   12
      Total Time: 57:54      Average: 11:34.68      1-5 Split: 55
'''
    ev, rk = ms.parse_xc_any(text)
    assert len(ev) == 1 and ev[0]['gender'] == 'Boys' and 'Middle School' in ev[0]['event']
    rows = ev[0]['results']
    assert [r['athlete'] for r in rows] == ['Daniel Lyons', 'Shaub Noh', 'Temple Miller-Hodgkin', 'Aiden Simmons']
    assert rows[2]['team_place'] == 3 and 'team_place' not in rows[3]
    assert rk and rk[0]['teams'][0]['team'] == 'Brunswick Jr. High' and rk[0]['teams'][0]['score'] == 25
    assert ms.xc_header('Varsity Girls Three Mile Run') == ('Girls', '3 Mile', 'Varsity')


def test_milesplit_xc_race_continued_over_pages():
    """A Hy-Tek race split over pages repeats its title as '....Event 2 Boys 3k Run CC'; the pages are one race."""
    from backend import milesplit
    row = lambda p, n, s: f'{p:3d} {n:<26}7 {s:<20}{"12:%02d.00" % p:>11}{p:>5}'
    text = '\n'.join([
        '  Event 2  Boys 3k Run CC', '=' * 60, '    Name                    Year School                  Finals  Points', '=' * 60,
        'Results - Men', row(1, 'Doe, John', 'Yarmouth Mid'), row(2, 'Roe, Jim', 'Greely Middl'),
        '  ....Event 2  Boys 3k Run CC', row(3, 'Poe, Ed', 'Yarmouth Mid'), row(4, 'Moe, Al', 'Greely Middl'),
    ])
    events, _ = milesplit.parse_xc(text)
    assert len(events) == 1 and [r['place'] for r in events[0]['results']] == [1, 2, 3, 4]


def test_event_sections_flag_fields_not_runners():
    """qaqc check 16 judges a whole event at one meet by its median: a slow
    field and one runner's freak mark pass; 800 times filed under the 200
    and an unreadable "7:70" are flagged."""
    def field(meet, event, marks):
        return [dict(year='2020', season='Outdoor', meet_name=meet, event=event,
                     athlete_name=f'Pat {n}', team='Some High School', mark=m)
                for n, m in zip(['Ames', 'Bell', 'Cote', 'Dube', 'Ely'], marks)]
    perfs = []
    for i in range(40):
        perfs += field(f'meet{i}', 'Girls 200 Meter Dash', ['28.10', '29.40', '30.20', '31.00', '32.50'])
        perfs += field(f'meet{i}', 'Girls 800 Meter Run', ['2:30.1', '2:38.4', '2:45.0', '2:52.3'])
    perfs += field('kids', 'Girls 200 Meter Dash', ['41.20', '44.80', '46.10'])          # slow but real
    perfs += field('freak', 'Girls 200 Meter Dash', ['29.00', '30.10', '2:31.00'])       # one bad mark
    perfs += field('swapped', 'Girls 200 Meter Dash', ['2:31.20', '2:40.80', '2:44.00'])  # the 800
    perfs += field('typo', 'Girls 800 Meter Run', ['7:70'])
    flags = []
    qaqc.check_event_sections(perfs, flags)
    odd = [(f['meet'], f.get('looks_like')) for f in flags if f['check'] == 'event-section']
    assert odd == [('swapped', 'Girls 800 Meter Run')], odd
    assert [f['mark'] for f in flags if f['check'] == 'malformed-time'] == ['7:70']


def test_pdf_columns_keep_right_header_whole():
    """Two-column Hy-Tek PDF pages print the right column's "Event N" line
    one character left of where its rows' "Name" sits minus six; the split
    cut "Event 7" to "vent 7" (meet-@-bowdoin-12-11-21-1-c.pdf), so the
    mile's rows joined the 55 dash."""
    left = ['Event 5  Girls 55 Meter Dash', '    Name                    School         Finals',
            '  1 Doe, Ann                 Belfast         7.80']
    right = ['Event 7  Girls 1 Mile Run', '    Name                    School         Finals',
             '  1 Roe, Bea                Camden          5:41.20']
    col = 60
    lines = []
    for i, (l, r) in enumerate(zip(left, right)):
        start = col - 7 if i == 0 else col - 4   # the header one left of Name - 6
        lines.append(l.ljust(start) + r)
    out = Sub5ColumnParser.split_pdf_columns('\n'.join(lines))
    assert 'Event 7  Girls 1 Mile Run' in out.splitlines(), out
    assert all(not l.rstrip().endswith(' E') for l in out.splitlines()), out


def test_age_group_labels():
    """USATF divisions go on the event as its age group; the event keeps
    its standard name (backend/sub5_summer.py)."""
    from backend.parser import age_group_of, strip_age_group
    cases = {'Girls 8&U Long Jump': '8 & Under', 'Women 15-16 Shot Put': '15-16',
             '100 Meter Dash Bantam Girls': 'Bantam', 'Boys 4x100 Meter Relay': None,
             'Boys 1600 Meter Run 7th/8th grade': None}
    for label, want in cases.items():
        assert age_group_of(label) == want, (label, age_group_of(label))
    assert strip_age_group('Girls 9-10 800 Meter Race Walk') == 'Girls 800 Meter Race Walk'
    # old Junior Olympic files: the parser takes the sex off the end first
    assert age_group_of('100 Meter Dash Youth') == 'Youth'
    # metres with no unit only where the whole event is metric
    from backend.sub5_summer import _value
    assert _value('3.45', 'Long Jump', metric=True) == 3.45
    assert _value('3.45', 'Long Jump', metric=False) is None
    assert _value('12-06.00', 'Shot Put') == 3.81


def test_colon_typed_for_decimal():
    """wiscassetgirls_may10.pdf typed "5:50:4" and a hurdles "19:91"; a mile
    time filed under the 100 stays as printed."""
    from backend.scraper_v2 import fix_colon_decimals
    data = {'events': [{'event': '1600 Meter Run', 'results': [{'result': '5:50:4'}]},
                       {'event': '100 Meter Hurdles', 'results': [{'result': '19:91'}]},
                       {'event': '100 Meter Dash', 'results': [{'result': '5:46'}]}]}
    fix_colon_decimals(data)
    assert [e['results'][0]['result'] for e in data['events']] == ['5:50.4', '19.91', '5:46']


def test_looselist_column_title_row_is_not_an_event():
    """A Hy-Tek relay's column titles ("Team    Relay    Finals",
    "Lane Team    Relay") read as an event header once the captions were
    stripped, filing every relay under "Team Relay" (smaa-1-1.pdf); a
    hand-typed header with captions ("DISCUS   HAND FAT PT") still reads."""
    ll = LooseListParser()
    assert ll._event_header('Team                       Relay       Finals', None) is None
    assert ll._event_header('Lane Team                  Relay', None) is None
    assert ll._event_header('DISCUS   HAND FAT PT', None) is not None


def test_looselist_tie_half_points_are_not_the_mark():
    """A tie's split points ("4-00.00   0.5") were read as the mark and the
    real mark glued to the school ('Warriors 4-00.00' / '0.5'; 16 rows in
    5 files, hampden-meet-results 2019)."""
    ll = LooseListParser()
    r = ll._parse_row('6     Cookson, Hunter          Warriors                4-00.00   0.5', False)
    assert (r['school'], r['result']) == ('Warriors', '4-00.00')
    r = ll._parse_row('6 Cookson, Hunter Warriors 4-00.00 0.5', False)
    assert r['result'] == '4-00.00'
    r = ll._parse_row('5     Bean, Koby               CEN                     4-04.00   2', False)
    assert (r['school'], r['result']) == ('CEN', '4-04.00')


def test_usatf_division_headers_with_gender_last():
    """USATF Junior Olympic Hy-Tek prints "100 Meter Dash 8 & Under Division
    Girls" (no event number, sex last); only the CC form was read, so
    LooseList won ResultsREG1JOTF7-9-12-1.htm with marks in the club."""
    text = '\n'.join([
        '100 Meter Dash 8 & Under Division Girls',
        '=' * 70,
        '    Name                    Year Team                    Seed    Finals',
        '=' * 70,
        '  1 Golden, Princess             Westchester            15.71      15.14',
        '  2 Moore, Alana                 Metro Eagles           15.68      15.16',
        '',
        'Long Jump 11-12 Division Boys',
        '=' * 70,
        '    Name                    Year Team                    Seed    Finals',
        '=' * 70,
        '  1 Flint, Allan                 Glencadia Bu         3.03m      3.30m',
    ])
    evs = Sub5ColumnParser('jo.htm', text=text).parse()['events']
    assert [(e['gender'], e['event_name'] if 'event_name' in e else e['event'], e.get('age_group')) for e in evs] == \
        [('Girls', '100 Meter Dash', '8 & Under'), ('Boys', 'Long Jump', '11-12')], evs
    assert evs[0]['results'][0]['school'] == 'Westchester'


def test_looselist_header_with_division_phrase():
    """"4x100 Meter Relay 17-18 Division Men" was over the 35-character
    header limit, so the relay rows joined the previous race (2016
    Resultsmaine.htm)."""
    assert LooseListParser()._event_header('4x100 Meter Relay 17-18 Division Men', None) is not None
    assert LooseListParser()._event_header('4x100 Meter Relay Intermediate Girls', None) is not None


def test_points_one_space_after_the_mark():
    """Tie points printed one space after a field mark ("16-04.00 2.33333",
    caribouboys_may9.htm) were run into it: "16-04.002"."""
    text = '\n'.join([
        'Event 28  Boys Long Jump',
        '=' * 71,
        '    Name                    Year School                  Finals  Points',
        '=' * 71,
        '  1 Al Ames                      Alpha                 19-07.00    10  ',
        '  4 Bo Bean                      Beta                  16-04.00 2.33333',
        '  4 Cy Cole                      Gamma                 16-04.00 2.33333',
        '  7 Di Dunn                      Beta                  15-08.00 .333333',
    ])
    rows = Sub5ColumnParser('hj.htm', text=text).parse()['events'][0]['results']
    assert [(r['result'], r.get('points')) for r in rows] == \
        [('19-07.00', 10.0), ('16-04.00', 2.33), ('16-04.00', 2.33), ('15-08.00', 0.33)], rows


def test_racetab_time_relays_and_mark_field_events():
    """RaceTab 3 headers: relays "Team ... Time Pts", field events "Name Yr
    Team Mark Wind H# Pts". The column parser read only the running events,
    so it won with half the meet (winthrop_april28.html: 152 of 307 rows)."""
    text = '\n'.join([
        '               Varsity Boys 4x800 Meter Relay               ',
        '=' * 60,
        '    Team                                          Time   Pts',
        '=' * 60,
        '  1 Alpha High School                         9:12.7     8',
        '  2 Beta High School A                        9:37.5     6',
        '                    Varsity Boys 1600 Meter Race Walk                     ',
        '=' * 74,
        '    Name                      Yr Team                           Time   Pts',
        '=' * 74,
        '  1 Al Ames                    9 Alpha High School           8:45.80     8',
        '  2 Bo Bean                      Beta High School            9:08.20     6',
        '                            Varsity Girls Discus Throw                             ',
        '=' * 83,
        '    Name                      Yr Team                           Mark  Wind H#   Pts',
        '=' * 83,
        '  1 Cy Cole                   10 Alpha High School            72-00   NWI  1     8',
        '  2 Di Dunn                      Beta High School             62-04   NWI  2     6',
    ])
    evs = Sub5ColumnParser('racetab.htm', text=text).parse()['events']
    got = [(e['gender'], e['event'], [(r.get('school'), r['result']) for r in e['results']]) for e in evs]
    assert got == [
        ('Boys', '4x800 Meter Relay', [('Alpha High School', '9:12.7'), ('Beta High School A', '9:37.5')]),
        ('Boys', '1600 Meter Race Walk', [('Alpha High School', '8:45.80'), ('Beta High School', '9:08.20')]),
        ('Girls', 'Discus', [('Alpha High School', '72-00'), ('Beta High School', '62-04')]),
    ], got


def test_layout_columns_near_the_left_edge_and_three_wide():
    """A coach's two-column sheet whose right column starts at x=37
    (april%2014%20at%20York.pdf) was never split (only x>=40 counted); a
    three-column sheet (york_may3.pdf) split once. A Hy-Tek row's grade
    column ("Al Ames   12 Alpha") still never counts."""
    left = ['100 METER DASH', '1 REASER  TH  13.7', '2 LOMASNEY  Y  14.2', '3 SPENCER  Y  14.2']
    right = ['200 METERS', '1 BENNETT  Y  23.6', '2 JANDREAU  TH  24.0', '3 MARTIN  Y  24.3']
    third = ['DISCUS', '1 Logan Archer  S  8  117-3', '2 Chase Gendron  NY  6  114-6', '3 Jack Neary  Y  4  104-01']
    rows = [f'{a:<37}{b:<40}{c}' for a, b, c in zip(left * 4, right * 4, third * 4)]
    out = Sub5ColumnParser.split_layout_columns('\n'.join(rows)).splitlines()
    assert [l.strip() for l in out if l.strip()] == \
        [l for l in left * 4] + [l for l in right * 4] + [l for l in third * 4], out
    hytek = '\n'.join(f'  {i} Al Ames{i:<20}   12 Alpha High School      {12 + i / 10:.2f}' for i in range(1, 20))
    assert Sub5ColumnParser.split_layout_columns(hytek) == hytek


def test_looselist_coach_sheet_rows():
    """Two-column York sheets: "4 X 400" is a relay, "LASSARD  TH 11:36.0"
    (code one space from the mark), "11.6--tie", a typed half inch, a
    winner's 8 points after the code ("Kayla Gray  L  8 8.36.6"), "TM P
    MARK" captions and an "800 WC" wheelchair race."""
    text = '\n'.join([
        'GIRLS MEET AT YORK',
        'YORK 129, LAKE 103, SEACOAST 66',
        '  4 X 800             TM P MARK',
        '1 York                Y  8 12.02.7',
        '2 Lake                L  6 12.48.4',
        '  RACEWALK',
        '1 Kayla Gray          L  8 8.36.6',
        '3 LASSARD              TH 11:36.0',
        '  100 DASH',
        '1 BENNETT, C          Y    11.6--tie',
        '  TRIPLE JUMP',
        '1   Sesmith             S    8   32-2 ½',
        '5   Thompson            S    1   17- ½',
        '  800 WC',
        '1   Kristina Kouros     C    1   2:57.4h',
    ])
    evs = LooseListParser().parse(text, 'york.pdf', 'Outdoor')['events']
    got = [(e['event'], e['is_relay'], [(r.get('athlete'), r['school'], r['result']) for r in e['results']])
           for e in evs]
    assert got == [
        ('4x800 Meter Relay', True, [(None, 'York', '12.02.7'), (None, 'Lake', '12.48.4')]),
        ('1600 Meter Race Walk', False, [('Kayla Gray', 'Lake', '8.36.6'), ('LASSARD', 'TH', '11:36.0')]),
        ('100 Meter Dash', False, [('BENNETT, C', 'York', '11.6')]),
        ('Triple Jump', False, [('Sesmith', 'Seacoast', '32-2.5'), ('Thompson', 'Seacoast', '17-0.5')]),
        ('800 Meter Run Wheelchair', False, [('Kristina Kouros', 'C', '2:57.4h')]),
    ], got


def test_agate_labels_on_their_own_lines():
    """MaineToday agate (wellsboys4_30.htm, greelyboys_may3.pdf,
    cheverusboys_may14.pdf): "1,600" and "3,200" labels, a label on its own
    line after a wrapped score line, 3-digit field marks, feet'inches,
    "18-5 1/2", a note on the label, relays with no places."""
    from backend.parsers.newsprint import AgateParser
    text = '\n'.join([
        'MaineToday.com',
        'Cape 92.66, Fryeburg 91.66, Wells 67 , Greater Portland',
        'Christian 17.66',
        '3,200 relay',
        '1. Fryeburg, 9:59.8; 2. Cape, 10:09.0.',
        '100',
        '1. Vigent (W) 11.0; 2. Lail (FA) 12.6.',
        '1,600',
        '1. Moody (CE) 4:37.3; 2. Even (FA) 4:53.7.',
        'Discus 1. Tomkins (FA) 106-07; 2. Beaulieu (W) 91-08.',
        "Long jump (names jumbled): King, G, 17'11; N. Fortier, SV, 17'6.5.",
        'Triple jump 1. Howland (K) 36-11; 2. Hays (K) 34-9 1/2.',
        '4 x 100 Relay: NYA, 48.2; Greely, 48.6',
    ])
    evs = AgateParser().parse(text, 'wellsboys4_30.htm', 'Outdoor')['events']
    got = [(e['event'], [r['result'] for r in e['results']]) for e in evs]
    assert got == [('4x800 Meter Relay', ['9:59.8', '10:09.0']), ('100 Meter Dash', ['11.0', '12.6']),
                   ('1600 Meter Run', ['4:37.3', '4:53.7']), ('Discus', ['106-07', '91-08']),
                   ('Long Jump', ['17-11', '17-6.5']), ('Triple Jump', ['36-11', '34-9.5']),
                   ('4 x 100 Relay', ['48.2', '48.6'])], got


def test_field_relay_jumper_points_share_and_relay_continuation_page():
    """Results.htm-Relays "Boys Long Jump Relay B - LJ - IN": the team
    points share after a jumper's mark ("21-07.50    2.66") was read as the
    mark. New England indoor 4x400: a continuation page's rows sit right of
    the first page's columns, and every one was lost."""
    text = '\n'.join([
        'Event 18  Boys Long Jump Relay B - LJ - IN',
        '=' * 73,
        '    Name                    Year School                  Seed     Finals ',
        '=' * 73,
        '  1 Al Ames                      Alpha                          21-07.50    2.66',
        '  2 Bo Bean                      Beta                           19-09.00    2   ',
        '',
        '  Girls 4x400 Meter Relay',
        '=' * 67,
        '    School                                               Finals H#',
        '=' * 67,
        "  1 Alpha-MA 'A'                                       3:55.70    5",
        ' ....Girls 4x400 Meter Relay',
        "  2 Beta-CT 'A'                                                       3:57.44   5",
        '    1) Williams, Kiylah 12                               2) Duncan, Ann 11',
        "  3 Gamma-RI 'A'                                                      4:01.22   4",
    ])
    evs = Sub5ColumnParser('relays.htm', text=text).parse()['events']
    got = [(e['event'], [(r.get('school'), r['result']) for r in e['results']]) for e in evs]
    assert got[0] == ('Long Jump', [('Alpha', '21-07.50'), ('Beta', '19-09.00')]), got
    assert got[1] == ('4x400 Meter Relay', [("Alpha-MA 'A'", '3:55.70'), ("Beta-CT 'A'", '3:57.44'),
                                            ("Gamma-RI 'A'", '4:01.22')]), got


def test_field_team_totals_with_doubled_squad_letters():
    """phimu04b.htm "Boys High Jump Team": "Old Town AA" 16-07 is three jumpers' sum, not an athlete's mark."""
    text = '\n'.join([
        'Boys High Jump Team', '=' * 71,
        '    Name                    Year School                  Finals  Points', '=' * 71,
        '  1 Old Town AA                  Old Town              16-07.00    10  ',
        '  2 Presque Isle AA              Presque Isle          10-06.00     8  ',
        '  3 Matanawcook BB               Mattanawcook          10-00.00     4  ',
    ])
    evs = Sub5ColumnParser('phimu04b.htm', text=text).parse()['events']
    assert evs[0]['is_relay'] and not any(r.get('athlete') for r in evs[0]['results']), evs


def test_collateral_guards_for_the_column_and_agate_fixes():
    """Found by the run_all / compare2 check: a collapsed single-space relay
    row is not read past the column (KVAC-Small-Medium-May-28-2021.pdf, where
    the loose-list reading is whole); a left list's points cell is no
    column start when a farther column has the votes (APR-14-RESULTS.pdf);
    "Boys 4 x 100" is a relay header; agate text wrapped mid-label still
    reads ("High" / "jump:1."), and an entry is not taken for a label
    ("C. King, G, 5-2. Shot Put:")."""
    from backend.parsers.newsprint import AgateParser
    text = '\n'.join([
        'Event 1 Girls 4x800 Meter Relay',
        '=' * 80,
        'School Seed Finals Points',
        '=' * 80,
        "1 Morse High School 'A' 11:16.66 10:47.74 10",
    ])
    evs = Sub5ColumnParser('kvac.pdf', text=text).parse()['events']
    assert sum(len(e['results']) for e in evs) == 0, evs
    rows = []
    for i in range(1, 16):
        rows.append(f'    NAME{i:<14}  TH   1:04.{i:02d}   5       DOW{i:<10}  TH   31.{i:02d}')
        rows.append(f'{"":42}{i}   PINETTE{i:<8} W    24.{i:02d}     6')
    cols = Sub5ColumnParser.split_layout_columns('\n'.join(rows)).splitlines()
    assert any(l.rstrip().endswith('1:04.01   5') for l in cols), cols[:3]
    assert LooseListParser()._event_header('Boys 4 x 100', None) == ('Boys', '4 x 100')
    # (an exhibition relay with no place: kept, flagged)
    assert LooseListParser()._parse_unranked_row('x   YORK B         Y    54.34', True) == \
        {'school': 'YORK', 'result': '54.34', 'athletes': [], 'grade': '', 'type': 'Finals', 'exhibition': True}
    text = '\n'.join([
        'Gray', 'Gray-New Gloucester 70', 'Lake Region 65 Greely 44',
        '3200 relay:1. Greely 8:55;', '2. Lake Region 9:37. High', 'jump:1. Burke (Gr) 6-0; 2.',
        "OGrady (LR) 5-10. Long jump:1. Brookes", '(GNG) 17-4; 2. C. King, G, 5-2. Shot Put: M. Burgess, G, 52-6.',
    ])
    evs = AgateParser().parse(text, 'gray15april04b.htm', 'Outdoor')['events']
    assert [(e['event'], len(e['results'])) for e in evs] == \
        [('4x800 Meter Relay', 2), ('High Jump', 2), ('Long Jump', 2), ('Shot Put', 1)], evs


def test_milesplit_xc_title_variants_and_tight_columns():
    """Hy-Tek / RaceTab sheets the MileSplit queue left unread: level and class prefixes and typed slips in
    the race title, a school cut to its column one space before the time, a name filling its column one
    space before the year, a course-record flag on the time, RaceTab 2008 "mm:ss:hh" times, "Wells  High
    School" printed with a double space, typed "14.55" for 14:55, relay events closing the race above."""
    from backend import milesplit as ms
    assert ms.xc_header('Junior High Boys 1.5 Mile Run') == ('Boys', '1.5 Mile', 'Middle School')
    assert ms.xc_header('Division 1             Varsity Boys 5000 Meter Run ') == ('Boys', '5k', 'Division 1')
    assert ms.xc_header('Varsrity Boys 2.93 Mile Run') == ('Boys', '2.93 Mile', 'Varsity')
    assert ms.xc_header('Class B Boys 5K Run') == ('Boys', '5k', 'Class B')
    assert ms.xc_header('Mens 3,000 Meters Middle School Results') == ('Boys', '3k', 'Middle School')
    assert ms.xc_header('Boys 1.5 Mile Run CC 6TH GRADE') == ('Boys', '1.5 Mile', '6th Grade')
    assert ms.xc_header('Event 1  Boys 5k Combinded Results') is None          # an all-classes re-ranking
    assert ms.xc_header('Event 3  Girls 3 x 1.7 Mile Relay') is None          # team times
    assert ms.xc_header('Event 2  Boys JV') is None and ms.xc_header('Event 2  Boys JV', True) == ('Boys', '', 'JV')
    text = '\n'.join([
        '                   Varsity Girls 5000 Meter Run                   ',
        '=================================================================',
        '    Name                  Yr Team                      Time   Pts',
        '-----------------------------------------------------------------',
        '  1 Tristan Butterfield   SO Orono                 14:24.01R     1',
        '  2 Jillian Richardson    10 Edward Little High S 21:47.00      2',
        '  3 Maquila Dimasrantonio 11 Massabesic High Scho  21:48.00     3',
        ' 78 Tristan Brown            Wells  High School    21:03.14   78',
        ' 98 Abendroth,               Wells                24:02:00     33 ',
        ' 99 Max Knutsen              SP                      15.36     --',
        'Event 3  Girls 3 x 1.7 Mile Relay',
        '  1 George Stevens Academy  \'A\'                        34:58.14  ',
    ])
    ev, _ = ms.parse_xc(text)
    rows = ev[0]['results']
    assert [(r['place'], r['school'], r['result']) for r in rows] == [
        (1, 'Orono', '14:24.01'), (2, 'Edward Little High S', '21:47.00'), (3, 'Massabesic High Scho', '21:48.00'),
        (78, 'Wells High School', '21:03.14'), (98, 'Wells', '24:02.00'), (99, 'SP', '15:36')], rows
    assert rows[2]['athlete'] == 'Maquila Dimasrantonio' and rows[2]['grade'] == '11'


def test_milesplit_xc_ruler_sheets_and_mixed_events():
    """Five K Sport / SparkFlashGap sheets under an "=====" ruler (a name run past its column, a header
    typed off its ruler, "*** TEAM SCORE ***" blocks), a Hy-Tek Mixed event printed by sex under
    "Results - Women ...", and Run In A Race "Time Pace Year Team" rows."""
    from backend import milesplit as ms
    ruler = '\n'.join([
        'Parker Pruett Middle School XC meet - 1.71 MILES',
        'Boyss 1.71 Mile Run',
        'Place TmPl No.  Name                   G G School           Time  ',
        '===== ==== ==== ====================== = = ================ ===== ',
        '    1    1  192 Joshua Bell            M 8 Blue Hill        11:22 ',
        '    2    2  314 Sean Murray            M 8 Tremont          11:30 ',
        '    3       292 Ian Brenner-Simpson    M   Mountain View    11:31 ',
        '                  *********** BOYS TEAM SCORE **********',
        '  1. Blue Hill       ',
        '            1    5   10   13   14  (20) (27) =    43',
    ])
    ev, rk = ms.parse_xc_ruler(ruler)
    assert [(e['event'], e['gender'], len(e['results'])) for e in ev] == [('1.71 Mile Run CC', 'Boys', 3)], ev
    assert ev[0]['results'][2]['school'] == 'Mountain View' and rk[0]['teams'][0]['score'] == 43
    cols = [(0, 5, 'place'), (6, 10, 'tmpl'), (11, 15, 'na'), (16, 34, 'yr'), (35, 38, 'yr'), (39, 59, 'school'), (60, 65, 'time')]
    r = ms._ruler_cut('   11    9  268 Evan Schneider         Loranger Memorial Sc 15:46 ', cols)
    assert (r['place'], r['team_place'], r['athlete'], r['school'], r['result']) == (11, 9, 'Evan Schneider', 'Loranger Memorial Sc', '15:46')
    hy = '\n'.join([
        'Event 8 Mixed 2.6 Mile Run Race # 8',
        '================================================================',
        '    Name                    Year School                  Finals',
        '================================================================',
        'Results - Women 2.6 Mile Run',
        '  1 Johnson, Margaret        WJR BRUN                  19:29.60',
        'Results - Men 2.6 Mile Run',
        '  1 Shaughnessy, Will        MSR BRUN                  13:22.68',
    ])
    ev, _ = ms.parse_xc_any(hy)
    assert [(e['event'], e['gender'], len(e['results'])) for e in ev] == \
        [('2.6 Mile Run CC Race 8', 'Girls', 1), ('2.6 Mile Run CC Race 8', 'Boys', 1)], ev
    ria = '\n'.join([
        'Boys 4k Run',
        'Place     Bib # Name                      Time        Pace  Year  Team           ',
        '    1      90   Henry Horne               12:55.32    5:12  11    Freeport            ',
        '    1  351 Sands, Jeremiah 17:13.19 3',
    ])
    ev, _ = ms.parse_xc_any(ria)
    assert [(r['athlete'], r['grade'], r['school']) for r in ev[0]['results']] == [('Henry Horne', '11', 'Freeport')]


def test_milesplit_xc_tab_lists_and_team_rows():
    """Loose tab sheets (a header whose first cell is the race, "Place`", "9.26" typed for 9:26, a
    "Place Team Time" relay-total table that is no race), typed "1 Name (School) 22:57" lists, and a team
    row whose score sits one space after a cut name."""
    from backend import milesplit as ms
    tab = '\n'.join(['Freshman Boys 1.7 Mile Run\t\t\t\t', '\tBoys Freshman\tName\tSchool\tTime',
                     '\t1\tDowning\tGorham\t10:30', '\t2\tHowland\tScarborough\t10.34'])
    ev, _ = ms.parse_xc_tab(tab, loose=True)
    assert [(e['event'], e['gender'], [r['result'] for r in e['results']]) for e in ev] == \
        [('1.7 Mile Run CC Freshman', 'Boys', ['10:30', '10:34'])], ev
    ev, _ = ms.parse_xc_tab('Place\tTeam\t\tTime\n1\tBrunswick \'A\'\t\t58:38:00', loose=True)
    assert not any(e['results'] for e in ev)
    ev, _ = ms.parse_xc_lists('Girls\n1 Alexa Johnson (Narraguagus) 22:57\n14 Jack Farnsworth (Sumner)22:29')
    assert [(r['place'], r['athlete'], r['school']) for r in ev[0]['results']] == \
        [(1, 'Alexa Johnson', 'Narraguagus'), (14, 'Jack Farnsworth', 'Sumner')]
    text = '\n'.join([
        'Event 2  Boys 2 Mile Run CC', '    Name                    Year School                  Finals  Points',
        '  1 A B                    Presque Isle Middle Sc     12:00.00     1',
        '                                   Team Scores',
        ' 4 Presque Isle Middle Schoo 102    9    21    22     24    26    27',
    ])
    _, rk = ms.parse_xc(text)
    t = rk[0]['teams'][0]
    assert (t['team'], t['score'], t['places']) == ('Presque Isle Middle Schoo', 102, [9, 21, 22, 24, 26, 27]), t


def test_milesplit_xc_scoring_place_columns_names_and_coops():
    """"SCORING PLACE FIRST NAME LAST NAME TEAM TIME" (place in the second column, unscored rows 'x');
    'Lutters,, Eliana'; a name cut at 20 characters that runs into the grade; co-op labels kept."""
    from backend import milesplit as ms
    tab = '\n'.join(['Boys 2 Mile Run', 'SCORING\tPLACE\tFIRST NAME\tLAST NAME\tTEAM\tTIME',
                     '1\t1\tTodd\tKenny\tBath\t12:59', 'x\t2\tAl\tBee\tTripp\t13:10'])
    ev, _ = ms.parse_xc_tab(tab, loose=True)
    assert [(r['place'], r['athlete'], r.get('team_place')) for r in ev[0]['results']] == \
        [(1, 'Todd Kenny', 1), (2, 'Al Bee', None)], ev
    assert ms.xc_name('Lutters,, Eliana') == 'Eliana Lutters'
    assert ms.canon('Houlton/GHCA') == 'Houlton/GHCA' and ms.canon('Boothbay/Wiscasset') == 'Boothbay/Wiscasset'
    assert ms.canon('Maine School of') == 'Maine School of Science and Mathematics'


def test_hytek_record_line_is_not_the_meet_date():
    """'Meet: * 17:56.69  9/29/2012  Name' is when a record was set; the title dates the meet,
    and a title's session time ('Week 2:55 - 1/15/05') is not a record."""
    from backend.parser import Sub5ColumnParser
    text = '\n'.join([
        '             2013 Maine XC Festival of Champions - 10/5/2013', '                               Belfast, ME',
        '  Event 1  Girls 5k Run CC', '=' * 60,
        '      Course: # 17:48.00  10/30/2004  Cassie Hintz, Old Town',
        '        Meet: * 17:56.69  9/29/2012   Bethanie Brown, Waterville',
        '    Name                    Year School                  Finals  Points', '=' * 60,
        '  1 Kialeigh Marston          SO Bonny Eagle           18:42.94    1',
        '  2 Shannon Conley            SR South Portland        18:59.21    2'])
    assert Sub5ColumnParser('foc13girlsoverall.txt', text=text).parse()['date'] == '2013-10-05'


def test_audit_fixes_2026_10_21():
    """Heats restarting at place 1 under one event ("Results - Unseeded A", "Grade 9/10 - Men") are
    races of their own; a place typed twice takes the next; XCRun DNF rows are kept; an untitled
    RunScore team list is read; a wrapped Hy-Tek license line and a mixed-case "Hy-Tek's" header."""
    from backend.parser import _SECTION2_RE
    assert _SECTION2_RE.match('Results - Unseeded A') and _SECTION2_RE.match('Grade 9/10 - Men')
    assert not _SECTION2_RE.match('Results - Women') and not _SECTION2_RE.match('Results - Men Large School')
    from backend.parsers.xcrun import _ROW_DNF
    assert _ROW_DNF.match('DNF    34    0    ALEXANDRA CULP                     WINTHROP                  :   : 0.0')
    from backend.parsers.xcscores import parse_xc_team_scores
    rs = '\n'.join(['  157       142 PATRICK COX                   M OLD ORCHARD BEACH         36:33', '',
                     '  1. YARMOUTH HIGH SCHOOL     ', '            2    3    4    5    7  (19) (26) =    21',
                     '  2. FREEPORT HIGH SCHOOL     ', '            1    8   10   11   31  (56) (70) =    61'])
    b = parse_xc_team_scores(rs)
    assert [(t['team'], t['score'], t['places'][:5]) for t in b[0]['teams']] == \
        [('YARMOUTH HIGH SCHOOL', 21.0, [2, 3, 4, 5, 7]), ('FREEPORT HIGH SCHOOL', 61.0, [1, 8, 10, 11, 31])], b
    from backend.scraper_v2 import hytek_header_meta, not_a_title
    h = hytek_header_meta('Licensed to Down East Sports Timing - Contractor License\n'
                          "                 HY-TEK's Meet Manager 10/24/2025 07:06 AM\n"
                          '        YORK COUNTY XC FESTIVAL 10 23 - 10/23/2025\n             NOBLE\n           Results\n')
    assert (h['meet'], h['venue']) == ('YORK COUNTY XC FESTIVAL 10 23', 'NOBLE'), h
    h = hytek_header_meta("Caribou High School          Hy-Tek's MEET MANAGER 2:33 PM 9/13/2025 Page 1\n"
                          '2025 Caribou XC Invitational - 9/13/2025\n9/13/2025\nResults\n')
    assert h['meet'] == '2025 Caribou XC Invitational', h
    assert not_a_title('at Bucksport High School') and not_a_title('Event 4 Boys 5k Run CC') and \
        not_a_title('Biddeford   Bonny Eagle   Cheverus   Deering') and not not_a_title('Bucksport Invitational')


def test_milesplit_bulk_printed_points_and_held_races():
    """milesplit_bulk: a recount that misses the sheet's tie rule is accepted only when every team's places
    are its runners' printed team points (no scorer lost); a race already held at the same times is not
    stored twice."""
    from backend import milesplit_bulk as mb
    rows = [{'place': p, 'athlete': 'R%d' % p, 'school': s, 'result': '20:%02d' % p, 'team_place': tp}
            for p, s, tp in [(1, 'A', 1), (2, 'A', 2), (3, 'B', 3), (4, 'A', 4), (5, 'A', 5), (6, 'B', 6),
                             (7, 'A', 7), (8, 'B', 8), (9, 'B', 9), (10, 'B', 10)]]
    doc = {'events': [{'event': '5k Run CC', 'gender': 'Boys', 'results': rows}],
           'team_rankings': [{'kind': 'xc', 'gender': 'Boys', 'event_idx': 0, 'teams': [
               {'team': 'A', 'score': 19, 'places': [1, 2, 4, 5, 7]}, {'team': 'B', 'score': 36, 'places': [3, 6, 8, 9, 10]}]}]}
    assert mb.printed_points_agree(doc)
    doc['team_rankings'][0]['teams'][0].update(score=20, places=[1, 2, 4, 5, 8])   # not A's printed points
    assert not mb.printed_points_agree(doc)
    mb._HELD_RUNNERS[(1999, 'XC')] = {'held': mb._near({'events': [{'results': [dict(r, result='20:%02d.4' % r['place']) for r in rows]}]})}
    assert mb.race_homes(doc, 1999, 'XC') == ['held']


# XCRun team pages posted without the overall list (Boothbay 2012, Auburn MS
# 2021): each team's runners under "TEAM  Places: N", two teams per line, a
# long name wrapped onto the next line, a team's first runner printed on the
# other block's header line.
XCRUN_TEAM_PAGES = """\
                                 PINE RIDGE CROSS COUNTRY
 09/12/2012                            BOYS RACE
        Place TEAM                Points     SCORES                                        Ave Time       Spread
          1    ASHFORD               15       1     2     3         4      5                :17:10        0:40
          2    BELMONT               40       6     7     8         9     10                :18:30        0:30

      ASHFORD                   Places:  15                             BELMONT                       Places:  40
1     ARLO VANTREE         11      0:16:50        5:25        6         CODY MARLOWE            11       0:18:10     5:51
2     BENNETT ROSSI        10      0:17:00        5:28        7         DEXTER                  12       0:18:20     5:54
3     CALEB ORMSBY          9      0:17:10        5:31                  FAIRWEATHER-HOLM
4     DARIUS PELL          12      0:17:20        5:35        8         EZRA QUILL               9       0:18:30     5:57
5     EAMON TRASK          11      0:17:30        5:38        9         FINN GALLOWAY           10       0:18:40     6:00
      CARVER                    Places:   0                   10        GUS HARTWELL            10       0:18:50     6:03
11    HUGO LARK            10      0:19:30        6:17        12        IAN MOSS                11       0:19:40     6:20
"""


def test_xcrun_team_pages_rebuild_the_race_in_place_order():
    from backend.parsers.xcrun import XCRunTeamPagesParser
    assert XCRunTeamPagesParser.matches(XCRUN_TEAM_PAGES)
    out = XCRunTeamPagesParser().parse(XCRUN_TEAM_PAGES, 'BoysScores.pdf', 'XC')
    ev, = out['events']
    rows = ev['results']
    assert ev['gender'] == 'Boys' and [r['place'] for r in rows] == list(range(1, 13))
    assert rows[6]['athlete'] == 'Dexter Fairweather-Holm'          # (the wrapped name)
    assert rows[10]['school'] == 'Carver' and rows[11]['school'] == 'Belmont'
    assert rows[0]['result'] == '16:50' and rows[0]['grade'] == '11'
    assert out['date'] == '2012-09-12'
    assert qaqc.xc_verify_parsed(out)['status'] == 'verified'
    # (a page that also holds the overall PLC BIB PTS list is XCRunParser's)
    assert not XCRunTeamPagesParser.matches('PLC BIB    PTS   NAME   TEAM   TIME\n' + XCRUN_TEAM_PAGES)


# Hand-made sheets with the place column after the name (Caribou 2005,
# Cheverus / SMAA second-seven 2008, Lee Academy 2020): typed cells matched to
# the header's fields; a team-score table beside the list is dropped.
PLACE_LATER = """\
      BOYS Cross Country Meet 9-14-05
                     NAME       C       TEAM   TIME IN   PLACE
Arlo Vantree                            AVE     15:05      1
Bennett Rossi                           BEL     15:37      2
Caleb Ormsby                            AVE     15:43      3
Darius Pell                              BEL    15:48      4
Eamon Trask     AVE    16:01   5
"""

PLACE_LATER_SCORES = """\
First     Last             School   Place        Score        Time                    Score
Arlo      Vantree          A                 1            1   16:11 Ashford       A      17
Bennett   Rossi            B                 2            2   16:17 Belmont       B      40
Caleb     Ormsby           A                 3            3   16:49
Darius    St. Pell         A                 4                16:53
Eamon     Trask            B                 5            4   16:58
"""


def test_place_later_tables():
    from backend.parsers.headertable import PlaceLaterTableParser
    out = PlaceLaterTableParser().parse(PLACE_LATER, 'caribou9_14b.pdf', 'XC')
    rows = out['events'][0]['results']
    assert out['events'][0]['gender'] == 'Boys'
    assert [(r['place'], r['athlete'], r['school'], r['result']) for r in rows][::4] == [
        (1, 'Arlo Vantree', 'AVE', '15:05'), (5, 'Eamon Trask', 'AVE', '16:01')]
    out = PlaceLaterTableParser().parse(PLACE_LATER_SCORES, 'XC_8_28_boys.pdf', 'XC')
    rows = out['events'][0]['results']
    assert [r['place'] for r in rows] == [1, 2, 3, 4, 5]
    assert rows[0]['athlete'] == 'Vantree, Arlo' and rows[0]['school'] == 'A' and rows[0]['team_place'] == 1
    assert rows[3]['athlete'] == 'St. Pell, Darius' and 'team_place' not in rows[3]
    assert rows[1]['result'] == '16:17'                 # ("16:17 Belmont": the side table set apart)
    assert rows[4]['team_place'] == 4                   # (not the side table's 17 / 40)


# A timer's field names over a place-first sheet (MVC preview 2013):
# "ovrallplc lname fname ltime team pts", the clock's zero hour, 0 points for
# a non-scorer, points run into the team.
TIMER_FIELDS = """\
ovrallplc   lname           fname      ltime         team          pts
    1       VANTREE         ARLO       00:17:24.26                  0
    2       ROSSI           BENNETT    00:17:55.46   ASHFORD       1
    3       ORMSBY          CALEB      00:18:03.68   BELMONT       2
    4       PELL            DARIUS 00:18:10.57       ASHFORD       3
    5       TRASK           EAMON      00:18:19.83   CEDAR VALLEY0
    6       QUILL           EZRA       00:18:26.27   CEDAR VALLEY 4
"""


def test_header_table_timer_fields():
    from backend.parsers.headertable import HeaderTableParser
    out = HeaderTableParser().parse(TIMER_FIELDS, 'mvcpreviewboys_sept25.pdf', 'XC')
    rows = out['events'][0]['results']
    assert [r['place'] for r in rows] == [1, 2, 3, 4, 5, 6]
    assert rows[0]['result'] == '17:24.26' and 'team_place' not in rows[0]
    assert rows[1]['athlete'] == 'Rossi, Bennett' and rows[1]['team_place'] == 1
    assert rows[3]['athlete'] == 'Pell, Darius' and rows[3]['result'] == '18:10.57'
    assert rows[4]['school'] == 'Cedar Valley' and rows[5]['school'] == 'Cedar Valley'
    assert rows[5]['team_place'] == 4


UNPLACED_LIST = """\
Medfield 29, Belmont 66

Arlo Vantree (MED) 16:38
Bennett Rossi (Bel) 16:55
Caleb O’Mara (MED) 16:58
Darius Pell ((MED) 17:08
Eamon Trask (Bel) 17:32
Ezra Quill (Bel) 17:33
Finn Gall (MED) 17:38
Gus Hart (Bel) 17:41
Hugo Lark (MED) 17:53
"""

UNPLACED_PARAGRAPH = """<p>Girls` meet results: Ashford-27, Belmont-40</p><p> Vantree(A)-19:34, L. Rossi(B)-19:53,
Ormsby(A)-21:11, Pell(A)-21:42, Trask(B)-21:44, Quill(B)-21:45, ME
Gall(A)-21:57</p><p>Boys` Meet Results: Ashford-19</p><p> Hart(A)-16:43, Lark(B)-17:02, Moss(A)-17:34,
Nash(A)-17:40, Oake(B)-17:45</p>"""

COMMA_LIST = """\
Boys Results
1, Vantree, Ash Hill 17:11.79;
2, Bennett Rossi, North Bay 17:29.36;
3, Caleb Ormsby, Ash Hill 17:45.49;
4, Darius Pell, Cedar 18:05.39;
5, Eamon Trask, North Bay 18:37.91;
6, Ezra Quill, Cedar 18:44.48;
7, Finn Gall, Ash Hill 19:07.45;
8, Gus Hart, Cedar 19:17.99;
"""

TEAM_FIRST = """\
     Team    #          Name             Time               Team    #           Name              Time
1     Ash   303     Vantree, Arlo       0:16:23      9     Bel    295      Rossi, Ben           0:19:37
2     Bel   452     Ormsby, Cal         0:17:09      10    Ash    293     Pell, Dan            0:19:40
3     Ash   456   Trask, Eamon          0:17:31      11    Bel    351    Quill, Ezra           0:19:47
4     Ash   301       Gall, Finn        0:17:42      12    Ash    287     Hart, Gus            0:20:12
5     Bel   292      Lark, Hugo         0:17:42      13    Bel    305      Moss, Ian            0:20:49
6     Bel   451     Nash, Jon           0:17:58      14    Ash    Unk      Oake, Kit            0:26.:38
7     Ash   458    Pike, Lou            0:18:05      15    Bel    300       Reed, Max           0:34.22
8     Bel   280 Abdirahman, Ned         0:18:11      16    Ash    442     Shaw, Nat            0:35:22
"""

PLACE_TIME_NAME = """\
Boys Results
   1    18:09 Arlo Vantree SP               9      21:45 Ian Moss SC
   2    18:43 Ben Rossi SP                  10     27 :45 Jon Nash SC
   3    19:09 Cal Ormsby S                  11     29:07 Kit Oake
   4    19:13 Dan Pell S
   5    19:18 Eamon Trask SP
   6    19:20 Ezra Quill SP
   7    19:29 Finn Gall SC
   8    19:52 Gus Hart SP
"""


def test_xclist_lists_without_places_and_odd_row_orders():
    from backend.parsers.xclist import XCListParser
    rows = XCListParser().parse(UNPLACED_LIST, 'medfieldboys9_21.pdf', 'XC')['events'][0]['results']
    assert len(rows) == 9 and [(r['place'], r['athlete'], r['school']) for r in rows][:4] == [
        (1, 'Arlo Vantree', 'MED'), (2, 'Bennett Rossi', 'Bel'), (3, 'Caleb O’Mara', 'MED'),
        (4, 'Darius Pell', 'MED')]
    evs = XCListParser().parse(UNPLACED_PARAGRAPH, 'ashford9_16.htm', 'XC')['events']
    assert [(e['gender'], len(e['results'])) for e in evs] == [('Girls', 7), ('Boys', 5)]
    assert evs[0]['results'][1]['athlete'] == 'L. Rossi' and evs[0]['results'][6]['school'] == 'A'
    rows = XCListParser().parse(COMMA_LIST, 'ashinvite.pdf', 'XC')['events'][0]['results']
    assert (rows[1]['athlete'], rows[1]['school'], rows[1]['result']) == ('Bennett Rossi', 'North Bay', '17:29.36')
    rows = XCListParser().parse(TEAM_FIRST, 'ashboys.pdf', 'XC')['events'][0]['results']
    assert [r['place'] for r in rows] == list(range(1, 17))
    assert (rows[0]['athlete'], rows[0]['school'], rows[0]['result']) == ('Vantree, Arlo', 'Ash', '16:23')
    assert rows[7]['athlete'] == 'Abdirahman, Ned' and rows[13]['athlete'] == 'Oake, Kit'
    assert rows[13]['result'] == '26:38' and rows[14]['result'] == '34:22'     # (the sheet's typos)
    rows = XCListParser().parse(PLACE_TIME_NAME, 'sanfordboys_oct2.pdf', 'XC')['events'][0]['results']
    assert [r['place'] for r in rows] == list(range(1, 12))
    assert (rows[0]['athlete'], rows[0]['school'], rows[0]['result']) == ('Arlo Vantree', 'SP', '18:09')
    assert rows[9]['result'] == '27:45' and rows[10]['athlete'] == 'Kit Oake'


def test_unplaced_hytek_rows_and_shifted_font_text():
    from backend.scraper_v2 import number_unplaced_hytek, unshift_font_text
    rows = '\n'.join('    Runner %s          %s Ashford             1%d:%02d.65 F        5:17.17'
                     % (chr(65 + k) + chr(97 + k) * 3, 'SR' if k % 2 else '17', 3 + k // 6, 10 + k)
                     for k in range(12))
    out = number_unplaced_hytek('  1  Boys   2.6 Mile Run\n====\n    Name                     Age Team\n====\n' + rows)
    lines = out.splitlines()[4:]
    assert lines[0].startswith('  1 Runner Aaaa') and lines[11].startswith(' 12 Runner Llll')
    assert ' 17 ' not in lines[0] and ' SR ' in lines[1]        # (an age is no grade: left blank)
    assert number_unplaced_hytek(rows.splitlines()[0]) == rows.splitlines()[0]
    plain = 'Team  Name  Time\n' + '\n'.join('%d  Ash  Vantree, Arlo  1%d:2%d' % (k, k, k) for k in range(10))
    shifted = ''.join(c if c in ' \n' else chr(ord(c) - 29) for c in plain)
    assert unshift_font_text(shifted) == plain
    assert unshift_font_text(plain) == plain


def test_team_cut_by_a_double_space_and_bib_after_place():
    from backend.scraper_v2 import complete_cut_teams
    from backend.parsers.xclist import XCListParser
    rows = [{'athlete': 'R%d' % k, 'school': s} for k, s in enumerate(
        ['Ashford', 'John Bapst', 'John', 'John Bapst', 'John Bapst', 'Spruce Mt', 'Spruce', 'Spruce Mt', 'Spruce Mt'])]
    data = {'events': [{'results': rows}]}
    complete_cut_teams(data, '  3 R2       FR <span class=GramE>John<span>&nbsp; </span>Bapst</span>  20:32\n'
                             '  7 R6       6 SPRUCE                :17:41.0\n')
    assert rows[2]['school'] == 'John Bapst'        # (printed "John  Bapst": one team)
    assert rows[6]['school'] == 'Spruce'            # (printed "SPRUCE" alone: another entry)
    bib = ('Finish                                                     Finish\n'
           'Order       BIB#   Name                     School         Time\n' +
           ''.join('  %2d         %d   Runner %s          Ashford        1%d:%02d.4\n'
                   % (k, 340 + 3 * k, chr(64 + k) * 4, 8 + k // 6, 10 + k) for k in range(1, 11)))
    rows = XCListParser().parse(bib, 'leavitt_boys.pdf', 'XC')['events'][0]['results']
    assert [r['place'] for r in rows] == list(range(1, 11)) and rows[0]['athlete'] == 'Runner AAAA'


def test_windows_1252_nbsp_padding_in_a_hytek_txt(tmp=None):
    """Latin-1 non-breaking spaces typed as a fixed-width row's padding
    ("Diego\\xa0Villamarin\\xa0\\xa0\\xa0JR St. Dominic"): read as spaces; a
    stray one beside an ordinary space ("Calvin\\xa0 Nelson") is dropped."""
    import json, tempfile
    from backend.scraper_v2 import _parse_one_file
    import json as _json
    head = (b'Boys 5000 Meter Run Class C\r\n\r\nResults - Men Class C\r\n'
            b'  1 Arlo Vantree              SR Ashford               17:19.64    1\r\n')
    body = b''.join(b' %2d %s%s%s %s Cedar Valley Academy  1%d:%02d.%02d    %d\r\n' % (
        k, b'Runner', b'\xa0', (b'X' * k).ljust(18, b'\xa0'), b'JR', 7 + k // 8, 20 + k, k, k)
        for k in range(2, 12))
    stray = b' 12 Calvin\xa0 Nelson             SO Ashford               19:59.10   12\r\n'
    d = tempfile.mkdtemp()
    src, out = os.path.join(d, 'class-c-boys.txt'), os.path.join(d, 'out.json')
    open(src, 'wb').write(head + body + stray + b'\x92')     # (\x92: not utf-8)
    _parse_one_file((src, out, 'XC'))
    rows = _json.load(open(out))['events'][0]['results']
    assert len(rows) == 12
    assert rows[1]['athlete'] == 'Runner XX' and rows[1]['school'] == 'Cedar Valley Academy'
    assert rows[1]['grade'] == 'JR'
    assert rows[11]['athlete'] == 'Calvin Nelson' and rows[11]['school'] == 'Ashford'


# PVC Hy-Tek: one event, two class/size sections ("Large School Results" with
# AB- schools, "Small school Results" with CD-; the 2008 sheets say
# "Class C School Results" / "Class B  School Results"), each with its own
# places and its own Team Scores table. Each section is its own race, its
# team table is tied to it, and the class prefix is not part of the school.
def _pvc_sections(head1, head2, p1, p2, s1, s2):
    def rows(prefix, teams):
        out = []
        for k in range(10):
            t = teams[k % 2]
            out.append(f"{k + 1:>3} {'Runner' + chr(65 + k) + ' Test':<24}SR {prefix}-{t:<18} "
                       f"{5 + k // 4}:{10 + k:02d}.0   {17 + k}:{10 + k:02d}.00 {k + 1:>4}")
        return out

    def scores(prefix, teams):
        return [f"   1 {prefix}-{teams[0]:<24}25    1    3    5    7    9",
                "      Total Time:  1:29:03.64",
                f"   2 {prefix}-{teams[1]:<24}30    2    4    6    8   10",
                "      Total Time:  1:30:03.64"]
    return "\n".join([
        "                     PVC Championship - 10/16/2004", "                          Results",
        "  Event 4  Boys 3.06 Mile Run CC Varsity",
        "=" * 82, "    Name                    Year School                Avg Mile     Finals  Points",
        "=" * 82, head1] + rows(p1, s1[0]) + ["", head2] + rows(p2, s2[0]) + [
        "", "                                   Team Scores", "=" * 81,
        "Rank Team                      Total    1    2    3    4    5   *6   *7   *8   *9", "=" * 81,
        head1] + scores(p1, s1[0]) + [head2] + scores(p2, s2[0])) + "\n"


def test_pvc_size_and_class_sections_are_races():
    from backend.scraper_v2 import _pair_xc_blocks
    for h1, h2, p1, p2, lab1, lab2 in (
            ("Large School Results", "Small school Results", "AB", "CD", "Large School", "Small School"),
            ("Class C School Results", "Class B  School Results", "C", "B", "Class C", "Class B")):
        text = _pvc_sections(h1, h2, p1, p2, (("Alpha High", "Beta High"),), (("Gamma Academy", "Delta High"),))
        res = Sub5ColumnParser('pvc04bvsl.txt.htm', text=text).parse()
        evs = res['events']
        assert [(e['event'], e['gender'], e.get('section'), len(e['results'])) for e in evs] == \
            [('3.06 Mile Run CC Varsity', 'Boys', lab1, 10), ('3.06 Mile Run CC Varsity', 'Boys', lab2, 10)], evs
        assert [r['place'] for r in evs[1]['results']] == list(range(1, 11))
        assert {r['school'] for r in evs[0]['results']} == {'Alpha High', 'Beta High'}
        assert {r['school'] for r in evs[1]['results']} == {'Gamma Academy', 'Delta High'}
        blocks = parse_xc_team_scores(text)
        assert [b.get('section') for b in blocks] == [lab1, lab2], blocks
        assert [t['team'] for t in blocks[1]['teams']] == ['Gamma Academy', 'Delta High']
        _pair_xc_blocks(evs, blocks)
        assert [b['event_idx'] for b in blocks] == [0, 1]
        assert _verify(res, blocks)['status'] == 'verified'


# Cape Elizabeth (2009): the Team column is cut at 25 characters and runs
# into the time with one space; a Poland scorer line ends in a "-" (no 7th).
CAPE_CUT = """\
         WMC - A, B @ Cape - 2009-09-11
         Cape Elizabeth XC Course, Cape Elizabeth, ME

                       Varsity Boys Three Mile Run

=========================================================================
    Name                      Yr Team                          Time   Pts
=========================================================================
  1 Alan Test                    York High School          15:27.10     1
  2 Reid Sample               11 Cape Elizabeth High Schoo 16:39.00     2
  3 Peter Example             12 Cape Elizabeth High Schoo 16:50.00     3
  4 Thom Fake                 10 Poland Regional High Scho 16:56.00     4
  5 Dan Madeup                   York High School          16:59.00     5
  6 Tris Nobody                  York High School          17:03.00     6
  7 Bobby Pretend             12 Cape Elizabeth High Schoo 17:25.00     7
  8 Cam Imaginary                North Yarmouth Academy    17:32.00     8
  9 Eli Notreal                  York High School          17:40.00     9
 10 Sam Fictional                York High School          17:45.00    10
 11 Max Invented                 North Yarmouth Academy    17:50.00    11

                 Varsity Boys Three Mile Run Team Scores
=========================================================================
    Team                        Pts     1    2    3    4    5   (6)  (7)
=========================================================================
  1 Cape Elizabeth High Schoo   26      2    3    4    7   10   15   18
      Total Time: 1:25:41      Average: 17:08.20      1-5 Split: 1:12
  2 Poland Regional High Scho   67      3   13   14   18   19   24    -
      Total Time: 1:47:14      Average: 21:26.80      1-5 Split: 3:54
"""


def test_truncated_team_column_runs_into_time():
    res = Sub5ColumnParser('cape_sept11.txt.htm', text=CAPE_CUT).parse()
    rows = res['events'][0]['results']
    assert [(r['school'], r['grade'], r['result']) for r in rows[:4]] == [
        ('York High School', '', '15:27.10'),
        ('Cape Elizabeth High Schoo', '11', '16:39.00'),
        ('Cape Elizabeth High Schoo', '12', '16:50.00'),
        ('Poland Regional High Scho', '10', '16:56.00')], rows[:4]
    assert rows[6]['school'] == 'Cape Elizabeth High Schoo' and rows[7]['school'] == 'North Yarmouth Academy'
    blocks = parse_xc_team_scores(CAPE_CUT)
    assert [(t['team'], t['score']) for t in blocks[0]['teams']] == [
        ('Cape Elizabeth High Schoo', 26.0), ('Poland Regional High Scho', 67.0)]


# 2013 PVC (Word export, &nbsp; padding): a long name fills its column and
# runs into the year; a double space inside a school name ("John  Bapst").
def _pvc13_row(place, name, grade, school, time, pts):
    return f"{place:>3} {name:<24}{grade:<3}{school:<20}{time}{pts:>5}"


PVC13 = "\n".join([
    "                       PVC Championship - 10/19/2013", "                                Results",
    "Event 2  Boys 3.1 Mile Run CC JV", "=" * 71,
    "    Name                    Yr School                   Finals  Points", "=" * 71, "Results - Men",
    _pvc13_row(1, "Mitchell Test", "JR", "Caribou", "19:22.92", 1),
    _pvc13_row(2, "Alex Sample", "JR", "John  Bapst", "20:13.22", 2),
    "  3 Nicholas Dieffenbacher-KrallSO Old Town           21:45.80   21",
    _pvc13_row(4, "George Example", "JR", "Lee  Academy", "23:54.64", 3),
    _pvc13_row(5, "Ben Pretend", "SO", "Caribou", "24:00.00", 4)]) + "\n"


def test_name_runs_into_year_and_double_space_school():
    res = Sub5ColumnParser('boys_jv_pvc_xc_results_10.19.2013.htm', text=PVC13).parse()
    rows = res['events'][0]['results']
    assert [(r['athlete'], r['grade'], r['school']) for r in rows] == [
        ('Mitchell Test', 'JR', 'Caribou'), ('Alex Sample', 'JR', 'John Bapst'),
        ('Nicholas Dieffenbacher-Krall', 'SO', 'Old Town'), ('George Example', 'JR', 'Lee Academy'),
        ('Ben Pretend', 'SO', 'Caribou')], rows


def test_xc_record_marks_ties_tabs_question_teams_and_dnf_rows():
    """2007-2023 hand-typed XC sheets: a course-record mark after a time
    ("17:07 CR" in its own cell, "19:23.59R" glued), a tied place printed
    twice with a blank grade, tab-separated name and school, a team typed as
    "?" over 4-digit times, and DNF lines that are rows, not titles."""
    from backend.parsers.looselist import LooseListParser
    from backend.parsers.headertable import HeaderTableParser
    from backend.parsers.xclist import XCListParser
    # LooseList: "R" glued to the time, places kept, "--" DNF rows
    names = ['Ada Quill', 'Bea Marsh', 'Cy Dunn', 'Di Frost', 'Ed Lowe', 'Flo Pike']
    body = ''.join(f"  {k + 1} {n:<22}Old Town \t{20 + k}:1{k}.4{k}{'R' if k == 0 else ' '} \t {k + 1}\n"
                   for k, n in enumerate(names))
    text = ("58th Test Invitational - 9/22/2007\n Girls VARSITY 3.1 Mile Race\n"
            "  ==========\n      Name   \t School   \t Finals \t\tPoints\n  ==========\n" + body +
            "   -- Gia Holt                 Schenck         \tDNF\n"
            "   -- Hal Penn                 Caribou   DNF\n\n Team Scores\n")
    rows = LooseListParser().parse(text, 'ot girls var.txt', 'XC')['events'][0]['results']
    assert [(r['place'], r['result']) for r in rows[:2]] == [(1, '20:10.40'), (2, '21:11.41')], rows[:2]
    assert rows[0]['athlete'] == 'Ada Quill' and len(rows) == 8
    assert [(r['athlete'], r['school'], r['result'], r['place']) for r in rows[6:]] == [
        ('Gia Holt', 'Schenck', 'DNF', None), ('Hal Penn', 'Caribou', 'DNF', None)]
    # HeaderTable with tabs: columns at tab stops
    text = ("TEST INVITATIONAL RESULTS    9-28-04\t\t\nJV BOYS\t\t\t\nPLACE\tNAME\t\tSCHOOL\t\tTIME\tPACE\t\t\n"
            "1\tMatt Scott\tLee Academy\t20:33\t7:01\t\n2\tBJ Head\t\tM.A.\t\t21:25\t7:19\t\n"
            "3\tNikki Slevinsky\tLee Academy\t22:23\t7:38\t\n4\tAndrew Russell\tM.A.\t\t22:36\t7:43\t\n"
            "5\tAl Roy\t\tGSA\t\t23:01\t7:50\t\n6\tZed Ko\t\tOrono\t\t23:40\t8:03\t\n")
    rows = HeaderTableParser(None).parse(text, 'jv.htm', 'XC')['events'][0]['results']
    assert [(r['athlete'], r['school']) for r in rows[:3]] == [
        ('Matt Scott', 'Lee Academy'), ('BJ Head', 'M.A.'), ('Nikki Slevinsky', 'Lee Academy')], rows[:3]
    # HeaderTable: DNF lines under the list are rows, not the meet title
    text = ("PLACE        TIME         NAME                   SCHOOL\n" + ''.join(
        f"{k:>10}          {20 + k}.{k:02d} {n:<20}  Mt. Blue\n"
        for k, n in enumerate(['Nora Mc', 'Maddy Ka', 'Dylan Bu', 'Addi Pe', 'Anne Pe'], 1)) +
        "DNF              Isa Cote            Skowhegan\nDNF              Bay Erl             Gardiner\n")
    r = HeaderTableParser(None).parse(text, 'XC23FINALRESULTS.pdf', 'XC')
    rows = r['events'][0]['results']
    assert len(rows) == 7 and not (r['meet_name'] or '').startswith('DNF')
    assert [(x['athlete'], x['school'], x['result'], x['place']) for x in rows[5:]] == [
        ('Isa Cote', 'Skowhegan', 'DNF', None), ('Bay Erl', 'Gardiner', 'DNF', None)]
    # XCList: tab-separated fields, a tied place with a blank grade, "?" teams
    text = "Girls\n" + ''.join(f"{k}. {n}\t{sc}\t{17 + k}:1{k}\n" for k, (n, sc) in enumerate(
        [('Moody-Roberts', 'Cape'), ('Egan', 'Falmouth'), ('Floster', 'LR'), ('Shaw', 'Cape'),
         ('Hatton', 'Falmouth'), ('Wilson', 'Cape')], 1))
    rows = XCListParser(None).parse(text, 'fry.txt', 'XC')['events'][0]['results']
    assert [(r['athlete'], r['school']) for r in rows[:2]] == [('Moody-Roberts', 'Cape'), ('Egan', 'Falmouth')]
    pdf = ("   23   Rion     Nicole    12   YORK   23:21\n   24   Lambert   Antonia   12   FAL    23:28\n"
           "   25   Turkin    Mia        9   POL    23:34\n   26   Meyer     Heidi     11   FAL    24:09\n"
           "   26   Neuhaus   Jonna          YORK   24:09\n   27   Schimel   Ally      12   FAL    24:10\n"
           "   28   LeBlanc   Jynes     10   YORK   24:15\n   29   Auger     Alex      11   YAR    24:15\n")
    rows = XCListParser(None).parse(pdf, 'SEP.-9-GIRLS.pdf', 'XC')['events'][0]['results']
    assert [r['place'] for r in rows] == [23, 24, 25, 26, 26, 27, 28, 29], rows
    assert rows[4]['athlete'].startswith('Neuhaus') and rows[4]['school'] == 'YORK'
    unk = ("10/02/09 BOYS RACE\nTEAM SCORES\nGREELY 26, YORK 52\n"
           "92 M. RITCHIE        W           2352\n93 D. GALLANTE      Y           2407\n"
           "94 UNKNOWN           ?           2408\n95 P. STEIN         W           2410\n"
           "96 D. DEPERRIO       Y           2456\n97 Z. HALLOWELL      Y           2507\n"
           "99 A. GAMBLE         ?           2512\n100 D. FULTON       F           2519\n")
    rows = XCListParser(None).parse(unk, 'greelyboys_oct2.htm', 'XC')['events'][0]['results']
    got = {r['place']: (r['school'], r['result']) for r in rows}
    assert got[94] == ('?', '24:08') and got[99] == ('?', '25:12') and got[93] == ('Y', '24:07'), got


def _score_sets(blocks):
    return [[(t['team'], t['score']) for t in b['teams']] for b in blocks]


def test_team_scores_ranked_with_dash_and_ordinal_suffix_on_its_own_line():
    """SMAA meet: the score column printed beside the runner rows as "1st -
    Bonny Eagle 32" with the "nd" / "rd" / "th" of the later ranks on a line
    of its own; each row's score cell must not take the stray rank, and the
    "Team Scoring" lines under it (displacers in parentheses) add no team."""
    from backend.parsers.headertable import HeaderTableParser
    names = ['Ash', 'Birch', 'Cedar', 'Dale', 'Elm', 'Fir', 'Gale', 'Holt']
    sch = ['SP', 'BE', 'M', 'D']
    lines = ['   SPXC - SMAA Meet 2', 'Place Name           School Time Score']
    suffix = {2: 'nd', 3: 'rd', 4: 'th'}
    teams = [('Bonny Eagle', 32), ('Massabesic', 43), ('South Portland', 61), ('Deering', 93)]
    for k in range(1, 9):
        if k == 3:      # (the next page: the score table beside the header and the first rows)
            lines += ['        Girls Individual Results                     Girls Team Scores',
                      'Place Name           School Time Score   1st \u2013 Bonny Eagle                     32']
        rank = k - 1    # (rows 3-5 sit beside the 2nd-4th teams)
        if 2 <= rank <= 4:
            lines.append('                                          ' + suffix[rank])
        row = ' %2d   %-13s  %-4s %d:%02d    %d' % (k, names[k - 1], sch[k % 4], 16 + k, 10 + k, k)
        if 2 <= rank <= 4:
            row = row.ljust(58) + '%d \u2013 %-18s %d' % (rank, teams[rank - 1][0], teams[rank - 1][1])
        lines.append(row)
    lines += ['', '                                     Girls Team Scoring',
              '                                     Bonny Eagle 2-3-8-9-10-(17-26)        32',
              '                                     Massabesic      5-6-7-12-13 (14-16)   43',
              '                                     South Portland 1-4-15-18-23-(24-25)   61',
              '                                     Deering        11-19-20-21-22         93']
    text = '\n'.join(lines) + '\n'
    blocks = parse_xc_team_scores(text)
    assert _score_sets(blocks) == [[('Bonny Eagle', 32.0), ('Massabesic', 43.0),
                                    ('South Portland', 61.0), ('Deering', 93.0)]]
    rows = HeaderTableParser(None).parse(text, 'smaa.pdf', 'XC')['events'][0]['results']
    assert [r.get('team_place') for r in rows] == [1, 2, 3, 4, 5, 6, 7, 8]


def test_team_scores_with_double_dash_and_division_in_event_names():
    """Bucksport: "GSA -- 26 / ORO--40" (a space before a double dash) keeps
    its first team, a two-team block is kept, and JV and Varsity races of one
    gender are told apart in the event name."""
    from backend.parsers.headertable import HeaderTableParser

    def race(gender, div, n, t0):
        out = ['                 Bucksport Invitational X-Country Meet',
               '%-20s %s' % (gender, div), 'Place                  Name                        School     Time']
        out += ['  %2d Runner %-12s           %-8s  %d:%02d' % (k, chr(64 + k) * 3, ['Orono', 'GSA'][k % 2], t0 + k // 6, 10 + k)
                for k in range(1, n + 1)]
        return out
    text = '\n'.join(race('Boys', 'JV', 8, 20) + ['', '        Team Scores', '        GSA -- 26', '        ORO--40',
                                                  '        LEE-- 66', ''] +
                     race('Boys', 'Varsity', 8, 17) + ['', '  Team Scores', '  Orono       29', '  GSA     40',
                                                       '  Lee    83', ''] +
                     race('Girls', 'JV', 8, 23) + ['', '        Team Scores', '        GSA -- 23', '        OR -- 36', ''] +
                     race('Girls', 'Varsity', 8, 19)) + '\n'
    sets = _score_sets(parse_xc_team_scores(text))
    assert [('GSA', 26.0), ('ORO', 40.0), ('LEE', 66.0)] in sets
    assert [('GSA', 23.0), ('OR', 36.0)] in sets
    res = HeaderTableParser(None).parse(text, 'bucksport.pdf', 'XC')
    assert [(e['gender'], e['event']) for e in res['events']] == [
        ('Boys', 'Run CC JV'), ('Boys', 'Run CC Varsity'), ('Girls', 'Run CC JV'), ('Girls', 'Run CC Varsity')]
    # (a lone race of its gender keeps its plain name)
    one = HeaderTableParser(None).parse('\n'.join(race('Boys', 'Varsity', 8, 17)) + '\n', 'x.pdf', 'XC')
    assert one['events'][0]['event'] == 'Run CC'


def test_team_scores_list_in_two_columns_with_no_score_entries():
    """Belfast: "1. Medomak - 28         Belfast - no score" - a second column
    of the list on each line; the scoring teams of both columns count."""
    text = """\
XC Meet @ Belfast - September 12, 2008

Boys - Team Scores
1. Morse - 55                   8. Islesboro - no score
2. Medomak - 57                 9. Fox Island - no score
3. Winslow - 99
4. Erskine - 103
5. Rockland - 106
6. Lincoln - 112
7. Belfast - 131

Girls - Team Scores:
1. Medomak - 28         Belfast - no score
2. Winslow - 65         Isleboro - no score
3. Erskine - 78
4. Lincoln - 83
5. Morse - 107
"""
    sets = _score_sets(parse_xc_team_scores(text))
    assert [t[0] for t in sets[0]] == ['Morse', 'Medomak', 'Winslow', 'Erskine', 'Rockland', 'Lincoln', 'Belfast']
    assert sets[1] == [('Medomak', 28.0), ('Winslow', 65.0), ('Erskine', 78.0), ('Lincoln', 83.0), ('Morse', 107.0)]
    text2 = text.replace('Belfast - no score', 'Camden - 140').replace('Isleboro - no score', 'Wells - 150')
    assert _score_sets(parse_xc_team_scores(text2))[1][-2:] == [('Camden', 140.0), ('Wells', 150.0)]


def test_team_score_title_holding_the_first_team():
    """York: "GIRLS TEAM SCORE: 1. YORK 23" with the other teams on the lines
    below - the first team sits on the title line."""
    text = """\
3 miles @ YORK vs. Falmouth, Lake Region, Traip, and Wells

GIRLS TEAM SCORE: 1. YORK 23
                  2. FALMOUTH 33
                  3. LAKE REGION 85
                  Traip, Wells NS

   1. Michaela Swiatek 18:42 Y
BOYS TEAM SCORE: 1. FALMOUTH 20
                 2. YORK       37
                 3. LAKE REGION 84
                 4. WELLS     104
                 Traip NS

1. Alex Moser 15:18 Y
"""
    sets = _score_sets(parse_xc_team_scores(text))
    assert sets[0] == [('YORK', 23.0), ('FALMOUTH', 33.0), ('LAKE REGION', 85.0)]
    assert sets[1] == [('FALMOUTH', 20.0), ('YORK', 37.0), ('LAKE REGION', 84.0), ('WELLS', 104.0)]


def test_team_scores_dashed_totals_left_of_runner_rows():
    """Mattanawcook: the girls' "MAT - 17 / ORO - 42" totals sit in the first
    cells of runner rows, below "girls team scores" printed beside a runner."""
    text = """\
1   Runner AAA   MAT   15:11
2   Runner BBB   ORO   15:12
3   Runner CCC   MAT   15:13
girls team scores   26   Nick Alessi   MAT   25:44:00

MAT - 17   27   Gabriel Susen   MAT   26:29:00

ORO - 42   28   Dan Jandreau   SNK   32:04:00

boys team scores

MAT - 27

ORO - 35

SCHENCK - 80
"""
    sets = _score_sets(parse_xc_team_scores(text))
    assert [('MAT', 17.0), ('ORO', 42.0)] in sets
    assert [('MAT', 27.0), ('ORO', 35.0), ('SCHENCK', 80.0)] in sets


def test_html_team_scores_cells_stacking_two_entries():
    """Lee: a Team Scores table row whose cells each hold two <p> entries
    ("79" / "87" beside "Central" / "MA") is two teams."""
    def tr(a, b):
        return '<tr><td>%s</td><td>%s</td><td><p><br/></p></td></tr>\n' % (a, b)
    html = ('<html><body><table>\n<tr><td><p>Team Scores</p></td><td><p>Team</p></td><td><p><br/></p></td></tr>\n' +
            tr('<p>15</p>', '<p>Orono</p>') + tr('<p>65</p>', '<p>Lee</p>') +
            tr('<p>79</p>\n<p>87</p>', '<p>Central</p>\n<p>MA</p>') + '</table></body></html>')
    want = [[('Orono', 15.0), ('Lee', 65.0), ('Central', 79.0), ('MA', 87.0)]]
    assert _score_sets(parse_xc_team_scores(html)) == want
    html_br = html.replace('<p>79</p>\n<p>87</p>', '79<br/>87').replace('<p>Central</p>\n<p>MA</p>', 'Central<br/>MA')
    assert _score_sets(parse_xc_team_scores(html_br)) == want



def test_short_name_store_id_per_season_and_sex():
    """'Bonsey' in a boys' race and 'Bonsey' in a girls' race of one season are two
    runners (Sam and Kourtney): a surname-only or initial name's store id carries the
    season and the race's sex; a full name and a relay keep the plain id."""
    from backend.json_store import store_athlete_id
    b = store_athlete_id('Bonsey', 'Falmouth High School', 2006, 'XC', 'Boys 3 Mile Cross Country')
    g = store_athlete_id('Bonsey', 'Falmouth High School', 2006, 'XC', 'Girls 3 Mile Cross Country')
    assert b == 'bonsey-falmouth-high-school--2006-xc-b' and g.endswith('--2006-xc-g'), (b, g)
    assert store_athlete_id('J Smith', 'York', 2010, 'Outdoor', 'Girls 100 Meter Dash') == 'j-smith-york--2010-outdoor-g'
    assert store_athlete_id('Kourtney Bonsey', 'Falmouth High School', 2006, 'XC', 'Girls 5K') == 'kourtney-bonsey-falmouth-high-school'
    assert store_athlete_id('Bonsey', 'Falmouth', 2006, 'XC', 'Boys 4x800 Meter Relay', True) == 'bonsey-falmouth'
    assert store_athlete_id('Blackwell-Orr', 'South Portland', 2009, 'XC', 'Boys 5K').endswith('--2009-xc-b')
    assert store_athlete_id('Janey Blackwell-Orr', 'South Portland', 2009, 'XC', 'Girls 5K') == 'janey-blackwell-orr-south-portland'
    # a two-word surname alone is a surname (the site's utils.js holds the same rule)
    for n in ('St. Pierre', 'St.Pierre', 'St Pierre', 'Van Dintel', 'Van-Dessel', 'K St Charles', 'K. St.Charles', 'D Van Clief'):
        assert store_athlete_id(n, 'Seacoast', 2009, 'Outdoor', 'Boys 800 Meter Run').endswith('--2009-outdoor-b'), n
    for n in ('Luke St. Pierre', 'Van Connor', 'Stella Pierre'):
        assert '--' not in store_athlete_id(n, 'Seacoast', 2009, 'Outdoor', 'Boys 800 Meter Run'), n



def test_transcription_xc_team_scores_marked_xc():
    """A reader's XC team scores without 'kind' still reach the XC score check."""
    import json
    import json, tempfile
    import backend.scraper_v2 as sv
    old = sv.TRANSCRIBED
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, '2017', 'XC'))
        with open(os.path.join(d, '2017', 'XC', 'meet.json'), 'w') as f:
            json.dump({'events': [], 'team_rankings': [
                {'gender': 'Boys', 'teams': [{'rank': 1, 'team': 'York', 'score': 20}]},
                {'kind': 'xc', 'gender': 'Girls', 'teams': [{'rank': 1, 'team': 'York', 'score': 25}]}]}, f)
        sv.TRANSCRIBED = d
        try:
            bs = sv.load_transcription('archive/2017/XC/meet.pdf')['team_rankings']
        finally:
            sv.TRANSCRIBED = old
    assert all(b['kind'] == 'xc' and b['totals_only'] is True for b in bs)


def test_web_date_iso_and_filename_month_day():
    """An index date written as ISO is read as itself (the day-range collapse
    used to eat "-09"); a file name's "sept27" dates an XC meet in its season."""
    import backend.scraper_v2 as sv
    s = sv.Sub5ScraperV2.__new__(sv.Sub5ScraperV2)
    assert s.parse_web_date('2013-09-18') == '2013-09-18'
    assert s.parse_web_date('June 3-4, 2005') == '2005-06-03'
    assert s.date_from_filename('traip_sept27', 'XC', '2013') == '2013-09-27'
    assert s.date_from_filename('marshwoodboys_oct18', 'XC', '2013') == '2013-10-18'
    assert s.date_from_filename('marshwood18', 'Outdoor', '2013') is None
    assert s.date_from_filename('pims%20track%20meet%2050113-01-may-13results2', 'Outdoor', '2013') == '2013-05-01'


def test_transcription_no_team_scores_flag():
    """A race cut out of a combined ranking says so: the page's scores stay off it."""
    import json
    import json, tempfile
    import backend.scraper_v2 as sv
    old = sv.TRANSCRIBED
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, '2014', 'XC'))
        for name, extra in (('cut.json', {'no_team_scores': True}), ('plain.json', {})):
            with open(os.path.join(d, '2014', 'XC', name), 'w') as f:
                json.dump(dict({'events': [], 'team_rankings': []}, **extra), f)
        sv.TRANSCRIBED = d
        try:
            cut = sv.load_transcription('archive/2014/XC/cut.txt')
            plain = sv.load_transcription('archive/2014/XC/plain.txt')
        finally:
            sv.TRANSCRIBED = old
    assert cut.get('no_team_scores') is True and 'no_team_scores' not in plain


def test_transcription_belongs_to_its_source_file():
    """A .htm and a .pdf sharing a stem are different meets: an override that
    names the .htm as its source is not applied to the .pdf."""
    import json
    import json, tempfile
    import backend.scraper_v2 as sv
    old = sv.TRANSCRIBED
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, '2008', 'XC'))
        with open(os.path.join(d, '2008', 'XC', 'invite.json'), 'w') as f:
            json.dump({'events': [], 'team_rankings': [],
                       'source': 'backend/data/sub5_archive/2008/XC/invite.htm'}, f)
        sv.TRANSCRIBED = d
        try:
            htm = sv.load_transcription('archive/2008/XC/invite.htm')
            pdf = sv.load_transcription('archive/2008/XC/invite.pdf')
        finally:
            sv.TRANSCRIBED = old
    assert htm is not None and pdf is None


def test_every_parsed_season_is_synced():
    """The resync reads only the seasons in SEASONS: a parsed season left out
    (2014 XC, recovered with no sub5 index page) never reaches the store."""
    from backend.scraper_v2 import SEASONS
    listed = {(s['year'], s['season']) for s in SEASONS}
    parsed = os.path.join(ROOT, 'backend', 'data', 'parsed_results')
    missing = [(y, s) for y in os.listdir(parsed) if os.path.isdir(os.path.join(parsed, y))
               for s in os.listdir(os.path.join(parsed, y))
               if s in ('Indoor', 'Outdoor', 'XC') and (y, s) not in listed]
    assert not missing, missing


def test_paragraph_news_separators():
    """Paragraph results split on '; N.' (Ellsworth 5/4/07), after a qualifier
    mark '5.00q.' (SMAA 2009) and after a no-height 'FAIL.' (2010 freshmen)."""
    from backend.parsers.newsprint import ParagraphNewsParser
    text = ("2007 PVC Regular Season Meet 2 - 5/4/2007\nEllsworth High School\n"
            "Girls 100 Meter Dash:\n"
            " 1. Hutchins, Danielle, MDI, 13.17; 2. Hutchins, Marcelle, MDI, 14.12; 3. \n"
            " Bartlett, Kristin, MDI, 14.26.\n"
            "Boys 55 Meter Dash Preliminaries\n"
            "1, Atkins, N, Bonny Eagle, 5.00q. 2, Russell, D, Biddeford, 5.10q. 3, Scenna, A, Thornton, 5.12.\n"
            "Girls High Jump Finals\n"
            "1, Kremer, Kelsey, MTA, 5-00. --, Moody, Johanna, POL, FAIL. --, Pelkey, Robin, GNG, FAIL. "
            "2, Ball, Deirdre, LEW, 4-10.\n")
    ev = ParagraphNewsParser().parse(text, '', 'Outdoor')['events']
    rows = [[(r['athlete'], r['school'], r['result']) for r in e['results']] for e in ev]
    assert rows[0] == [('Danielle Hutchins', 'MDI', '13.17'), ('Marcelle Hutchins', 'MDI', '14.12'),
                       ('Kristin Bartlett', 'MDI', '14.26')], rows[0]
    assert [r[1] for r in rows[1]] == ['Bonny Eagle', 'Biddeford', 'Thornton'], rows[1]
    assert rows[2] == [('Kelsey Kremer', 'MTA', '5-00'), ('Johanna Moody', 'POL', 'FAIL'),
                       ('Robin Pelkey', 'GNG', 'FAIL'), ('Deirdre Ball', 'LEW', '4-10')], rows[2]


def test_milesplit_senior_junior_headers():
    """SMMSAC 2026 prints 'Senior Boys 1.5 Mile Run' / 'Junior Girls 1.5 Mile Run' (the converter read no
    events); 'Junior Varsity' and 'Junior High' keep their own divisions."""
    from backend.milesplit import xc_header
    assert xc_header('Event 1  Senior Boys 1.5 Mile Run ') == ('Boys', '1.5 Mile', 'Senior')
    assert xc_header('Junior Girls 1.5 Mile Run') == ('Girls', '1.5 Mile', 'Junior')
    assert xc_header('Junior Varsity Boys 5k') == ('Boys', '5k', 'JV')
    assert xc_header('Junior High Boys 1.5 Mile Run') == ('Boys', '1.5 Mile', 'Middle School')


def test_looselist_judged_ties_and_second_mark():
    """Hy-Tek field rows: a judged-tie mark 'J4-08.00' is the mark (was dropped, or the seed taken
    instead); 'Finals Points Prelim' rows keep the Finals mark (KVAC 2024 indoor, KVAC 5/28/21)."""
    from backend.parsers.looselist import is_mark, clean_mark
    assert is_mark('J4-08.00') and clean_mark('J4-08.00') == '4-08.00'
    p = LooseListParser()
    assert p._parse_row('2 Phoebe FitzPatrick 12 Mt. Ararat H J14-02.75 6 13-04.00', False)['result'] == '14-02.75'
    assert p._parse_row('1 Islah Godo 11 Mt. Ararat H 14-02.75 8 13-04.75', False)['result'] == '14-02.75'
    assert p._parse_row('2 # 15 Flagg, Hunter NOKO 5-02.00 J5-00.00 7', False)['result'] == '5-00.00'


def test_team_scores_without_decimal_point():
    """WMC indoor 2008-09 score sheets print 65.67 as '6567' (and 251.50 as '25150'); the printed
    Total confirms the reading. Without a matching total such rows are dropped, not believed."""
    from backend.parsers.teamscores import extract_team_scores
    sheet = """                                       Female Team Scores
  Place        School                                                                 Points
      1        Falmouth High School                         FAL                         25150
      2        York                                         YORK                        16733
      3        Cape Elizabeth High School                   CAPE                         82
      4        Poland                                       POL                          6567
      5        North Yarmouth Academy                       NYA                          4750
      6        Freeport High School                         FREE                         23
                                                                              Total   637.00
"""
    b = extract_team_scores('Team Rankings - Through Event 85\n' + sheet)[0]
    assert [t['score'] for t in b['teams']] == [251.5, 167.33, 82.0, 65.67, 47.5, 23.0], b
    b = extract_team_scores('Team Rankings - Through Event 85\n' + sheet.replace('637.00', '640.00'))[0]
    assert [t['score'] for t in b['teams']] == [82.0, 23.0], b


def test_continuation_page_marks_not_cut():
    """A Hy-Tek continuation page ('....Event 11 Girls 100 Meter Dash') sets its marks further right than page 1's
    columns: read under page 1's header they lost their digits ('18.28' -> '18.'). ALMS meet 1, 5/7/2026."""
    src = os.path.join(ROOT, 'backend', 'data', 'sub5_archive', '2026', 'Outdoor', '2026-alms-tf-meet-1.pdf')
    if not os.path.exists(src):
        return
    import json
    import json, tempfile
    from backend import scraper_v2 as sv
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, 'p.json')
        sv._parse_one_file((src, out, 'Outdoor'))
        d = json.load(open(out))
    ev = next(e for e in d['events'] if e['event'].startswith('100 Meter Dash') and e['gender'] == 'Girls')
    assert not [r for r in ev['results'] if str(r['result']).endswith('.')]
    assert ('Harper Pearson', '18.28') in [(r.get('athlete'), r['result']) for r in ev['results']]


def test_continuation_page_with_two_rows_is_kept():
    """A continuation page holding only an event's last two finishers ('....Event 9 Girls 100 Meter Hurdles',
    places 20-21) was dropped: fewer than 3 rows were read as no rows. ALMS meet 2, 5/13/2026."""
    src = os.path.join(ROOT, 'backend', 'data', 'sub5_archive', '2026', 'Outdoor', '2026-alms-tf-meet2-pims-results.pdf')
    if not os.path.exists(src):
        return
    import json, tempfile
    from backend import scraper_v2 as sv
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, 'p.json')
        sv._parse_one_file((src, out, 'Outdoor'))
        d = json.load(open(out))
    ev = next(e for e in d['events'] if e['event'].startswith('100 Meter Hurdles') and e['gender'] == 'Girls')
    got = [(r.get('place'), r.get('athlete'), r['result']) for r in ev['results']]
    assert (20, 'Saphira Hanning', '27.97') in got and (21, 'Harper Pearson', '32.44') in got, got[-3:]


def test_milesplit_second_sheet_of_a_race_in_other_units_is_one_race():
    """A meet posted as two sheets (MAISAD 2026, Wells/York/Traip 2026): the second prints tenths, half inches,
    names cut short, relays by a longer school name and the event by another name; its rows are the first's,
    and the copy that prints grades lends them."""
    import sys
    sys.argv = ['x', 'write', 's', '2026', 'Outdoor']
    from backend import milesplit as ms
    first = [dict(event='Boys 100 Meter Dash', gender='Boys', results=[
        dict(place=1, athlete='Ben Edelblut', school='Hyde', result='11.31', type='Finals'),
        dict(place=2, athlete='Tamarr Washington', school='KHS', result='11.56', type='Finals'),
        dict(place=3, athlete='Lillain Courtois', school='Wells', result='12.03', type='Finals')]),
        dict(event='Boys Discus Throw', gender='Boys', results=[
        dict(place=4, athlete='Nathaniel Simmons', school='Hyde', result='103-7', type='Finals'),
        dict(place=5, athlete='Carlos Montes de Oca Moreta', school='Hyde', result='99-8', type='Finals')]),
        dict(event='Boys 4x800 Meter Relay', gender='Boys', is_relay=True, results=[
        dict(place=1, school='Poland Regional High School', result='9:09.76', type='Finals')])]
    second = [dict(event='Boys Varsity 100 Meters', gender='Boys', results=[
        dict(place=1, athlete='Ben Edelblut', school='Hyde', result='11.3', type='Finals', grade='12'),
        dict(place=2, athlete='Tamarr Washington', school='KHS', result='11.6', type='Finals'),
        dict(place=3, athlete='Lillian Courtois', school='Wells', result='12.03', type='Finals')]),
        dict(event='Boys Varsity 200 Meters', gender='Boys', results=[
        dict(place=1, athlete='New Runner', school='Wells', result='26.20', type='Finals')]),
        dict(event='Boys Varsity Discus', gender='Boys', results=[
        dict(place=4, athlete='Nathaniel Simmons', school='Hyde', result='103-07.50', type='Finals'),
        dict(place=5, athlete='Carlos Montes de O', school='Hyde', result='99-08', type='Finals')]),
        dict(event='Boys Varsity 4x800 Relay', gender='Boys', is_relay=True, results=[
        dict(place=1, school='Poland Regional', result='9:09.76', type='Finals')])]
    left = ms.drop_reposted(first, second)
    assert [(e['event'], [x['athlete'] for x in e['results']]) for e in left] == [('Boys Varsity 200 Meters', ['New Runner'])], left
    assert first[0]['results'][0]['grade'] == '12'
    assert first[1]['results'][0]['result'] == '103-07.50'


def test_flagged_feet_mark_beats_its_metric_conversion():
    # NYI-results 2026: 'J5-06.00      1.67m' (jump-off) and '18-01.00R     5.51m'
    # (record) were stored as 1.67 and 5.51
    from backend.parsers.column import ColumnStrategyParser
    text = '\n'.join([
        'Event 28  Boys High Jump',
        '==========================================================================',
        '    Name                    Year School                  Finals           ',
        '==========================================================================',
        '  1 Larson Stone              12 Lewiston Hig           6-00.00      1.82m ',
        ' 10 Wyatt Ferro               12 Bangor High           J5-06.00      1.67m ',
        '  1 Sophia Chase              12 Bangor High           18-01.00R     5.51m ',
        ''])
    rows = ColumnStrategyParser().parse(text, 'NYI-results.htm', 'Indoor')['events'][0]['results']
    assert [r['result'] for r in rows] == ['6-00.00', '5-06.00', '18-01.00'], rows

def test_race_walk_title_and_dq_rule_note():
    # NYI-results 2026: 'Boys 1 Mile Run Race Walk' was filed as the mile, and
    # '-- Caleb Ramsell ... DQ   R.5-14-1f Hurdle Vio' stored '.5-14-1' as the mark
    from backend.parser import Sub5ColumnParser
    p = Sub5ColumnParser('x.htm', text='')
    assert p.normalize_event_name('Boys 1 Mile Run Race Walk') == '1 Mile Race Walk'
    assert p.normalize_event_name('Boys 1 Mile Run') == '1 Mile Run'
    # (Waterville Relays 2011-19: the heading's width cuts 'Race Walk')
    assert p.normalize_event_name('Mixed 4x400 Meter Relay COED RACE WA') == '4x400 Meter Race Walk Relay'
    assert p.normalize_event_name('Mixed 4x400 Meter Relay Co-ed Race W') == '4x400 Meter Race Walk Relay'
    assert p.normalize_event_name('Mixed 4x400 Meter Relay Co-Ed RW') == '4x400 Meter Race Walk Relay'
    assert p.normalize_event_name('Mixed 4x400 Meter Relay') == '4x400 Meter Relay'
    from backend.parsers.column import ColumnStrategyParser
    text = '\n'.join([
        'Event 6  Boys 55 Meter Hurdles',
        '=================================================================================',
        '    Name                    Year School                  Finals                  ',
        '=================================================================================',
        '  1 Larson Stone              12 Lewiston Hig              7.80                  ',
        ' -- Caleb Ramsell             12 South Portla                DQ   R.5-14-1f Hurdle Vio',
        ''])
    rows = ColumnStrategyParser().parse(text, 'NYI-results.htm', 'Indoor')['events'][0]['results']
    assert [r['result'] for r in rows] == ['7.80', 'DQ'], rows

def test_team_rankings_rank_ten_and_up():
    """Hy-Tek prints two teams per line: "10) Old Town" is rank 10, not a
    split inside the number (it was stored as rank 0)."""
    from backend.parser import Sub5ColumnParser
    lines = ["Men - Team Rankings - 17 Events Scored", "=" * 60,
             "    9) Hermon High School 13       10) Old Town High School        4",
             "   21) Bangor High School 2        22) Lewiston High School 1.5", ""]
    teams = Sub5ColumnParser.parse_team_rankings(lines, 0)[0]['teams']
    assert [t['rank'] for t in teams] == [9, 10, 21, 22], teams


def test_transcription_keeps_track_row_fields():
    """A track override keeps what the parsers attach to a row (splits,
    exhibition marks, warnings) and an event's age group."""
    import json
    import json, tempfile
    import backend.scraper_v2 as sv
    old = sv.TRANSCRIBED
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, '2025', 'Outdoor'))
        with open(os.path.join(d, '2025', 'Outdoor', 'meet.json'), 'w') as f:
            json.dump({'events': [{'event': '1600 Meter Run', 'gender': 'Boys', 'age_group': '7-8',
                                   'results': [{'athlete': 'A B', 'school': 'X', 'result': '5:01.20', 'place': 1,
                                                'splits': ['2:30'], 'exhibition': True}]}],
                       'team_rankings': [], 'host': 'Y'}, f)
        sv.TRANSCRIBED = d
        try:
            doc = sv.load_transcription('archive/2025/Outdoor/meet.pdf')
        finally:
            sv.TRANSCRIBED = old
    e = doc['events'][0]
    assert e['age_group'] == '7-8' and e['results'][0]['splits'] == ['2:30']
    assert e['results'][0]['exhibition'] is True and doc['host'] == 'Y'


def test_team_rankings_block_with_one_team():
    """A grade division scored by one team ("Women - 6th grade - Team
    Rankings" / "1) Lyman Moore 69") is a printed score, not noise."""
    from backend.parsers.teamscores import extract_team_scores
    text = ("              Women - 6th grade - Team Rankings - 9 Events Scored\n" + "=" * 79 + "\n"
            "    1) Lyman Moore                 69\n\n"
            "              Women - 7th grade - Team Rankings - 11 Events Scored\n" + "=" * 79 + "\n"
            "    1) Auburn Middle School        86        2) Lyman Moore                14\n\n")
    got = sorted((b['division'], [(t['team'], t['score']) for t in b['teams']]) for b in extract_team_scores(text))
    assert got[0] == ('6th grade', [('Lyman Moore', 69.0)]), got


MULTI_LEGS_TXT = """\
<PRE>
                      2020 Test Indoor Meet - 1/4/2020
                                      Results

Girls 55 Meter Dash
============================================================================
    Name                    Year School                  Seed     Finals  H#
============================================================================
  1 Ada Quill                 SR Gorham                  7.60       7.41   1
  2 Bea Rook                  JR Windham                 7.70       7.55   1

Indoor Pentathlon: #5 Girls 800 Meter Run Indoor Pentathlon
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Cora Lark                    Bonny Eagle            2:51.35     450
  2 Dana Finch                SO Windham                3:00.15     364

Indoor Pentathlon: #3 Girls High Jump Indoor Pentathlon
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Dana Finch                SO Windham                  1.42m     534
  2 Cora Lark                    Bonny Eagle              1.37m     481

Event 21  Indoor Pentathlon: #1 Women 55 Meter Hurdles Indoor Pentathlon
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Cora Lark                    Bonny Eagle              10.97     409
  2 Dana Finch                SO Windham                  11.11     386

Girls Indoor Pentathlon
============================================================================
    Name                    Year School                  Seed     Finals  H#
============================================================================
  1 Cora Lark                    Bonny Eagle                        2183R    
  2 Dana Finch                SO Windham                 1362       1447     

Girls High Jump
=======================================================================
    Name                    Year School                  Finals
=======================================================================
  1 Ada Quill                 SR Gorham                 5-02.00
</PRE>
"""


def test_multi_event_legs_and_standings():
    """Hy-Tek combined events (Results2.htm 2020): each leg header ("Indoor
    Pentathlon: #5 Girls 800 Meter Run Indoor Pentathlon") is its own event,
    not one "Indoor Pentathlon" mixing 2:51 and 1.42; the standings block's
    integer points totals are read as marks there and only there."""
    data = Sub5ColumnParser('Results2.htm', text=MULTI_LEGS_TXT).parse()
    got = {(e['event'], e['gender']): e['results'] for e in data['events']}
    assert [r['result'] for r in got[('Indoor Pentathlon: 800 Meter Run', 'Girls')]] == ['2:51.35', '3:00.15']
    assert got[('Indoor Pentathlon: 800 Meter Run', 'Girls')][0]['points'] == 450.0
    assert [r['result'] for r in got[('Indoor Pentathlon: High Jump', 'Girls')]] == ['1.42', '1.37']
    assert [r['result'] for r in got[('Indoor Pentathlon: 55 Meter Hurdles', 'Girls')]] == ['10.97', '11.11']
    tot = got[('Indoor Pentathlon', 'Girls')]
    assert [(r['athlete'], r['result'], r['place']) for r in tot] == [
        ('Cora Lark', '2183', 1), ('Dana Finch', '1447', 2)], tot
    # the other events are untouched
    assert [r['result'] for r in got[('55 Meter Dash', 'Girls')]] == ['7.41', '7.55']
    assert [r['athlete'] for r in got[('High Jump', 'Girls')]] == ['Ada Quill']


HAND_SHORT = """                 Bucksport Middle School meet - 5/20/2021
                                    Results

Event 21  Girls 50 Meter Dash 5th/6th grade
================================================================
    Name                    Year Team                    Finals
================================================================
Finals
  1 Addison Elliot               Glenburn                  7.7h   1
  2 Eve Wiles                    Glenburn                  8.0h   1
 10 Alexis Lane                  Glenburn                 10.1h   2
"""


def test_one_decimal_hand_time_under_ten_is_the_mark_not_wind():
    # (bucksport_ms_meet_results_5.20.21: '7.7h' was skipped as a wind reading)
    res = Sub5ColumnParser('bucksport_ms.htm', text=HAND_SHORT).parse()
    ev = res['events'][0]
    assert [(r['athlete'], r['result']) for r in ev['results']] == [
        ('Addison Elliot', '7.7h'), ('Eve Wiles', '8.0h'), ('Alexis Lane', '10.1h')]


def test_wheel_chair_in_two_words_is_the_wheelchair_division():
    """"400 Meter Run Wheel chair" (Morse 2016) and "100 Yard Dash Wheel Chair" (Caribou 2011) are the
    wheelchair races, filed apart from the open event like "Wheelchair"."""
    from backend.event_canon import canonical_event
    assert canonical_event('400 Meter Run Wheel chair', 'Boys') == ('Boys', '400 Meter Dash (Wheelchair)')
    assert canonical_event('Boys Shot Put wheel chair', 'Boys') == ('Boys', 'Shot Put (Wheelchair)')
    assert canonical_event('Shot Put', 'Boys') == ('Boys', 'Shot Put')


def test_multi_event_canonical_names():
    """A leg canonicalises as "<multi>: <leg>"; the multi alone keeps its name."""
    from backend.event_canon import canonical_event
    assert canonical_event('Indoor Pentathlon: 800 Meter Run', 'Girls') == ('Girls', 'Indoor Pentathlon: 800 Meter Run')
    assert canonical_event('Heptathlon: Javelin Throw', 'Girls') == ('Girls', 'Heptathlon: Javelin')
    assert canonical_event('Indoor Pentathlon: 1000 Meter Dash', 'Boys') == ('Boys', 'Indoor Pentathlon: 1000 Meter Run')
    # (an older store name keeps the leg number and the repeat)
    assert canonical_event('Heptathlon: #1 60 Meter Dash Heptathlon', 'Boys') == ('Boys', 'Heptathlon: 60 Meter Dash')
    assert canonical_event('Indoor Pentathlon', 'Girls') == ('Girls', 'Indoor Pentathlon')
    assert canonical_event('Men Heptathlon Indoor', 'Boys') == ('Boys', 'Indoor Heptathlon')
    assert canonical_event('Indoor Pentathlon: unreadable', 'Girls') == ('Girls', 'Indoor Pentathlon')
    from backend.json_store import parse_mark_value, is_multi_total
    assert is_multi_total('Indoor Pentathlon') and not is_multi_total('Indoor Pentathlon: 800 Meter Run')
    assert parse_mark_value('2183', 'Indoor Pentathlon') == (2183.0, True)       # points: higher is better
    assert parse_mark_value('2:51.35', 'Indoor Pentathlon: 800 Meter Run') == (171.35, False)


MULTI_SHEET_TXT = """\
<PRE>
  University of Southern Maine           ANAGER  3:24 PM  02/23/2007  Page 1
                              Pentathlon - 02/23/2007
                            Results - Indoor Pentathlon
  Boys Indoor Pentathlon
                              Points      55H       LJ       SP       HJ     1000
      ---------------------------------------------------------------------------
    1 Quill, Ada                         8.14    5.90m   10.85m    1.83m  3:02.36
      John Bapst                              19-04.25 35-07.25     6-00
      Team Points: 10           3170    (774)    (565)    (537)    (653)    (641)
                                -------------------------------------------------
    2 Rook, Bea                          9.02     FOUL   12.63m    1.62m  3:08.0h
      Waterville High School                           41-05.25  5-03.75
                                2277    (573)      (0)    (645)    (480)    (579)
                                -------------------------------------------------
    3 Lark, Cora                        10.88    4.53m   13.64m           3:06.77
      York High School                         14-10.5    44-09
                                1811    (211)    (295)    (706)      (0)    (599)
</PRE>
"""


def test_multi_event_score_sheet():
    """Hy-Tek's combined-event score sheet (pent07boysresult.txt.htm): three
    lines an athlete, marks under right-aligned leg columns (a blank cell is
    no mark, FOUL a foul), feet-inches under the field legs, leg points in
    brackets. One event per leg plus the totals."""
    data = Sub5ColumnParser('pent07boysresult.txt.htm', text=MULTI_SHEET_TXT).parse()
    got = {e['event']: e['results'] for e in data['events'] if e['gender'] == 'Boys'}
    lj = got['Indoor Pentathlon: Long Jump']
    assert [(r['athlete'], r['result'], r['points']) for r in lj] == [
        ('Quill, Ada', '19-04.25', 565.0), ('Lark, Cora', '14-10.5', 295.0), ('Rook, Bea', 'FOUL', 0.0)], lj
    assert [r['athlete'] for r in got['Indoor Pentathlon: High Jump']] == ['Quill, Ada', 'Rook, Bea']
    assert [r['result'] for r in got['Indoor Pentathlon: Shot Put']] == ['44-09', '41-05.25', '35-07.25']
    assert {r['athlete']: r['result'] for r in got['Indoor Pentathlon: 1000 Meter Run']}['Rook, Bea'] == '3:08.0'
    assert [(r['athlete'], r['school'], r['result'], r['place']) for r in got['Indoor Pentathlon']] == [
        ('Quill, Ada', 'John Bapst', '3170', 1), ('Rook, Bea', 'Waterville High School', '2277', 2),
        ('Lark, Cora', 'York High School', '1811', 3)]


def test_milesplit_track_headers_with_level_prefix_or_blank_line():
    """MileSplit track sheets whose event title carries a level prefix
    ("Middle School Boys ...", 2014 SMMSAC RaceTab) or a blank line before
    its ===== ruler (2014 Almquist, Southern Maine MS) are read as events."""
    from backend import milesplit as ms
    racetab = """RaceTab 3 by MileSplit                  Registered to: Coach

                Middle School Boys 55 Meter Hurdles SR
=======================================================================
    Name                  Yr Team                      Time  Wind  Pts
-----------------------------------------------------------------------
  1 Dominic Creenan          Westbrook                8.30  NWI    6
  2 D Hichliffe              King                      9.50  NWI    4
"""
    events, _ = ms.parse(racetab)
    assert [(e['event'], len(e['results'])) for e in events] == [('Boys 55 Meter Hurdles SR', 2)]
    assert ms.parse_race(racetab)[0] == []   # so main() falls back to parse()
    hytek = """Boys 50 Meter Dash 5th/6th grade

===================================================================

    Name                    Year School                  Finals  H#

===================================================================

Finals

  1 O'Roak, Michael              Reeds Brook              7.01   1

  2 Lane, Sam                    Bangor                   7.20   1
"""
    events, _ = ms.parse(hytek)
    assert [(r['athlete'], r['school'], r['result']) for r in events[0]['results']] == [
        ("O'Roak, Michael", 'Reeds Brook', '7.01'), ('Lane, Sam', 'Bangor', '7.20')]


def test_milesplit_school_printed_left_of_its_column():
    """A row whose school starts a character or two left of the header's
    School column (2014 Piscataquis MS meet) keeps the whole school name."""
    from backend import milesplit as ms
    text = """Event 1 Girls 5-6 55 Meter Hurdles
     Name                       School             Finals

Finals
   1    True, Jemyni            PCMS                11.83
   2  Drake, Jacob            Center Drive Sch     16.97
   3    Thomas, Jordan           SEDO                17.90
"""
    events, _ = ms.parse(text)
    assert [(r['athlete'], r['school']) for r in events[0]['results']] == [
        ('True, Jemyni', 'PCMS'), ('Drake, Jacob', 'Center Drive Sch'), ('Thomas, Jordan', 'SEDO')]


def test_milesplit_relay_table_headed_team():
    """Hy-Tek relay tables headed "Team ... Finals" (2015 Tripp MS meet) are read."""
    from backend import milesplit as ms
    text = """Event 9  Girls 4x100 Meter Relay
================================================================
    Team                                                 Finals
================================================================
  1 Tripp Middle School  'A'                            1:00.25
     1) Chaisson, Alyssa                2) Trask, Aaliyah
     3) Bilfulco, Caterina              4) Roux, Kristen
  2 Dirigo  'A'                                         1:04.75
"""
    events, _ = ms.parse(text)
    rows = events[0]['results']
    assert [(r['school'], r['result']) for r in rows] == [('Tripp Middle School', '1:00.25'), ('Dirigo', '1:04.75')]
    assert rows[0]['athletes'] == ['Chaisson, Alyssa', 'Trask, Aaliyah', 'Bilfulco, Caterina', 'Roux, Kristen']


def test_track_verify_repeated_standings_are_one_block():
    """The same girls' standings printed twice (to 2 and 3 decimals, 2014
    Waterville JH meet) are one block, not two divisions to add up; two
    real divisions with different scores still add."""
    from backend import track_verify as tv
    teams = tv.Teams('2014', 'Outdoor', 'x')
    a = {'gender': 'Girls', 'teams': [{'team': 'Waterville', 'score': 226.83}, {'team': 'Winslow', 'score': 163.5}]}
    b = {'gender': 'Girls', 'teams': [{'team': 'Waterville', 'score': 226.833}, {'team': 'Winslow', 'score': 163.5}]}
    out = tv._merge_divisions([a, b], teams)
    assert [t['score'] for t in out[0]['teams']] == [226.83, 163.5]
    c = {'gender': 'Girls', 'teams': [{'team': 'Waterville', 'score': 10}, {'team': 'Winslow', 'score': 20}]}
    out = tv._merge_divisions([a, c], teams)
    assert sorted(t['score'] for t in out[0]['teams']) == [183.5, 236.83]


def test_throwers_relay_is_its_own_event():
    """EMITL headers "Girls 4x100 Meter Relay Throwers' Re" (cut at their
    column) name a throwers' relay, not the 4x100 relay."""
    p = Sub5ColumnParser('x.htm', text='')
    assert p.normalize_event_name("Girls 4x100 Meter Relay Throwers' Re") == '4x100 Meter Throwers Relay'
    assert p.normalize_event_name('Girls 4x100 Meter Relay') == '4x100 Meter Relay'
    # the store keeps it apart too (it had merged into the 4x100 and 4x200 sprint relays)
    from backend.event_canon import canonical_event
    assert canonical_event('4x100 Meter Throwers Relay', 'Boys') == ('Boys', '4x100 Meter Throwers Relay')
    assert canonical_event('4x220 Yard Relay Throwers', 'Girls') == ('Girls', '4x220 Yard Throwers Relay')
    assert canonical_event('4x200 Meter Relay', 'Girls') == ('Girls', '4x200 Meter Relay')


def test_shuttle_hurdles_are_named_by_legs_and_distance():
    """Bowdoin prints a 3x55 (39") and a 4x55 (36") shuttle in one meet: they
    had merged into one 'Shuttle Hurdle Relay' with the 4x50 and 4x60y."""
    from backend.event_canon import canonical_event
    assert canonical_event('3x55 Meter Shuttle Hurdle HIGH 39"', 'Boys') == ('Boys', '3x55 Meter Shuttle Hurdle Relay')
    assert canonical_event('4x55 Meter Shuttle Hurdle INT 36"', 'Boys') == ('Boys', '4x55 Meter Shuttle Hurdle Relay')
    assert canonical_event('4X50 Shuttle Hurdle Relay (30")', 'Girls') == ('Girls', '4x50 Meter Shuttle Hurdle Relay')
    assert canonical_event('4x60 Yard Relay Shut Hurdles', 'Girls') == ('Girls', '4x60 Yard Shuttle Hurdle Relay')


def test_jump_standing_suffix_is_the_standing_jump():
    """Brunswick-Morse 2021 COVID duals print "Boys Long Jump Standing" and
    "Girls Triple Jump Standing": standing jumps, not the long or triple jump."""
    from backend.event_canon import canonical_event
    p = Sub5ColumnParser('x.htm', text='')
    assert p.normalize_event_name('Boys Long Jump Standing') == 'Standing Long Jump'
    assert p.normalize_event_name('Girls Triple Jump Standing') == 'Standing Triple Jump'
    assert p.normalize_event_name('Boys Long Jump') == 'Long Jump'
    assert canonical_event('Standing Triple Jump', 'Boys', 'Indoor')[1] == 'Standing Triple Jump'
    assert canonical_event('Standing Long Jump', 'Girls', 'Indoor')[1] == 'Standing Long Jump'


def test_relay_leg_grade_tag_is_not_part_of_the_name():
    """SMMSITCL 2020 prints relay legs "1) Kubwimana, Ian 6t"; the NE
    Interscholastic 2026 sheet "Ball, Kelsey 9": the grade is not the name."""
    from backend.milesplit import leg_without_grade
    assert leg_without_grade('Kubwimana, Ian 6t') == 'Kubwimana, Ian'
    assert leg_without_grade('Ball, Kelsey 9') == 'Ball, Kelsey'
    assert leg_without_grade('DiCentes, Madi 12') == 'DiCentes, Madi'
    assert leg_without_grade('Henry VIII') == 'Henry VIII'
    assert leg_without_grade('Smith, John') == 'Smith, John'


def test_false_start_is_a_status_not_the_seed():
    """SMAA 2019: '-- Gage Sjostedt  Gorham  10.42  FS' -- 10.42 is the seed;
    with a heat column after FS the heat number had been read as the mark."""
    from backend import milesplit as M
    text = (
        "Boys 55 Meter Hurdles\n"
        "=========================================================================\n"
        "    Name                    Year School                  Seed     Finals  H#\n"
        "=========================================================================\n"
        "  1 Ben Smith                    York                    9.00       8.90   1 \n"
        " -- Gage Sjostedt                Gorham                 10.42         FS   2 \n")
    ev = M.parse(text)[0]
    rows = {r['athlete']: r['result'] for e in ev for r in e['results']}
    assert rows['Ben Smith'] == '8.90'
    assert rows['Gage Sjostedt'] == 'FS'


def test_milesplit_hand_time_suffix():
    """Triple C boys festival 2016 prints hand times '5.4h': the mark is 5.4."""
    from backend import milesplit as M
    assert M.clean_mark('5.4h') == '5.4' and M.clean_mark('1:05.2h') == '1:05.2'
    assert M.clean_mark('5.40') == '5.40' and M.clean_mark('15-04h') == '15-04h'


def test_racetab_division_first_headers():
    """Triple C 2018 (RaceTab): "Junior Boys 40 Yard Dash Prelims" is the boys'
    40 yd junior division, prelim rows; the parser had read no events."""
    from backend import milesplit as M
    text = (
        "                 Junior Boys 40 Yard Dash Prelims               \n"
        "==============================================================\n"
        "    Name                  Yr Team                      Time H#\n"
        "--------------------------------------------------------------\n"
        "  1 Caden True             6 Thornton Middle Scho     5.70   2\n"
        "\n"
        "                    Senior Girls 40 Yard Dash                    \n"
        "=================================================================\n"
        "    Name                  Yr Team                      Time   Pts\n"
        "-----------------------------------------------------------------\n"
        "  1 Maya Panozzo           8 Yarmouth Middle Scho     5.90       \n")
    ev = M.parse(text)[0]
    got = [(e['event'], [(r['athlete'], r['result'], r['type']) for r in e['results']]) for e in ev]
    assert got == [('Boys 40 Yard Dash Junior Division', [('Caden True', '5.70', 'Prelims')]),
                   ('Girls 40 Yard Dash Senior Division', [('Maya Panozzo', '5.90', 'Finals')])], got
    # SMMSAC 2017 abbreviates the division: "Jr Girls 600 Yard Run", "Int Boys 440 Yard Dash"
    text = (
        "                      Jr Girls 600 Yard Run                      \n"
        "=================================================================\n"
        "    Name                  Yr Team                      Time   Pts\n"
        "-----------------------------------------------------------------\n"
        "  1 Miieke Butterbaugh     6 Cape Elizabeth Middl  2:02.80      6\n"
        "\n"
        "                     Int Boys 440 Yard Dash                      \n"
        "=================================================================\n"
        "    Name                  Yr Team                      Time   Pts\n"
        "-----------------------------------------------------------------\n"
        "  1 Mac Madore             7 Greely Middle School  1:25.60      6\n")
    ev = M.parse(text)[0]
    got = [(e['event'], [r['athlete'] for r in e['results']]) for e in ev]
    assert got == [('Girls 600 Yard Run Junior Division', ['Miieke Butterbaugh']),
                   ('Boys 440 Yard Dash Intermediate Division', ['Mac Madore'])], got
    # a header printed ~10 columns right of its marks ("Time         H#"): the heat number sat
    # nearer the Time label and was taken as the mark (SMMSAC 3/11/2017 Sr Boys 40 prelims)
    text = (
        "   Sr Boys 40 Yard Dash Prelims                 \n"
        "==============================================================\n"
        "    Name                  Yr Team                        Time         H#\n"
        "--------------------------------------------------------------\n"
        "  1 Isaac Rawson           8 Biddeford Middle Sch     5.10   1\n")
    ev = M.parse(text)[0]
    assert [(r['athlete'], r['result']) for r in ev[0]['results']] == [('Isaac Rawson', '5.10')], ev


def test_coed_relay_score_copies_are_dropped():
    """emitlrelays2020 prints the coed sprint medley as Mixed and again as
    'Boys ... Coed male' / 'Girls ... COED female' (team scoring): one race."""
    from backend.parsers.column import drop_coed_score_copies
    rows = [{'school': 'Bangor', 'result': '2:53.20'}, {'school': 'Brewer', 'result': '2:59.98'}]
    ev = [{'gender': 'Mixed', 'event': '1200 Sprint Medley COED Relay', 'results': rows},
          {'gender': 'Boys', 'event': '1200 Sprint Medley Coed male', 'results': rows},
          {'gender': 'Girls', 'event': '1200 Sprint Medley COED female', 'results': rows},
          {'gender': 'Boys', 'event': '1200 Sprint Medley', 'results': [{'school': 'Hampden', 'result': '2:53.82'}]}]
    out = drop_coed_score_copies(ev)
    assert [(e['gender'], e['event']) for e in out] == [('Mixed', '1200 Sprint Medley COED Relay'), ('Boys', '1200 Sprint Medley')]


def test_xc_placed_nt_row_keeps_its_team_place():
    """A placed finisher whose printed time was impossible (stored "NT",
    2011 Wells girls 0:01) still takes the place when team scores are checked."""
    from backend import qaqc
    rows = [{'place': i + 1, 'school': s, 'result': t} for i, (s, t) in enumerate(
        [('A', 'NT'), ('B', '20:00'), ('A', '20:10'), ('B', '20:20'), ('A', '20:30')])]
    places = qaqc._xc_team_places(rows, min_team=0)
    assert places['A'] == [1, 3, 5] and places['B'] == [2, 4]


def test_xc_three_scorer_table_verifies():
    """A meet whose table prints every team's 3 scorers (2026 East-West
    Conference: top 3 score) is checked on 3 places, not 5."""
    from backend import qaqc
    schools = ['A', 'B', 'A', 'B', 'A', 'C', 'B', 'C', 'C']
    rows = [{'place': i + 1, 'school': s, 'result': f'{18 + i}:00'} for i, s in enumerate(schools)]
    block = {'gender': 'Boys', 'teams': [{'team': 'A', 'score': 9, 'places': [1, 3, 5]},
                                         {'team': 'B', 'score': 13, 'places': [2, 4, 7]},
                                         {'team': 'C', 'score': 23, 'places': [6, 8, 9]}]}
    assert qaqc._xc_verify_block(block, rows)['status'] == 'verified'


def test_file_level_reads_parse_and_source_stems():
    # a parse keeps a '.txt' its source had ('coastal-girls.txt'); the sync passes the source file
    # name ('coastal-girls.txt.htm'); both are the middle-school meet the runners showed
    from backend import school_catalog as sc
    saved = sc._FILE_LEVELS
    sc._FILE_LEVELS = {'2015/XC/coastal-girls.txt': 'Ellsworth MS runners'}
    try:
        assert sc.file_level(2015, 'XC', 'coastal-girls.txt') == 'ms'
        assert sc.file_level(2015, 'XC', 'coastal-girls.txt.htm') == 'ms'
        assert sc.file_level(2015, 'XC', 'coastal-boys.txt') is None
        assert sc.file_level(2016, 'XC', 'coastal-girls.txt') is None
    finally:
        sc._FILE_LEVELS = saved


def test_xc_names_agree_across_two_copies_of_a_race():
    # a sub5 sheet and the MileSplit copy of one race print the same runner differently
    # (Second Seven 2012, Marshwood 10/6/16, Freeport 10/7/21): one result, not two
    from backend.scraper_v2 import xc_names_agree, xc_fuller_name
    for a, b, full in [('Cooper', 'Sierra Cooper', 'Sierra Cooper'),
                       ('Y. Nure', 'Yahya Nure', 'Yahya Nure'),
                       ('A. Troxewll', 'Alex Troxell', 'Alex Troxell'),
                       ('Henry B Horne', 'Henry Horne', 'Henry Horne'),
                       ('Kinney', 'X Kinney', 'Kinney'),
                       ('Pisani Julia', 'Julia Pisani', 'Pisani Julia'),
                       ('Karan', 'Alex Karam', 'Alex Karam'),
                       ('Calob Holt-', 'Caleb Holt-fitzgerald', 'Caleb Holt-fitzgerald'),
                       ('David FPhinney', 'David Phinney', 'David FPhinney')]:
        assert xc_names_agree(a, b) and xc_names_agree(b, a), (a, b)
        assert xc_fuller_name(a, b) == full, (a, b)
    for a, b in [('Mark Donahue', 'Matt Donahue'), ('J. Smith', 'Kate Smith'), ('Brady', 'Shane West')]:
        assert not xc_names_agree(a, b), (a, b)


def test_sex_column_read_onto_names_files_each_row_by_it():
    # OCT-7-RESULTS 2021 prints 'Horne, Henry  B FREE 1642': the B/G column is the runner's sex,
    # not an initial; girls read into the boys' race go to the girls' race
    from backend.scraper_v2 import file_by_sex_column
    boys = [{'athlete': f'Boy{i}, Sam B', 'school': 'FREE', 'result': '17:00', 'place': i} for i in range(1, 7)]
    girls = [{'athlete': f'Girl{i}, Ann G', 'school': 'YORK', 'result': '20:00', 'place': i} for i in (1, 3)]
    stray = {'athlete': 'Girl2, Eve G', 'school': 'YORK', 'result': '20:30', 'place': 2}
    data = {'events': [{'event': '3 Mile Run CC', 'gender': 'Boys', 'results': boys + [stray]},
                       {'event': '3 Mile Run CC', 'gender': 'Girls', 'results': girls}]}
    file_by_sex_column(data)
    b, g = data['events']
    assert [r['athlete'] for r in b['results']] == [f'Boy{i}, Sam' for i in range(1, 7)]
    assert [r['athlete'] for r in g['results']] == ['Girl1, Ann', 'Girl2, Eve', 'Girl3, Ann']


def test_xc_yard_course_is_not_a_5k():
    # Laliberte 2017-2024 prints '3900 Yard Run CC Varsity' / '3800 Yard Run CC JV'
    from backend.event_canon import canonical_event
    from backend.xc_course_model import event_distance
    assert canonical_event('3900 Yard Run CC Varsity', 'Boys', 'XC') == ('Boys', '3900 Yard Cross Country')
    assert event_distance('Boys 3900 Yard Cross Country') == 3600


def test_xc_bare_race_takes_the_course_the_other_sexs_sheet_states(tmp_path=None):
    # Lee Invitational 2019: leeboys_sept19 prints no distance; leegirls_sept19 runs '2.5 Mile Run CC Varsity'/'JV'
    import json, tempfile
    from backend.scraper_v2 import xc_sibling_distance
    d = tempfile.mkdtemp()
    with open(os.path.join(d, 'leegirls_sept19.txt.json'), 'w') as fh:
        json.dump({'events': [{'event': '2.5 Mile Run CC Varsity', 'results': [{}]},
                              {'event': '2.5 Mile Run CC JV', 'results': [{}]}]}, fh)
    with open(os.path.join(d, 'xBoys.json'), 'w') as fh:
        json.dump({'events': [{'event': '3.1 Mile Run CC', 'results': [{}]},
                              {'event': '2 Mile Run CC JV', 'results': [{}]}]}, fh)
    assert xc_sibling_distance(d, 'leeboys_sept19.txt.json') == '2.5 Mile'
    assert xc_sibling_distance(d, 'xGirls.json') is None        # two courses: no single answer
    assert xc_sibling_distance(d, 'results.json') is None       # no sibling sheet


def test_bare_xc_race_too_fast_for_5k_is_not_a_5k():
    # 'watervillemsboys_oct19' states no distance; its winner ran 9:25 -- not a 5K
    from backend.scraper_v2 import xc_too_fast_for_5k
    assert xc_too_fast_for_5k([{'result': '9:25'}, {'result': '10:02'}], 'Boys')
    assert not xc_too_fast_for_5k([{'result': '15:48'}, {'result': '16:30'}], 'Boys')
    assert xc_too_fast_for_5k([{'result': '15:55'}], 'Girls')
    assert not xc_too_fast_for_5k([{'result': '18:21'}], 'Girls')


def test_frosh_soph_relay_is_its_own_event():
    # Westbrook Relays 2011: the frosh-soph 4x100 had been filed inside the varsity 4x100
    from backend.event_canon import canonical_event
    assert canonical_event('Boys 4x100 Meter Frosh-SophRelay', 'Boys', season='Outdoor') == ('Boys', '4x100 Meter Relay Freshman/Sophomore')
    assert canonical_event('Girls 4x100 Meter Relay FRESH/SOPH', 'Girls', season='Outdoor') == ('Girls', '4x100 Meter Relay Freshman/Sophomore')
    assert canonical_event('1600 Sprint Medley FRESHMAN', 'Boys', season='Outdoor') == ('Boys', '1600 Meter Sprint Medley Relay Freshman')
    assert canonical_event('Boys 4x100 Meter Relay', 'Boys', season='Outdoor') == ('Boys', '4x100 Meter Relay')
    assert canonical_event('Boys 55 meter Hurdles JV', 'Boys', season='Outdoor') == ('Boys', '55 Meter Hurdles')


def test_whole_second_sprint_time_in_sort_order_is_a_hand_time():
    # Vacation Invitational 2021 girls 100: '15' and '16' between 14.6 and 16.1 are hand times
    from backend.scraper_v2 import whole_second_hand_times
    rows = [{'result': t} for t in ['14.6', '15', '15.1', '15.9', '16', '16', '16.1']]
    assert whole_second_hand_times(rows, 'Girls 100 Meter Dash') == {id(rows[1]), id(rows[4]), id(rows[5])}
    # a heat or place number after the last time is no time ('5' in a 200 after 47.68), nor one under the floor
    rows = [{'result': t} for t in ['29.1', '47.68', '5']]
    assert not whole_second_hand_times(rows, 'Girls 200 Meter Dash')
    # out of sort order: a leaked number, not a time
    rows = [{'result': t} for t in ['13.8', '30', '14.1']]
    assert not whole_second_hand_times(rows, 'Boys 100 Meter Dash')
    # 400 m: '61' after 57.6 is a hand time; 55 m and long relays are left alone
    rows = [{'result': t} for t in ['57.6', '61']]
    assert whole_second_hand_times(rows, 'Boys 400 Meter') == {id(rows[1])}
    # a 4x100 in sort order (Poland 2011: GNG 46, Freeport 46.3, NYA 49, Poland 52.0); points under the floor are not
    rows = [{'result': t} for t in ['46', '46.3', '49', '52.0']]
    assert whole_second_hand_times(rows, 'Boys 4x100 Meter Relay') == {id(rows[0]), id(rows[2])}
    assert not whole_second_hand_times([{'result': '48.2'}, {'result': '15'}], 'Boys 4x100 Meter Relay')
    assert not whole_second_hand_times([{'result': '3:58.0'}, {'result': '103'}], 'Girls 4x400 Meter Relay')
    assert not whole_second_hand_times([{'result': '7.1'}, {'result': '8'}], 'Boys 55 Meter Dash')


def test_xc_time_slower_than_the_next_places_is_a_sheet_typo():
    # Marshwood 2006: 'M. Larivee 48:00.0' placed 14th between 20:45.8 and 21:05
    from backend.scraper_v2 import xc_out_of_order_times
    rows = [{'place': p, 'result': t} for p, t in
            [(13, '20:45.8'), (14, '48:00.0'), (15, '21:05'), (16, '21:10'), (17, '21:20')]]
    assert xc_out_of_order_times(rows) == {id(rows[1])}
    # Windham 2011: 'Leon Taquet 21:05' 47th between 22:03 and 22:08
    rows = [{'place': p, 'result': t} for p, t in [(45, '21:58'), (46, '22:03'), (47, '21:05'), (48, '22:08')]]
    assert xc_out_of_order_times(rows) == {id(rows[2])}
    # a close finish a few seconds out of order is left alone
    rows = [{'place': p, 'result': t} for p, t in [(1, '17:00'), (2, '17:20'), (3, '17:10'), (4, '17:30')]]
    assert not xc_out_of_order_times(rows)

def test_xc_whole_minute_time_far_behind_a_timed_field_is_an_estimate():
    # 2013 Western Maine Class C: 'Devin Jache 40:00.00' last, after 28:26.95
    from backend.scraper_v2 import xc_estimated_times
    rows = [{'place': i + 1, 'result': f'{17 + i}:{(7 * i + 3) % 60:02d}.{i:02d}'} for i in range(11)]
    rows.append({'place': 12, 'result': '40:00.00'})
    assert xc_estimated_times(rows) == {id(rows[-1])}
    # a hand-timed race of whole minutes is left alone
    rows = [{'place': i + 1, 'result': f'{20 + 2 * i}:00'} for i in range(12)]
    assert not xc_estimated_times(rows)

def test_xc_class_glued_to_an_unplaced_rows_school():
    # 2018 Panther 2 miler: '--  Grace Carlson  FR Foxcroft Academy  DNF'
    from backend.scraper_v2 import GRADE_SCHOOL
    assert GRADE_SCHOOL.match('FR Foxcroft Academy').group(1) == 'FR'
    assert GRADE_SCHOOL.match('10 Mdi').group(1) == '10'
    assert not GRADE_SCHOOL.match('Foxcroft Academy')
    assert not GRADE_SCHOOL.match('St. Dominic')
    assert GRADE_SCHOOL.match('SO Skowhegan').group(1) == 'SO'
    assert not GRADE_SCHOOL.match('SO Portland')   # South Portland, not a sophomore
    assert not GRADE_SCHOOL.match('SO Maine Catholi')   # Southern Maine Catholic MS team (2010 SMAA MS invite)
    assert GRADE_SCHOOL.match('SO Maine Cathlol').group(1) == 'SO'   # 2011 XC: mapped via 'Maine Cathlol' seed rule

def test_meet_report_keeps_an_unplaced_dnf():
    # Ellsworth Invitational 2024: '--   MAYHEW, Lillian   JR   Hermon High Scho   -   DNF ---   ---'
    import re as _re
    from backend.parsers.meetreport import _IND
    m = _IND.search('  --   MAYHEW, Lillian             JR     Hermon High Scho        -         DNF ---             ---')
    assert m and m.group('place') == '--' and m.group('time') == 'DNF'
    m = _IND.search('  12   NELSON, Casey               SR   Hampden Academy          8         17:41.20')
    assert m and m.group('place') == '12' and m.group('time') == '17:41.20'

def test_xc_coach_in_the_open_race_is_no_runner():
    # Mt Blue Relays 2005: 'Rolleston Coach George Foxcroft NS' stored as 'Coach George Rolleston'
    from backend.scraper_v2 import XC_COACH
    assert XC_COACH.search('Coach George Rolleston') and XC_COACH.search('Rolleston Coach')
    assert not XC_COACH.search('Coachman Smith') and not XC_COACH.search('Ella Coaches')

def test_metric_xc_course_off_the_track_list_is_not_a_5k():
    # Lawrence JH '2400 Meter Run', York MS '2436 Meter Run CC' were stored as 5K
    from backend.event_canon import canonical_event
    assert canonical_event('2400 Meter Run', 'Boys', 'XC') == ('Boys', '2400 Meter Cross Country')
    assert canonical_event('2436 Meter Run CC', 'Girls', 'XC') == ('Girls', '2436 Meter Cross Country')
    assert canonical_event('5000 Meter Run CC', 'Boys', 'XC') == ('Boys', '5K Cross Country')



def test_milesplit_own_track_sheet():
    # MileSplit's raw track pages (KVAC Meet 4A 2026): title, "Finals", ruler,
    # "NAME YR TEAM MARK H# WIND" -- read no events before
    from backend import milesplit as M
    text = '\n'.join([
        'Boys 4x800 Meter Relay  ', 'Finals',
        '=' * 105,
        '      NAME                          YR   TEAM                               MARK           H#    WIND',
        '=' * 103,
        '1                                        Cony High School                   10:15.49       1     ',
        '', '',
        'Girls 55 meter Hurdles  ', 'Finals',
        '=' * 105,
        '      NAME                          YR   TEAM                               MARK           H#    WIND',
        '=' * 103,
        '1     Gracie Jewell                 9    Skowhegan Area High School         9.46           1     ',
        ''])
    ev, _ = M.parse(text)
    assert [(e['event'], e['is_relay']) for e in ev] == [('Boys 4x800 Meter Relay', True), ('Girls 55 meter Hurdles', False)], ev
    assert ev[0]['results'][0]['school'] == 'Cony High School' and ev[0]['results'][0]['result'] == '10:15.49'
    r = ev[1]['results'][0]
    assert (r['athlete'], r['grade'], r['school'], r['result']) == ('Gracie Jewell', '9', 'Skowhegan Area High School', '9.46'), r
    ev, rk = M.parse('\n'.join(text.split('\n')[:6] + [
        'Girls JR DIVISION  Team Scores', '      TEAM                               SCORE', '=' * 50,
        '1     York High School                   46', '2     Wells High School                  39', '']))
    assert len(ev[0]['results']) == 1 and [t['score'] for t in rk[0]['teams']] == [46, 39], (ev, rk)



def test_looselist_last_first_run_into_its_code():
    # SMAA weekly 2026: "von Spiegelfeld, Leopold" was stored under team "Leopold_MARH";
    # "Myers-Thivierge, EmersonNOHS" rows were dropped
    from backend.parsers.looselist import LooseListParser
    p = LooseListParser()
    for row, want in [('9 #30 von Spiegelfeld, Leopold MARH    1:52.75', ('von Spiegelfeld, Leopold', '1:52.75')),
                      ('2 #114 Canete Aragones, CandelaWEHS    2:53.68', ('Canete Aragones, Candela', '2:53.68')),
                      ('4 #108 Myers-Thivierge, EmersonNOHS 12-06.75', ('Myers-Thivierge, Emerson', '12-06.75'))]:
        r = p._parse_row(row, False)
        assert r and (r['athlete'], r['result']) == want, (row, r)


def test_milesplit_cut_off_first_name_is_the_same_runner():
    from backend.milesplit import same_runner
    assert same_runner('damion gerdingshaw', 'dam gerdingshaw')
    assert same_runner('b rancattibragg', 'brady rancattibragg')
    assert not same_runner('haddon doyle', 'nathan wilcox')
    assert not same_runner('emma smith', 'emily smith')
    assert not same_runner('jo li', 'joe li')   # no whole shared word of 3+ letters


def test_milesplit_ms_untitled_relay_and_division_team_scores():
    from backend.milesplit import parse
    text = """Boys 40 yard Dash SR BOYS 
Finals
==========================================================================================
      NAME                          YR   TEAM                               MARK           H#    WIND
==========================================================================================
1     Owen Crockett                 8    Biddeford Middle School            6.31           2     


Boys  SR BOYS 
Finals
==========================================================================================
      NAME                          YR   TEAM                               MARK           H#    WIND
==========================================================================================
1                                        Biddeford Middle School            2:00.49        1     


Boys JR BOYS  Team Scores
      TEAM                               SCORE
==================================================
1     Southern Maine Catholic            32
2     Biddeford Middle School            12
Girls Shot Put JR GIRLS 
Finals
==========================================================================================
      NAME                          YR   TEAM                               MARK           H#    WIND
==========================================================================================
"""
    events, rankings = parse(text)
    rows = [(e['event'], x.get('athlete') or x.get('school'), x['result']) for e in events for x in e['results']]
    # the untitled SR section is the 4x210yd relay (the same sheets name it so in 2025; its time fits)
    assert rows == [('Boys 40 yard Dash SR BOYS', 'Owen Crockett', '6.31'),
                    ('Boys 4x210yd Relay SR BOYS', 'Biddeford Middle School', '2:00.49')], rows
    assert rankings == [{'gender': 'Boys', 'teams': [{'rank': 1, 'team': 'Southern Maine Catholic', 'score': 32}, {'rank': 2, 'team': 'Biddeford Middle School', 'score': 12}]}], rankings
    from backend.event_canon import canonical_event
    assert canonical_event('Boys 4x210yd Relay SR BOYS', 'Boys')[1] == '4x210 Yard Relay'
    # a time that can't be that relay, or a named runner, leaves the section unfiled
    bad = text.replace('2:00.49', '3:40.00')
    assert [e['event'] for e in parse(bad)[0]] == ['Boys 40 yard Dash SR BOYS']
    jr = text.replace('Boys  SR BOYS', 'Boys  JR BOYS').replace('                                        Biddeford Middle School            2:00.49',
                                                               ('      Ann Lee'.ljust(36) + '7   ') + 'Biddeford Middle School            1:20.49')
    assert [e['event'] for e in parse(jr)[0]] == ['Boys 40 yard Dash SR BOYS']


def test_milesplit_bulk_small_race_is_not_matched_to_a_held_race():
    from backend import milesplit_bulk as mb
    held = {'festival': mb._near({'events': [{'results': [
        {'athlete': 'Laura Sholl', 'result': '1:14.57', 'place': 1}, {'athlete': 'Maysun Burnham', 'result': '1:17.81', 'place': 2},
        {'athlete': 'Emma Stevens', 'result': '1:19.21', 'place': 3}, {'athlete': 'A B', 'result': '1:20.00', 'place': 4}]}]})}
    mb._HELD_RUNNERS[(1999, 'Indoor')] = held
    doc = {'events': [{'results': [{'athlete': 'Laura Sholl', 'result': '1:14.50', 'place': 1},
                                   {'athlete': 'Maysun Burnham', 'result': '1:17.90', 'place': 2},
                                   {'athlete': 'Emma Stevens', 'result': '1:18.60', 'place': 3}]}]}
    assert mb.race_homes(doc, 1999, 'Indoor') == ['small']
    del mb._HELD_RUNNERS[(1999, 'Indoor')]


def test_tied_final_keeps_printed_mark_over_tie_break():
    from backend.parsers.column import ColumnStrategyParser
    text = """Marathon Elite Invitational - 1/10/2026

Event 2  Boys 55 Meter Hurdles
================================================================
    Name                    Year School                  Finals 
================================================================
Finals
  1 Devin Berry               11 South Portla              7.71  
  2 Abdulkadir Munye          11 Deering High              8.01  
  3 Noah Madden               11 Hampden Acad              8.10  
  5 Caleb Ramsell             12 South Portla              8.40   8.391
  6 Brady Webber              12 Freeport Hig              8.40   8.393
  7 Mason Arbour              12 Windham High              8.54  
"""
    r = ColumnStrategyParser().parse(text, 'x.htm', 'Indoor')
    marks = {x['athlete']: x['result'] for e in r['events'] for x in e['results']}
    assert marks['Caleb Ramsell'] == '8.40' and marks['Brady Webber'] == '8.40' and marks['Mason Arbour'] == '8.54', marks


def test_looselist_two_column_row_glued_to_the_next_column():
    text = """SMAA WK 5 MEET 4 - 1/24/2026
Boys 600 Meter Run Open Division
      Name                         Team         Finals
Finals
   14 #50 Smith, Joe                  MARH        2:05.10
   15 #53 Sheehan-Kopp, Calvin       MARH        2:07.90   6 #47 Horvath, Baylor   MARH   7-06.00
   16 #41 Day, Ayden                 MARH        2:09.36
"""
    res = LooseListParser().parse(text, 'x.pdf', 'Indoor')
    rows = [(x['athlete'], x['result']) for e in res['events'] for x in e['results']]
    assert ('Sheehan-Kopp, Calvin', '2:07.90') in rows, rows
    assert not any(r[1] == '7-06.00' for r in rows), rows


def test_ledger_december_indoor_listing_opens_next_season():
    import json, tempfile, os
    import backend.meet_ledger as ml
    d = tempfile.mkdtemp()
    json.dump({'site': 'milesplit', 'year': 2025, 'season': 'Indoor', 'meets': [
        {'id': '1', 'name': 'KVAC Meet 1A', 'date': '2025-12-12'},
        {'id': '2', 'name': 'KVAC Meet 3A', 'date': '2025-01-10'}]},
        open(os.path.join(d, 'milesplit-2025-Indoor.json'), 'w'))
    old = ml.LISTINGS
    ml.LISTINGS = d
    try:
        got = {l['id']: l['year'] for l in ml.load_listings()}
    finally:
        ml.LISTINGS = old
    assert got == {'1': 2026, '2': 2025}, got


def test_milesplit_updated_posting_supersedes_the_original():
    from backend.milesplit import superseded
    ids = lambda fs: [f['id'] for f in superseded([dict(name=n, id=i) for n, i in fs])]
    assert ids([('Results', 1), ('Updated Results 12/15', 2)]) == [2]
    assert ids([('Boys Results', 1), ('Girls Results', 2), ('Updated Boys Results', 3), ('Updated Girls Results', 4)]) == [3, 4]
    assert ids([('BOYS (UPDATED 5/16)', 1), ('GIRLS', 2)]) == [1, 2]
    assert ids([('Boys Results Updated 8/30', 1), ('Girls Results', 2)]) == [1, 2]


def test_milesplit_tab_sheet_read_by_its_header_columns():
    from backend.milesplit import parse_tab
    txt = "Boys 400 meter Dash Finals\nPLACE\tNAME\tGRADE\tGENDER\tTEAM\tMARK\tHEAT\tWIND\n" \
          "1\tCaleb March\t12\tm\tHampden Academy\t52.64\t4\t\n" \
          "\tCamden Bunnell\t10\tm\tEllsworth High School\t--\t1\t\n"
    ev, _ = parse_tab(txt)
    r = ev[0]['results']
    assert len(r) == 1 and r[0]['athlete'] == 'Caleb March' and r[0]['school'] == 'Hampden Academy' \
        and r[0]['grade'] == '12' and r[0]['result'] == '52.64', r


def test_milesplit_tab_sheet_feet_typed_with_an_apostrophe():
    from backend.milesplit import parse_tab
    ev, _ = parse_tab("Boys Shot Put\n1\tMike\tBurgess\tGreely\t52'2\n2\tJack\tFellows\tGreely\t50'9.5\"\n")
    assert [r['result'] for r in ev[0]['results']] == ['52-2', '50-9.5'], ev


def test_milesplit_tab_sheet_unplaced_row_with_empty_cells():
    from backend.milesplit import parse_tab
    ev, _ = parse_tab("Boys 800 Meter Run\n17\tSmith, Al\tGreely\t2:46.0\nJudge, Richard\t\tGreely\t2:47.7\n")
    assert [(r['place'], r['athlete'], r['result']) for r in ev[0]['results']] == [(17, 'Smith, Al', '2:46.0'), (None, 'Judge, Richard', '2:47.7')], ev


def test_milesplit_table_with_first_and_last_names_in_two_cells():
    from backend.milesplit import parse_tab, names_table
    t = names_table(["Varsity Girls 200m Dash\t\t\t\t\t", "Place\tFirst Name\tLast Name\tGrade\tTeam\tFinals",
                     "1\tEmma\tTurton\t8\tPOL\t27.2", "2\t\tBartlett\t7\tKennebunk\t28.65", "3\t\t\t\t\t", "\tJane\tPryzant\t\tFHS\t32.4"])
    ev, _ = parse_tab('x\n' + '\n'.join(t))
    assert [(r['place'], r['athlete'], r['grade'], r['school'], r['result']) for r in ev[0]['results']] == [
        (1, 'Emma Turton', '8', 'POL', '27.2'), (2, 'Bartlett', '7', 'Kennebunk', '28.65'), (None, 'Jane Pryzant', '', 'FHS', '32.4')], ev


def test_milesplit_xc_rows_with_bib_and_team_place_before_the_name():
    from backend.milesplit import parse_xc_any
    head = "Boys 5k Run\n=====\nPLC BIB   PTS  NAME                 TEAM          TIME     PACE\n=====\n"
    ev, _ = parse_xc_any(head + " 1    95     1      NICHOLAS HARRIMAN      0     LISBON            17:29      5:38\n 2 159       2      JESSE STEVENS          0     WINTHROP          19:04      6:09\n")
    assert [(r['place'], r['athlete'].upper(), r['school'], r['result']) for r in ev[0]['results']] == [(1, 'NICHOLAS HARRIMAN', 'LISBON', '17:29'), (2, 'JESSE STEVENS', 'WINTHROP', '19:04')], ev
    ev, _ = parse_xc_any("Girls 1.5 Mile Run\n=====\nPlace No. Name                   Sex School              time\n    1  606 Anna Foster            F   6 Windham            9:18\n    2  299 Peyton Morton          F   6 Gorham             9:40\n")
    assert [(r['athlete'], r['grade'], r['school'], r['result']) for r in ev[0]['results']] == [('Anna Foster', '6', 'Windham', '9:18'), ('Peyton Morton', '6', 'Gorham', '9:40')], ev


def test_milesplit_senior_division_team_scores_are_not_results():
    from backend.milesplit import parse
    text = """Boys 55 Meter Hurdles Open Division
Finals
=========================================================================================================
      NAME                          YR   TEAM                               MARK           H#    WIND
=======================================================================================================
1     Isaac Arey                    10   South Portland High School         8.94           1     


Girls Senior Division Team Scores
      TEAM                               SCORE
==================================================
1     South Portland High School         63.5
2     Windham High School                50
"""
    ev, rank = parse(text)
    rows = [r for e in ev for r in e['results']]
    assert len(rows) == 1 and rows[0]['athlete'] == 'Isaac Arey', rows
    assert rank and rank[0]['gender'] == 'Girls' and len(rank[0]['teams']) == 2, rank


def test_milesplit_nickname_in_parentheses_is_dropped():
    from backend.milesplit import drop_nickname
    assert drop_nickname('Carmen (Scar) Brown') == 'Carmen Brown'
    assert drop_nickname('Abigail (Abb Dorrington') == 'Abigail Dorrington'
    assert drop_nickname('Nolan Circo (H)') == 'Nolan Circo'
    assert drop_nickname('Jamari (Jj) Jenkins') == 'Jamari Jenkins'
    assert drop_nickname('Charles (CJ) Yanush') == 'Charles Yanush'
    assert drop_nickname('Mary Smith') == 'Mary Smith'


def test_event_canon_ms_yard_relays_with_glued_unit():
    from backend.event_canon import canonical_event as c
    assert c('Girls JR 4x140y Relay', 'Girls') == ('Girls', '4x140 Yard Relay')
    assert c('Boys INT 4x140yd Relay BOYS', 'Boys') == ('Boys', '4x140 Yard Relay')
    assert c('Girls SR 4X210Y Relay', 'Girls') == ('Girls', '4x210 Yard Relay')
    assert c('Boys 4x800 Meter Relay', 'Boys') == ('Boys', '4x800 Meter Relay')
    assert c('Girls 4x200 Meter Relay', 'Girls') == ('Girls', '4x200 Meter Relay')



def test_milesplit_judged_time_with_j_prefix_is_kept():
    from backend.milesplit import parse
    text = """Girls 1 Mile Run OPEN GIRLS
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
  1 Zompa, Ava                   SCAR                   J7:17.50
  2 Cashin, Mae                  SCAR                   J7:17.50
  3 Lee, Ann                     BIDD                     7:40.10
"""
    rows = [(x['athlete'], x['result']) for e in parse(text)[0] for x in e['results']]
    assert rows == [('Zompa, Ava', '7:17.50'), ('Cashin, Mae', '7:17.50'), ('Lee, Ann', '7:40.10')], rows

def test_coop_follows_the_years_it_competed():
    """Sumner/Narraguagus indoor ran as one team in 2018 and from 2024 on, separately in between:
    the scoring unit and a printed co-op label follow the year."""
    from backend.school_catalog import team_unit, coop_or_host
    co = 'coop-it-sumner-narraguagus'
    assert team_unit('me-hs-sumner', 2018, 'Indoor') == co
    assert team_unit('me-hs-narraguagus', 2025, 'Indoor') == co
    for y in (2012, 2019, 2021, 2023):
        assert team_unit('me-hs-sumner', y, 'Indoor') == 'me-hs-sumner'
        assert coop_or_host(co, y, 'Indoor') == 'me-hs-sumner'
    assert team_unit('me-hs-narraguagus', 2025, 'XC') == 'me-hs-narraguagus'


def test_sprint_medleys_are_named_by_distance():
    """An 800, 1200 and 1600 sprint medley are different races (EMITL relays 2018 stored its 1200 and
    1600 under one 'Sprint Medley Relay')."""
    from backend.event_canon import canonical_event as c
    assert c('800 Sprint Medley', 'Boys', 'Indoor') == ('Boys', '800 Meter Sprint Medley Relay')
    assert c('1600 Sprint Medley Long', 'Boys', 'Indoor') == ('Boys', '1600 Meter Sprint Medley Relay')
    assert c('1200 Sprint Medley', 'Mixed', 'Indoor') == ('Mixed', '1200 Meter Sprint Medley Relay')
    assert c('1760 Sprint Medley Long', 'Girls', 'Indoor') == ('Girls', '1760 Yard Sprint Medley Relay')
    assert c('Sprint Medley Relay', 'Girls', 'Outdoor') == ('Girls', 'Sprint Medley Relay')
    # (Scarborough Relays 2013's 'Short Distance Medley' is its own race, not the DMR)
    assert c('Short Distance Medley Relay', 'Girls', 'Outdoor') == ('Girls', 'Short Distance Medley Relay')
    assert c('Distance Medley Relay', 'Girls', 'Outdoor') == ('Girls', 'Distance Medley Relay')
    # (Waterville Relays' co-ed 2x800 race walk, one boy and one girl: its own event, was dropped)
    assert c('2x800 Meter Relay Race Walk', 'Mixed', 'Outdoor') == ('Mixed', '2x800 Meter Race Walk Relay')
    assert c('Girls 2x800 Meter Relay Co-Ed G RW', 'Girls', 'Outdoor') == ('Girls', '2x800 Meter Race Walk Relay')
    assert c('Distance Medley 4K', 'Boys', 'Indoor') == ('Boys', 'Distance Medley Relay')


def test_compact_continuation_rows_and_shifted_grade_column():
    """2018 KVAC Class A/B PDFs: a page-top continuation printed in a compact font
    ("16 Labbe, Sarah   SR Messalonskee   30.53"), a 'Yr' header left of the grades
    ("SO    Winslow" is grade then school), and a cramped row starting left of the
    Name header ("  4 Meader, Brianna      JR Lawrence") all read whole."""
    import re
    from backend.parsers.hytek import HyTekStandardParser, HyTekSMAAParser
    from backend.parser import Sub5ColumnParser as P
    row = ['  16 Labbe, Sarah         SR Messalonskee      30.53']
    r, _ = HyTekStandardParser().parse_row(row, 0, 'Girls', '200 Meter Dash', '2018', 'd', 'm', 'x Indoor')
    assert (r['athlete_name'], r['school'], r['mark']) == ('Labbe, Sarah', 'Messalonskee', '30.53')
    r, _ = HyTekSMAAParser().parse_row(['7 Walker, James        SR Skowhegan     35-06.00 1'], 0, 'Boys',
                                       'Shot Put', '2018', 'd', 'm', 'x Indoor')
    assert (r['athlete_name'], r['mark']) == ('Walker, James', '35-06.00')
    lines = ['Event 29 Girls 2 Mile Run CLASS B', '       Name                   Yr School             Finals',
             'Finals', '   1   Tiner, Olivia          FR Winslow           12:49.24   10',
             '  4 Meader, Brianna      JR Lawrence       13:23.25 4',
             '  1      Spaulding, Maximus         SO    Winslow               53.16   10']
    rows = P('x.pdf', text='\n'.join(lines)).parse_event_block(dict(
        lines=lines, is_relay=False, event='2 Mile Run', gender='Girls', original_event_name='Girls 2 Mile Run'))
    assert [(x['athlete'], x['school'], x['grade']) for x in rows] == [
        ('Tiner, Olivia', 'Winslow', 'FR'), ('Meader, Brianna', 'Lawrence', 'JR'), ('Spaulding, Maximus', 'Winslow', 'SO')]
    page = ('Finals ... (Event 20 Boys 400 Meter Dash CLASS A)                    16 Labbe, Sarah         SR Messalonskee      30.53\n'
            '      Name                      Yr School           Finals           17 Crowell, Emily       SO Messalonskee      30.75\n'
            '  14      Ousmane, Amadou             SR    Edward Little         1:01.34          18      Schinhofen, Rayna          FR Brunswick                30.93\n'
            '                     Name                       Yr School     Finals                Name                  Yr School    Finals')
    out = P.split_pdf_columns(page)
    assert '16 Labbe, Sarah' in out and 'CLASS A)' in out.split('16 Labbe')[0] and \
        not re.search(r'CLASS A\)\s+16', out)


def test_pentathlon_leg_named_first_and_smaa_grade_before_school():
    """Hy-Tek flat rows name a pentathlon leg first ('55 Meter Hurdles Indoor Pentathlon'): a leg,
    not the total. A grade the SMAA reader finds before the school ('SR Messalonskee') is the grade."""
    from backend.event_canon import canonical_event as c
    from backend.parsers.hytek import HyTekSMAAParser
    assert c('55 Meter Hurdles Indoor Pentathlon', 'Girls', 'Indoor') == ('Girls', 'Indoor Pentathlon: 55 Meter Hurdles')
    assert c('Girls Indoor Pentathlon', 'Girls', 'Indoor') == ('Girls', 'Indoor Pentathlon')
    r, _ = HyTekSMAAParser().parse_row(['  15      Labbe, Sarah              SR    Messalonskee            8.41'],
                                       0, 'Girls', '55 Meter Dash', '2018', 'd', 'm', 'x Indoor')
    assert (r['grade'], r['school']) == ('SR', 'Messalonskee')


def test_record_note_between_school_and_mark_is_blanked():
    """'1 Ashley Anderson SR MDI (HS Facility record) 26.22' (EMITL 2018 meet 5B): the note is not
    part of the school; 'C. Albin SP (Meet Record) 27.6' (SMAA girls 2004) keeps its row."""
    import json, tempfile
    from backend import scraper_v2 as sv
    out = os.path.join(tempfile.mkdtemp(), 'x.json')
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'sub5_archive')
    sv._parse_one_file((os.path.join(base, '2018', 'Indoor', 'emitl_girls_meet_5b_results_1.20.18.htm'), out, 'Indoor'))
    rows = [r for e in json.load(open(out))['events'] if e['event'] == '200 Meter Dash' for r in e['results']]
    assert any(r.get('athlete') == 'Ashley Anderson' and r.get('school') == 'MDI' for r in rows)


def test_name_flip_drops_stray_period_class_marker_and_bad_byte():
    """'Antonelli, Alexis.' (2018 WMC Poland rows), 'Mulonda, Mwesa PG' (a post-graduate in a relay list)
    and 'Laakkonen, Otto \ufffd' (an undecodable byte, 2018 Phillips Exeter); an initial keeps its period."""
    from backend import scraper_v2 as sv
    n = sv.Sub5ScraperV2.normalize_athlete_name
    s = sv.Sub5ScraperV2.__new__(sv.Sub5ScraperV2)
    s.manual_fixes = {}
    assert n(s, 'Antonelli, Alexis.') == 'Alexis Antonelli'
    assert n(s, 'Mulonda, Mwesa PG') == 'Mwesa Mulonda'
    assert n(s, 'Laakkonen, Otto \ufffd') == 'Otto Laakkonen'
    assert n(s, 'Smith, J.') == 'J. Smith'


def test_mile_race_walk_is_not_the_mile_run():
    """'Girls 1 Mile Race Walk Open Division' (2025 SMAA) is a race walk, not the mile."""
    from backend.event_canon import canonical_event
    assert canonical_event('Girls 1 Mile Race Walk Open Division', 'Girls', season='Indoor') == ('Girls', '1 Mile Race Walk')
    assert canonical_event('Girls 1 Mile Run', 'Girls', season='Indoor') == ('Girls', '1 Mile Run')


def test_bare_race_walk_is_the_1600_walk_outdoors():
    """A high-school outdoor race walk printed with no distance ('Racewalk' on the 2010 SMAA recaps,
    'Race Walk' on the Greely sheets, 'RW' at Poland) is the 1600 m walk; a middle-school one (Lewiston
    MS 2011, 4:13-6:32, an 800) and an indoor one stay distance-unknown; labels with a distance, walk
    relays, and school or name strings with 'walk' in them are unchanged."""
    from backend.event_canon import canonical_event
    for lab in ('Racewalk', 'Race Walk', 'Walk', 'RW', 'Girls Racewalk', 'Girls Race Walk', 'race walk'):
        assert canonical_event(lab, 'Girls', season='Outdoor') == ('Girls', '1600 Meter Race Walk'), lab
        assert canonical_event(lab, 'Girls', season='Outdoor', level='hs') == ('Girls', '1600 Meter Race Walk'), lab
    assert canonical_event('Boys Race Walk', 'Girls', season='Outdoor') == ('Boys', '1600 Meter Race Walk')
    for lab in ('Racewalk', 'Race Walk', 'Walk', 'RW', 'Girls Racewalk'):
        assert canonical_event(lab, 'Girls', season='Outdoor', level='ms') is None, lab
        assert canonical_event(lab, 'Girls', season='Indoor') is None, lab
    for lab in ("Walker M  90'", 'Maine Race Walkers', 'Norwalk', 'Race Walk Fun', 'Sidewalk'):
        assert canonical_event(lab, 'Boys', season='Outdoor') is None, lab
    assert canonical_event('800 Meter Race Walk', 'Boys', season='Outdoor') == ('Boys', '800 Meter Race Walk')
    assert canonical_event('1600 Meter Race Walk', 'Boys', season='Outdoor') == ('Boys', '1600 Meter Race Walk')
    assert canonical_event('1 Mile Race Walk', 'Boys', season='Outdoor') == ('Boys', '1 Mile Race Walk')
    assert canonical_event('4x800 Meter Relay RACEWALK', 'Girls', season='Outdoor') == ('Girls', '4x800 Meter Race Walk Relay')
    assert canonical_event('3000 Meter Race Walk', 'Girls', season='Outdoor') == ('Girls', '3000 Meter Race Walk')


def test_yard_race_marks_are_checked_for_impossible_times():
    """2018 Triple C: a 240 Yard Dash '7.70', a 1000 Yard Run '44.90' and a 240 Yard Dash '48:01.00'
    are no race times; real yard marks and a colon-loss '2.42' 1000 yards (2:42) stay."""
    from backend import scraper_v2 as sv
    s = sv.Sub5ScraperV2.__new__(sv.Sub5ScraperV2)
    assert s.repair_mark('7.70', 'Boys 240 Yard Dash') is None
    assert s.repair_mark('44.90', 'Girls 1000 Yard Run') is None
    assert s.repair_mark('48:01.00', 'Girls 240 Yard Dash') is None
    assert s.repair_mark('37.70', 'Boys 240 Yard Dash') == '37.70'
    assert s.repair_mark('5.00', 'Girls 40 Yard Dash') == '5.00'
    assert s.repair_mark('2.42', 'Boys 1000 Yard Run') == '2:42'


def test_listing_kind_and_ledger_words():
    """A KVAC/SMAA meet at a college is a high-school meet; "So. Portland" is not Portland."""
    from backend.milesplit import kind_of
    from backend.meet_ledger import words
    assert kind_of('KVAC:Lew,Mess,Bruns,Bel, Mt A,Erk, Mt B,Cony, Mor,CH @ Bowdoin') == 'hs'
    assert kind_of('SMAA makeup @ Colby') == 'hs' and kind_of('USM Relays') == 'hs'
    assert kind_of('Bowdoin College High School Relays') == 'hs'
    assert kind_of('Smith College Winter Classic') == 'college' and kind_of('USM Invitational #1') == 'college'
    assert 'portland' not in words('so. portland-thornton-windham')
    assert 'portland' in words('SMAA:Bonny Eagle-Noble-Portland-Scarborough')


def test_not_results_verdict_on_a_sheet_full_of_marks_is_suspect():
    """The 2006 KVAC Class A championship was judged a score sheet and stayed unread for months."""
    import collections, tempfile
    import backend.meet_ledger as ml
    sheet = os.path.join(tempfile.mkdtemp(), 'x.htm')
    old = ml.source_path, ml._ctx
    ml.source_path = lambda *a: sheet
    ml._ctx = {'verify': {}, 'via_scores': {}, 'flags': collections.Counter(), 'audits': {}, 'signoff': {},
               'unparsed': {'2006/Outdoor/x': 'not-results'}, 'out_of_scope': set()}
    got = []
    try:
        for row in ('<td>1</td><td>Brunswick</td><td>103</td>', '<td>1</td><td>Kristin Slotnick</td><td>12.56</td>'):
            open(sheet, 'w').write(row * 40)
            got.append(ml.confidence('x.json', 2006, 'Outdoor', 'x', {'events': []}, 0, 0)['confidence'])
    finally:
        ml.source_path, ml._ctx = old
    assert got == ['not-results', 'suspect'], got


def test_pdf_split_relay_left_column_one_name_header():
    """Southwestern 2016 page 13: the left column heads only relays ("Team
    Relay Finals" at x=6), the right one a single 'Name' table; the page
    still splits, so the right column's pole vault is not glued to the
    left column's relay rows."""
    from backend.parser import Sub5ColumnParser as P
    page = '\n'.join([
        'Boys 4x800 Meter Relay OPEN DIVISION' + ' ' * 40 + 'Boys Pole Vault OPEN DIVISION',
        '       Team                     Relay        Finals' + ' ' * 25 + 'Name          Team          Finals',
        '   5      Deering High School  A          9:01.33   2' + ' ' * 20 + '1     S Rusak    Scarboro      15-09.00   10',
        '   6      Bonny Eagle          A          9:22.35   1' + ' ' * 20 + '2     A Dionne   Scarboro      12-06.00    8',
    ])
    out = P.split_pdf_columns(page).splitlines()
    left = [l for l in out if 'Bonny Eagle' in l]
    assert left and '12-06.00' not in left[0]
    assert any(l.strip().startswith('Boys Pole Vault') for l in out)


def test_milesplit_track_pentathlon_legs():
    """MileSplit prints each pentathlon leg as "Indoor Pentathlon: #5 Boys 1000 Meter
    Run Indoor Pentathlon" (USM Relays 2014): its own event, not rows of the event above."""
    from backend import milesplit as ms
    text = '\n'.join([
        'Boys Shot Put',
        '===================================================================',
        '    Name                    Year School                  Finals',
        '===================================================================',
        '  1 Michael Pino              SR Thornton               47-02.00',
        ' ',
        'Indoor Pentathlon: #5 Boys 1000 Meter Run Indoor Pentathlon',
        '=======================================================================',
        '    Name                    Year School                  Finals  Points',
        '=======================================================================',
        '  1 Erik Dodge                SR Erskine Academy        2:48.32     783',
        '  2 Henry Hintermeister       JR Noble                  2:57.11     693',
    ])
    out = ms.parse(text)
    events = out[0] if isinstance(out, tuple) else out['events'] if isinstance(out, dict) else out
    by = {e['event']: e for e in events}
    assert len(by['Boys Shot Put']['results']) == 1
    leg = by['Boys Indoor Pentathlon: 1000 Meter Run']
    assert leg['gender'] == 'Boys' and len(leg['results']) == 2


def test_milesplit_track_age_column():
    """A Hy-Tek "Name  Age School" sheet (WMC 1/10/2014): the age is neither part of
    the name nor a grade."""
    from backend import milesplit as ms
    text = '\n'.join([
        'Boys Shot Put SR DIVISION',
        '================================================================================',
        '    Name                     Age School                  Seed     Finals  Points',
        '================================================================================',
        '  1 Neary, Jack                  York                37-09.50   38-02.50   10   ',
        ' 13 Roy, Ben                  17 Lake Region         30-09.00   32-01.00  ',
    ])
    out = ms.parse(text)
    events = out[0] if isinstance(out, tuple) else out['events'] if isinstance(out, dict) else out
    rows = events[0]['results']
    roy = [r for r in rows if 'Roy' in r['athlete']][0]
    assert '17' not in roy['athlete'] and roy['grade'] in ('', None)
    assert roy['school'].startswith('Lake Region') and roy['result'] == '32-01.00'


def test_milesplit_track_uppercase_division_prefix():
    """SMMSAC 2013 RaceTab sheets print the division in capitals: "SR Boys Shot Put"."""
    from backend import milesplit as ms
    text = '\n'.join([
        '                       SR Boys Shot Put                       ',
        '==============================================================',
        '    Name                  Yr Team                      Mark',
        '--------------------------------------------------------------',
        '  1 Kyle Holman              Saco                  40-00.00   ',
        '',
        '                      INT Boys Shot Put                       ',
        '==============================================================',
        '    Name                  Yr Team                      Mark',
        '--------------------------------------------------------------',
        '  1 Brian Bernier            Pol                   21-04.00   ',
    ])
    out = ms.parse(text)
    events = out[0] if isinstance(out, tuple) else out['events'] if isinstance(out, dict) else out
    names = [e.get('event') or e.get('event_name') for e in events]
    assert len(events) == 2, names
    assert all('Shot Put' in n for n in names) and 'Senior' in names[0] and 'Intermediate' in names[1], names
    assert events[0]['results'][0]['result'] == '40-00.00'


def test_milesplit_track_division_prefix_with_period():
    """SMMSAC 2012 RaceTab sheets print "Jr. Girls 600 Yard Run" after "Open Boys 1000 Yard Run"."""
    from backend import milesplit as ms
    text = '\n'.join([
        '                         Open Boys 1000 Yard Run                          ',
        '==========================================================================',
        '    Name                      Yr Team                           Time   Pts',
        '==========================================================================',
        '  1 Justin Guerette            8 Cape Elizabeth Middle Sch    2:57.7     6',
        '',
        '                          Jr. Girls 600 Yard Run                          ',
        '==========================================================================',
        '    Name                      Yr Team                           Time   Pts',
        '==========================================================================',
        '  1 Abby Charles               6 Cape Elizabeth Middle Sch    2:17.4     6',
    ])
    out = ms.parse(text)
    events = out[0] if isinstance(out, tuple) else out['events'] if isinstance(out, dict) else out
    names = [e.get('event') or e.get('event_name') for e in events]
    assert len(events) == 2, names
    assert '600' in names[1] and 'Junior' in names[1] and events[1]['gender'] == 'Girls', names


def test_milesplit_track_grade_division_headers():
    """SMMSAC 2011 divides by grade ("8th Grade Boys 300 Yard Dash Finals") with per-grade team scores between events."""
    from backend import milesplit as ms
    text = '\n'.join([
        '                 Middle School Boys 1000 Yard Run Finals                  ',
        '==========================================================================',
        '    Name                      Yr Team                           Time   Pts',
        '==========================================================================',
        '  1 Gabe Mahoney               8 Falmouth Middle School      2:57.90     6',
        '',
        '                    8th Grade Boys 300 Yard Dash Finals                   ',
        '==========================================================================',
        '    Name                      Yr Team                           Time   Pts',
        '==========================================================================',
        '  1 Rodric Jones               8 Biddeford Middle School       43.10     6',
        '',
        '              8th Grade Boys Team Scores (2 Events Scored)               ',
        '==========================================================================',
        '  1 Falmouth Middle School     6',
        '',
        '                  6th Grade Girls 40 Yard Dash Semis                      ',
        '==========================================================================',
        '    Name                      Yr Team                           Time   Pts',
        '==========================================================================',
        '  1 Lucy Mahoney               6 Falmouth Middle School         5.90',
    ])
    out = ms.parse(text)
    events = out[0] if isinstance(out, tuple) else out['events'] if isinstance(out, dict) else out
    names = [e.get('event') for e in events]
    assert len(events) == 3, names
    assert names[1] == 'Boys 300 Yard Dash 8th Grade Division' and events[1]['results'][0]['result'] == '43.10', names
    assert events[2]['gender'] == 'Girls' and events[2]['results'][0]['type'] == 'Prelims', events[2]
    assert all(r.get('athlete') for e in events for r in e['results'])


def test_milesplit_racetab_division_headers_not_merged():
    """A RaceTab sheet with 'Junior Boys ...' division headers (WMC 2010): parse_race reads no such
    header and would run the section into the race before; the writer reads the sheet with parse()."""
    from backend import milesplit as M
    rule = '=' * 60
    t = '\n'.join([
        'RaceTab 3 by MileSplit        Registered to: X', '',
        '               Varsity Girls Two Mile Run Finals', rule,
        '    Name                    Yr Team               Time     Pts', rule,
        '  1 Kendra Lobley              Poland             12:09.15   10',
        '  2 Erin Morris                Falmouth           13:01.41    8', '',
        '               Junior Boys 4x200 Meter Relay Finals', rule,
        '    Team                                           Time     Pts', rule,
        '  1 Falmouth                                      1:43.27   10',
        '  2 York                                          1:43.73    8', ''])
    ev, _ = M.read_racetab_or_hytek(t)
    two = [e for e in ev if 'Two Mile' in e['event']]
    assert len(two) == 1 and len(two[0]['results']) == 2
    assert any(e['is_relay'] and len(e['results']) == 2 for e in ev)


def test_milesplit_rows_without_a_place_kept():
    """Triple C 2010 prints every prelim row, and an unscored heat, without a place: parse() read
    only rows that start with a place and dropped them. A page header never becomes a row."""
    from backend import milesplit as M
    rule = '=' * 70
    t = '\n'.join([
        '               6th Grade Boys 40 Yard Dash Prelims', rule,
        '    Name                      Yr Team                          Time H#', rule,
        "    Conner O'Donnell           6 Yarmouth Middle School          NT  1",
        '     Owen Elliot               6 St. James                     5.70  1',
        '    Josh Hill                  6 St. James                     6.90  2',
        "Licensed to SMAA            HY-TEK's Meet Manager 4.0 - 12:47 PM  12/13/2014",
        '               6th Grade Boys 40 Yard Dash Finals', rule,
        '    Name                      Yr Team                          Time   Pts', rule,
        '  1  Owen Elliot               6 St. James                     5.50     6', ''])
    ev, _ = M.parse(t)
    rows = [(r['athlete'], r['result'], r['type'], r['place']) for e in ev for r in e['results']]
    assert ('Josh Hill', '6.90', 'Prelims', None) in rows
    assert ('Owen Elliot', '5.70', 'Prelims', None) in rows
    assert ('Owen Elliot', '5.50', 'Finals', 1) in rows
    assert not any('Meet Manager' in str(a) or 'Licensed' in str(a) for a, *_ in rows)


def test_quoted_feet_inches_marks_kept_and_normalized():
    """ne-usatf-indoor-2018 prints field marks as 17' 8.75": kept, stored as 17-08.75."""
    import backend.scraper_v2 as s
    cls = [v for v in vars(s).values() if isinstance(v, type) and hasattr(v, 'repair_mark')][0]
    o = cls.__new__(cls)
    for raw, want in (("17' 8.75\"", '17-08.75'), ("5' 5\"", '5-05'), ("19'9.5\"", '19-09.5'), ("120'6\"", '120-06')):
        assert o.mark_is_valid_format(raw)
        assert o.repair_mark(raw, 'Boys Long Jump') == want


def test_hytek_race_code_3x1_names_a_3x1_mile_relay():
    from backend.event_canon import canonical_event
    assert canonical_event('Girls 4x1 Mile Relay Race 3X1', 'Girls')[1] == '3x1 Mile Relay'
    assert canonical_event('Boys 4x1 Mile Relay', 'Boys')[1] == '4x1 Mile Relay'


def test_smaa_55_yard_hurdle_qualifier_is_55_meters():
    from backend.event_canon import canonical_event
    assert canonical_event('55 Yard Hurdles qualifier Open Division', 'Boys', 'Indoor') == ('Boys', '55 Meter Hurdles')
    assert canonical_event('55 Yard Hurdles', 'Boys', 'Indoor') == ('Boys', '55 Meter Hurdles')
    # (SMAA middle-school championships 2008-09 run 65 m hurdles in three age heats)
    assert canonical_event('65 Meter Hurdles SENIOR', 'Boys', 'Outdoor', level='ms') == ('Boys', '65 Meter Hurdles')
    assert canonical_event('65-69 Weight Throw', 'Boys', 'Indoor') is None
    assert canonical_event('2.65 Mile Run CC', 'Boys', 'XC') == ('Boys', '2.65 Mile Cross Country')
    assert canonical_event('45 Yard Hurdles', 'Girls', 'Indoor') == ('Girls', '45 Yard Hurdles')


def test_milesplit_track_bib_header_and_grade_left_of_header():
    # 2019 New England Indoor (MileSplit 335645): the table header starts "Comp#", and the grade sits one
    # character left of its "Year" header; records lines come between the event and the header
    from backend import milesplit as ms
    text = '\n'.join([
        'Event 21  Girls High Jump',
        '=' * 74,
        '   N.E. Best: *    6-00  2/18/2019   Nyagoa Bayak, Westbrook, ME          ',
        '    Comp#  Name                Year School                  Finals           ',
        '=' * 74,
        'Finals                                                                    ',
        '  1 #  656 Nyagoa Bayak       SR Westbrook HS ME        5-09.00      1.75m',
        '  3 #  616 Tianna St. Louis   11 Tolland HS - CT        5-05.00      1.65m',
        '',
        'Event 9  Boys 1 Mile Run',
        '=' * 74,
        '    Comp#  Name                Year School                  Finals  H#',
        '=' * 74,
        ' 10 #  872 Alec Troxell       SR Deering- ME            4:22.36   2',
    ])
    events, _ = ms.parse(text)
    rows = {(e['event'], r['athlete'], r['grade'], r['school'], r['result']) for e in events for r in e['results']}
    assert ('Girls High Jump', 'Nyagoa Bayak', 'SR', 'Westbrook HS ME', '5-09.00') in rows
    assert ('Girls High Jump', 'Tianna St. Louis', '11', 'Tolland HS - CT', '5-05.00') in rows
    assert ('Boys 1 Mile Run', 'Alec Troxell', 'SR', 'Deering- ME', '4:22.36') in rows
    assert not any(e['is_relay'] for e in events)


def test_milesplit_track_pl_bib_header_glued_team_and_mixed_relay():
    # KVAC 2021 @ Brunswick: headers start "Pl  Bib"; KVAC 2021 @ Leavitt: a row with no grade runs its team
    # into the name column; Kennebunk 2024: a 'Mixed 4x400' relay and its 'Mixed Team Scores' block
    from backend import milesplit as ms
    text = '\n'.join([
        'Girls 4x800 Meter Relay',
        '=' * 90,
        'Pl           Team                                                      Mark      Pace      Score',
        '=' * 90,
        '1            Eagles A                                                  11:06.28  5',
        '',
        'Girls 100 Meter Hurdles',
        '=' * 90,
        'Pl     Bib   Name                   Yr   Team                          Mark      Score',
        '=' * 90,
        '1            Ophelia Ladner         11   Brunswick                     17.01     5',
        '',
        'Girls 100 Meter Dash',
        '=' * 90,
        '       Name                        Yr    Team                               Mark',
        '=' * 90,
        '3      Sarah Gray Eagles                15.58',
        '4      Tameeka Blauvelt            FR    Mt Blue                            14.84',
        '',
        'Mixed 4x400 Meter Relay  ',
        'Finals',
        '=' * 90,
        '      NAME                          YR   TEAM                               MARK           H#',
        '=' * 90,
        '1                                        York High School                   4:00.37        2     ',
        '',
        'Mixed Team Scores',
        '      TEAM                               SCORE',
        '=' * 50,
        '1     York High School                   8',
    ])
    events, _ = ms.parse(text)
    ev = {e['event']: e for e in events}
    assert ev['Girls 4x800 Meter Relay']['is_relay'] and ev['Girls 4x800 Meter Relay']['results'][0]['school'] == 'Eagles A'
    assert not ev['Girls 100 Meter Hurdles']['is_relay']
    assert ev['Girls 100 Meter Hurdles']['results'][0]['athlete'] == 'Ophelia Ladner'
    rows = {(r['athlete'], r['school'], r['result']) for r in ev['Girls 100 Meter Dash']['results']}
    assert ('Sarah Gray', 'Eagles', '15.58') in rows and ('Tameeka Blauvelt', 'Mt Blue', '14.84') in rows
    mx = ev['Mixed 4x400 Meter Relay']
    assert mx['gender'] == 'Mixed' and mx['is_relay'] and [r['school'] for r in mx['results']] == ['York High School']


def test_milesplit_ms_own_header_without_year_column():
    # 2025 Lewiston-Edward Little javelin meet: MileSplit's own sheet heads the table "NAME  TEAM  MARK" (no YR)
    from backend import milesplit as ms
    text = '\n'.join([
        'Event 31  Girls Javelin Throw',
        'Finals',
        '=' * 100,
        '    NAME                         TEAM                     MARK          ',
        '=' * 100,
        'Finals',
        '  1 Kayliana Madore              Edward Littl             80-09   10   ',
    ])
    events, _ = ms.parse(text)
    assert [(r['athlete'], r['school'], r['result']) for e in events for r in e['results']] == [('Kayliana Madore', 'Edward Littl', '80-09')]


def test_milesplit_spreadsheet_tables_and_one_cell_per_line():
    # MAISAD 2021-22, CCC 2024: results typed into a spreadsheet, shown as a table (an empty row-number column,
    # '1)' places, "Girls' 80 meter hurdles", rows run together in one or two cells, rows without a place);
    # MAISAD 2021 Kents Hill-Hyde: the sheet pasted one cell per line
    from backend import milesplit as ms
    assert ms.tab_row('\t1\tNaomi McGadney\tKents Hill\t13.7') == '1\tNaomi McGadney\tKents Hill\t13.7'
    assert ms.tab_row('1)\tElena Owen\tHarrison MS\t14.74\t1\t8') == '1\tElena Owen\tHarrison MS\t14.74\t1\t8'
    assert ms.tab_row("\tGirls' 80 meter hurdles\t\t\t\t") == 'Girls 80 meter hurdles'
    assert ms.tab_row('1 Amanda Morgan\tHyde 27-05') == '1\tAmanda Morgan\tHyde\t27-05'
    assert ms.tab_row('2 Elizabeth Madden Hebron 57-07') == '2\tElizabeth Madden\tHebron\t57-07'
    # first and last name in two cells (WMC and SMAA duals 2012-13), the first sometimes blank
    assert ms.tab_row('1\tKate\tHall\tLake Region\t14-3.50') == '1\tKate Hall\tLake Region\t14-3.50'
    assert ms.tab_row('1\t\tMartin\tYork\t15.9') == '1\tMartin\tYork\t15.9'
    assert ms.tab_row('9\tEva\tNiedermeyer\tCheverus\t\t30.90') == '9\tEva Niedermeyer\tCheverus\t30.90'
    text = 'x\n' + '\n'.join(ms.tab_row(l) for l in [
        'Girls 100 Meter Dash', '1\tAlanna Bachelder KH\t15.84', '2\tMaja Mulley\tHeb\t16.94',
        'Boys 800 Meter Run', 'Brayden Cole\tHyde\t2:35.34', 'Forest Pelletier Heb\t3:01.04',
        'Girls 4x100 Meter Relay', '1\tMcGadney, Williams, Bachelder, Jenkins\tKH\t56.64'])
    events, _ = ms.parse_tab(text)
    rows = {(e['event'], r.get('place'), r.get('athlete'), r['school'], r['result']) for e in events for r in e['results']}
    assert ('Girls 100 Meter Dash', 1, 'Alanna Bachelder', 'KH', '15.84') in rows
    assert ('Boys 800 Meter Run', None, 'Brayden Cole', 'Hyde', '2:35.34') in rows
    assert ('Boys 800 Meter Run', None, 'Forest Pelletier', 'Heb', '3:01.04') in rows
    assert ('Girls 4x100 Meter Relay', 1, None, 'KH', '56.64') in rows
    cells = ms.cells_to_tab('Girls 100M Dash\n1\nAshley Baez\nHyde\n13.74\n2\nNaomi McGadney\nKH\n13.94\n\n'
                            'Girls 4x100M Relay\n1\nMcGadney, Williams, Bachelder, Jenkins\nKH\n55.74')
    assert cells.split('\n') == ['Girls 100M Dash', '1\tAshley Baez\tHyde\t13.74', '2\tNaomi McGadney\tKH\t13.94',
                                 'Girls 4x100M Relay', '1\tKH\t55.74']


def test_milesplit_race_posted_twice_with_times_rounded_differently():
    """A meet's second posting repeats a race with times 0.01 off (2026 So. Portland MS: 16.95 / 16.94):
    those rows are the same marks. A runner whose time is 0.01 off in a race that is NOT a repeat
    (a final after the prelims) keeps it."""
    from backend.milesplit import drop_reposted
    first = [dict(event='Girls 100 meter Dash 7th grade', results=[
        dict(place=1, athlete='Janet Yuma', result='16.95'), dict(place=2, athlete='Ella Doan', result='17.40')])]
    again = [dict(event='Girls 100 Meter Dash 7th grade', results=[
        dict(place=1, athlete='Janet Yuma', result='16.94'), dict(place=2, athlete='Ella Doan', result='17.39')])]
    assert drop_reposted(first, again) == []
    final = [dict(event='Girls 100 meter Dash 7th grade', results=[
        dict(place=1, athlete='Janet Yuma', result='16.96'), dict(place=2, athlete='Mia Ross', result='17.10'),
        dict(place=3, athlete='Ava Lee', result='17.20')])]
    assert [len(ev['results']) for ev in drop_reposted(first, final)] == [3]
    exact = [dict(event='Girls 100 meter Dash 7th grade', results=[dict(place=2, athlete='Ella Doan', result='17.40')])]
    assert drop_reposted(first, exact) == []
    prelim = [dict(event='Boys 100', results=[dict(place=i, athlete='Runner %s' % 'ABCDEFGH'[i - 1], result='11.%d' % (10 + i)) for i in range(1, 9)])]
    final8 = [dict(event='Boys 100', results=[dict(place=9 - i, athlete='Runner %s' % 'ABCDEFGH'[i - 1], result='11.%d' % (11 + i)) for i in range(1, 9)])]
    assert len(drop_reposted(prelim, final8)[0]['results']) == 8
    same_places = [dict(event='Boys 100', results=[dict(r, result='11.%d' % (11 + r['place']), type='Finals') for r in prelim[0]['results']])]
    for r in prelim[0]['results']: r['type'] = 'Prelims'
    assert len(drop_reposted(prelim, same_places)[0]['results']) == 8   # KVAC 2014: finals in prelim order, 0.01 faster


def test_milesplit_high_jump_miss_note_after_name():
    """CCC opener 2024 types the jump-off note after the name: "Elena Owen (1 miss at 4-4)"."""
    from backend.milesplit import MISSES, drop_nickname
    assert [drop_nickname(MISSES.sub('', a).strip()) for a in
            ["Elena Owen (1 miss at 4-4)", "Justin Williams(1 miss at 3'10)", "Lydia Tanguay ( no misses)"]] == \
        ['Elena Owen', 'Justin Williams', 'Lydia Tanguay']


def test_store_drops_tags_after_names():
    """Sheets print a co-op or school tag after the name (KVAC: "Miles Fleming (H)", "Nolan Circo (H";
    Hampden "(U)"; 2019 KVAC 'Attieri (Osorio), Yabeth') and a '"' for the apostrophe. A nickname
    between the names ("Hung (Brian) Dang") stays: the athlete catalog joins Hung and Brian through it."""
    from backend.scraper_v2 import strip_nickname
    assert [strip_nickname(n) for n in ['Miles Fleming (H)', 'Nolan Circo (H', 'Brianna Leneski (U)',
            'Colin Harrington(U)', 'Colin Harrington - U', 'Attieri (Osorio), Yabeth', 'Jennifer L"Hommedieu', "D'Angelo O'Brien",
            'Hung (Brian) Dang', "James 'jeb' Boksanski", 'Brunswick/Hyde (B) Relay',
            '(Cody) Kaitlyn Smithner', '( Ace) Mariah Santos', '(tie) Gibbons', '(T)']] == \
        ['Miles Fleming', 'Nolan Circo', 'Brianna Leneski', 'Colin Harrington', 'Colin Harrington', 'Attieri, Yabeth',
         "Jennifer L'Hommedieu", "D'Angelo O'Brien", 'Hung (Brian) Dang', "James 'jeb' Boksanski",
         'Brunswick/Hyde (B) Relay', 'Kaitlyn Smithner', 'Mariah Santos', '(tie) Gibbons', '(T)']


SEMIS_TXT = """Event 3  Girls 60 Yard Hurdles
===================================================================
    Name                    Year School                 Prelims  H#
===================================================================
Preliminaries
  1 MacKenzie Rawcliffe          Hampden                   9.26Q  1 
  2 Danielle Lainez              Brewer                    9.28Q  2 
 
Event 3  Girls 60 Yard Hurdles
===================================================================
    Name                    Year School                   Semis  H#
===================================================================
Semi-Finals
  1 MacKenzie Rawcliffe          Hampden                   9.23Q  1 
  2 Danielle Lainez              Brewer                    9.32Q  2 
 
Event 3  Girls 60 Yard Hurdles
=======================================================================
    Name                    Year School                  Finals  Points
=======================================================================
Finals
  1 Danielle Lainez              Brewer                    8.91    10  
  2 MacKenzie Rawcliffe       09 Hampden                   9.10     8
"""


def test_semifinal_round_on_its_own():
    """A semi-final section on its own ('Semis  H#', 2003 Eastern Maine, Dartmouth Relays) was dropped whole."""
    res = Sub5ColumnParser('easterns03.htm', text=SEMIS_TXT).parse()
    marks = sorted(r['result'] for e in res['events'] for r in e['results'] if r['athlete'] == 'Danielle Lainez')
    assert marks == ['8.91', '9.28', '9.32'], marks


def test_milesplit_held_event_needs_one_file_near_the_date():
    """An event is 'already held' only when ONE file dated within days of the meet holds half its marks:
    counted over every file of the season, a jumper's usual height at other meets made whole events
    'held' (2024 SMAA week 3 lost 96 rows to winners-only sheets)."""
    from backend import milesplit_bulk as mb
    ev = lambda n: dict(event='High Jump', gender='Girls', results=[dict(athlete=f'Ann {c}ay', school='X', result='5-00') for c in 'BCDEFG'[:n]])
    keys = lambda d: mb._mark_keys(dict(events=[d]))
    e = ev(4); ks = sorted(keys(e))
    import datetime as dt
    held = {k: {f'other{i}'} for i, k in enumerate(ks)}   # each mark in a different meet
    mb._SEASON_MARKS[(1999, 'Outdoor')] = (held, {f'other{i}': dt.date(1999, 5, 1) for i in range(4)})
    assert mb.track_event_homes(dict(date='1999-05-01', events=[e]), 1999, 'Outdoor') == [None]
    held = {k: {'same'} for k in ks[:2]}
    mb._SEASON_MARKS[(1999, 'Outdoor')] = (held, {'same': dt.date(1999, 5, 1)})   # a field event: same day
    assert mb.track_event_homes(dict(date='1999-05-01', events=[e]), 1999, 'Outdoor') == ['same']
    mb._SEASON_MARKS[(1999, 'Outdoor')] = (held, {'same': dt.date(1999, 5, 20)})   # weeks away: another meet
    assert mb.track_event_homes(dict(date='1999-05-01', events=[e]), 1999, 'Outdoor') == [None]
    mb._SEASON_MARKS.pop((1999, 'Outdoor'))



def test_heading_grade_fills_only_from_one_named_grade():
    """A middle-school race split by grade names it in the heading; a range or 'and under' names none."""
    from backend.scraper_v2 import heading_grade
    assert [heading_grade(e) for e in ['100 Meter Dash 7th grade', '6th 100 Meter', 'Grade 8 Shot Put', '7th Grade Boys 4x100',
            '100 Meter Dash 5th/6th grade', '7th & 8th Long Jump', '6th and under 400', '100 Meter Dash', 'Open 800',
            '100 Meter Dash 6th-8th', '1600 Meter Run 7th to 8th']] == \
        ['7', '6', '8', '7', None, None, None, None, None, None, None]

TIE_TXT = """Event 22  Girls Discus Throw
================================================================
    Name                    Year School                  Finals 
================================================================
  1 Nevells, Audria              Bucksport               60-01  
  2 Dean, Paisley                Reeds Brooks             54-07   50-02
  3 Fitch, Joanna                Mattanawcook            J54-07   44-07
  4 Shearer, Anna                Reeds Brooks             41-06   38-02
  5 Biter, Ellie                 Reeds Brooks            J41-06   f
  6 Baker, Aubrey                Reeds Brooks             30-02  
 
Event 38  Boys Pole Vault
================================================================================
    Name                    Year School                  Seed     Finals  Points
================================================================================
  1 Paradis, Chris            JR Cony                10-00.00   11-00.00   10   
  2 Labonte, Christian        SR Lewiston            11-00.00  J11-00.00    8   
  3 Binette, Brandon          SO Edward Little       11-00.00   10-00.00    6   
"""


def test_judged_tie_takes_the_tied_mark_not_the_tie_break_throw():
    """A judged tie prints the tie-break throw after the tied mark (Brewer CS 2026, Hampden MS 2018);
    a Seed/Finals sheet with its J on the Finals mark keeps the Finals mark."""
    res = Sub5ColumnParser('Brewer-CS-results.htm', text=TIE_TXT).parse()
    got = {r['athlete']: r['result'] for e in res['events'] for r in e['results']}
    assert [got[n] for n in ['Nevells, Audria', 'Dean, Paisley', 'Fitch, Joanna', 'Shearer, Anna', 'Biter, Ellie', 'Baker, Aubrey']] == \
        ['60-01', '54-07', '54-07', '41-06', '41-06', '30-02'], got
    assert [got[n] for n in ['Paradis, Chris', 'Labonte, Christian', 'Binette, Brandon']] == ['11-00.00', '11-00.00', '10-00.00'], got


BARE_TIE_TXT = """Boys Shot Put
================================================================
    Name                    Year School                  Finals
================================================================
  1 Reed, Adam                SR Ellsworth             44-06.00
  2 Micah Hallett             SO Mount Desert          39-10.50   39-7
  3 Alexey Prokopov           SR George Stevens        39-10.50   39-3
  4 Poe, Carl                 SO Sumner                38-01.00

Boys Long Jump
================================================================
    Name                    Year School                    Seed     Finals
================================================================
  1 Hale, Evan                SR Ellsworth             19-10.50   19-7
"""


def test_tie_break_throw_without_a_j_is_not_the_mark():
    """Hancock County 2016 prints the second-best throw of a tie with no J; under Seed/Finals the second mark is the result."""
    res = Sub5ColumnParser('Boys-Hancock-County-Meet-5-20-16.htm', text=BARE_TIE_TXT).parse()
    got = {r['athlete']: r['result'] for e in res['events'] for r in e['results']}
    assert list(got.values()) == ['44-06.00', '39-10.50', '39-10.50', '38-01.00', '19-7'], got


def test_relay_alternates_are_not_legs():
    """Legs 5-8 of a relay entry are alternates; more than 8 is two entries glued (left alone)."""
    from backend.scraper_v2 import running_legs
    eight = ['A a', 'B b', 'C c', 'D d', 'E e', 'F f', 'G g', 'H h']
    assert running_legs(eight) == eight[:4]
    assert running_legs(eight[:6]) == eight[:4]
    assert running_legs(eight[:4]) == eight[:4]
    assert running_legs(eight + eight) == eight + eight


def test_middle_school_team_names():
    """High-school grades on a middle-school runner are the sheet's; combined 7-12 schools keep theirs."""
    from backend.scraper_v2 import is_middle_school
    assert [is_middle_school(t) for t in ['Gardiner Regional Middle School', 'Waterville JH', 'Waterville Junior High School',
            'Maranacook Community Middle School', 'Katahdin Middle/High School', 'Gardiner Area High School', 'Messalonskee High School']] == \
        [True, True, True, True, False, False, False]


def test_hyphen_with_one_space_joins_the_name():
    """'Crossman- King' and 'Alan -Michael' are one hyphenated name; ' - A' stays a squad letter."""
    from backend.scraper_v2 import Sub5ScraperV2
    s = Sub5ScraperV2(progress_callback=lambda *a, **k: None)
    assert s.normalize_athlete_name('Lorelei Crossman- King') == 'Lorelei Crossman-King'
    assert s.normalize_athlete_name('Alan -Michael Fogg') == 'Alan-Michael Fogg'
    assert s.normalize_athlete_name('Wilcox - A, Jessie') == s.normalize_athlete_name('Wilcox, Jessie')


def test_whole_inch_field_mark_is_read():
    """A throw printed in whole inches has no ':' or '.' ("106-01"); the 2019 Wiscasset Results.pdf lost 46 throws.
    A school wide enough to touch the mark ("Spruce Mountain 86-06") still splits off."""
    from backend.parsers.hytek import HyTekSMAAParser
    r, _ = HyTekSMAAParser().parse_row(['   1   Curtis, Nate          RICH              106-01   10'], 0, 'Boys',
                                       'Discus Throw', '2019', 'd', 'm', 'x Outdoor')
    assert (r['athlete_name'], r['school'], r['mark']) == ('Curtis, Nate', 'RICH', '106-01')
    r, _ = HyTekSMAAParser().parse_row(['   4   Phillips, Camden      Spruce Mountain 86-06      4'], 0, 'Boys',
                                       'Discus Throw', '2019', 'd', 'm', 'x Outdoor')
    assert (r['athlete_name'], r['school'], r['mark']) == ('Phillips, Camden', 'Spruce Mountain', '86-06')


def test_backtick_in_a_name_is_dropped():
    from backend.scraper_v2 import Sub5ScraperV2
    s = Sub5ScraperV2(progress_callback=lambda *a, **k: None)
    assert s.normalize_athlete_name('Fred Beem`') == 'Fred Beem'
    assert s.normalize_athlete_name('Jordan`` McLeod') == 'Jordan McLeod'


def test_suffix_between_names_goes_last():
    """'Thomas Jr. Panciera' (Old Town MS 2026) is the runner printed 'Panciera, Thomas Jr.' elsewhere."""
    from backend.scraper_v2 import Sub5ScraperV2
    s = Sub5ScraperV2(progress_callback=lambda *a, **k: None)
    assert s.normalize_athlete_name('Thomas Jr. Panciera') == s.normalize_athlete_name('Panciera, Thomas Jr.')
    assert s.normalize_athlete_name('Anthony Jr Myatt') == s.normalize_athlete_name('Myatt, Anthony Jr')
    assert s.normalize_athlete_name('Mary Ann Smith') == 'Mary Ann Smith'


def test_field_mark_under_two_feet_is_no_mark():
    """'00-00' high jumps (MAISAD 2022) and a 0-5 vault (SMAA 2026) are not marks; 5-0 is."""
    from backend.scraper_v2 import Sub5ScraperV2
    s = Sub5ScraperV2(progress_callback=lambda *a, **k: None)
    assert s.repair_mark('00-00', 'Boys High Jump') is None
    assert s.repair_mark('0-5', 'Girls Pole Vault') is None
    assert s.repair_mark('5-0', 'Girls Pole Vault') == '5-0'
    assert s.repair_mark('10-03', 'Girls Javelin') == '10-03'
    assert s.repair_mark('1-03', 'Boys Javelin') is None and s.repair_mark('2-06.50', 'Girls Triple Jump') is None
    assert s.repair_mark('2-10.00', 'Boys Shot Put') == '2-10.00' and s.repair_mark('6-02', 'Girls Triple Jump') == '6-02'
    # a bare number under one is no mark; 1.50 may be metric; multi-event marks are metric and stay
    assert s.repair_mark('0.50', 'Boys Discus') is None and s.repair_mark('0.25', 'Girls Javelin') is None
    assert s.repair_mark('1.50', 'Boys High Jump') == '1.50'
    assert s.repair_mark('0.95', 'Girls Indoor Pentathlon: High Jump') == '0.95'



def test_recase_names_printed_all_lower_or_capitals():
    from backend.athlete_catalog import recase, bad_case
    assert recase('caitlin Jenkins') == 'Caitlin Jenkins'
    assert recase('MIKHAIL EL BADRY') == 'Mikhail El Badry'
    assert recase("O'NEIL SMITH") == "O'Neil Smith"
    for n in ('DJ Smith', 'McKay Thibodeau', 'Juan de la Cruz', 'Thomas Panciera III'):
        assert not bad_case(n) and recase(n) == n


def test_relay_legs_printed_lower_are_recased_one_by_one():
    """Leonard MS 2022: 'Sophie Neville, Clara White, carmen Doe, Avery Moeykens' (her own rows read Carmen Doe)."""
    from backend.athlete_catalog import recase_legs
    known = {'carmen Doe': 'Carmen Doe', 'gabe LEACH': 'Gabe Leach'}.get
    assert (recase_legs('Sophie Neville, Clara White, carmen Doe, Avery Moeykens', known)
            == 'Sophie Neville, Clara White, Carmen Doe, Avery Moeykens')
    assert recase_legs('Ann Lee, ben smith', known) == 'Ann Lee, ben smith'  # catalog does not know him
    assert recase_legs('Shurtleff, miranda', known) == 'Shurtleff, miranda'  # surname-first: left as printed


def test_labeled_table_relay_legs_and_blank_legs_cell():
    """Telstar 2016 Place|Athlete|Team|Event sheets: the athlete cell of a relay holds its legs (alternate in
    parentheses dropped); a relay with a blank legs cell was skipped; one 'Last, First' name is not a leg list."""
    from backend.parsers.htmltable import HtmlTableParser
    row = '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>'
    html = ('<html><body><table>' + row.format('Place', 'Athlete', 'Team', 'Event', 'Min/Ft', 'Sec/Inchs')
            + row.format('1', 'A. Lee, N. Fox, K. Day, J.Cole (alt. B. Ray)', 'Win', '400 Relay', '', '48.7')
            + row.format('2', '', 'Dir', '400 Relay', '', '50.6')
            + row.format('3', 'Ames, Ben', 'Tel', '400 Relay', '', '52.1')
            + '</table></body></html>')
    ev = next(e for e in HtmlTableParser().parse(html, '', 'Outdoor')['events'] if e['is_relay'])
    got = [(r['school'], r['athletes']) for r in ev['results']]
    assert got == [('Win', ['A. Lee', 'N. Fox', 'K. Day', 'J. Cole']), ('Dir', []), ('Tel', [])], got


def test_mojibake_names_are_decoded():
    """UTF-8 read as cp1252: 'Ta\u00e2\u20ac\u2122Laja Dunn' (Loranger 2025), 'Johan\u00c3\u00a9 Slate', 'Sylvester\u00c2\u00a0Larsen' (XC 2026)."""
    from backend.scraper_v2 import Sub5ScraperV2
    s = Sub5ScraperV2(progress_callback=lambda *a, **k: None)
    assert s.normalize_athlete_name('Ta\u00e2\u20ac\u2122Laja Dunn') == "Ta'Laja Dunn"
    assert s.normalize_athlete_name('Johan\u00c3\u00a9 Slate') == 'Johan\u00e9 Slate'
    assert s.normalize_athlete_name('Sylvester\u00c2\u00a0Larsen') == 'Sylvester Larsen'
    assert s.normalize_athlete_name('Jos\u00e9 Dur\u00e1n') == 'Jos\u00e9 Dur\u00e1n'


def test_walk_and_hurdle_relays_are_not_the_flat_relay():
    """Walked and hurdled relays had merged with the flat ones, and a 2-2-4-8 medley with the distance medley."""
    from backend.event_canon import canonical_event
    assert canonical_event('Girls 4x800 Meter Relay RACEWALK', 'Girls') == ('Girls', '4x800 Meter Race Walk Relay')
    assert canonical_event('3x300 Meter Relay 900 M HURDLE', 'Girls') == ('Girls', '3x300 Meter Hurdle Relay')
    assert canonical_event('Distance Medley MDR-2-2-4-8', 'Boys') == ('Boys', '1600 Meter Sprint Medley Relay')
    assert canonical_event('Distance Medley 8M-4F-12M-16', 'Mixed') == ('Mixed', 'Distance Medley Relay')
    for n in ('4x800 Meter Race Walk Relay', '3x300 Meter Hurdle Relay', '1600 Meter Sprint Medley Relay', '4x400 Meter Relay'):
        assert canonical_event(n, 'Boys') == ('Boys', n)


def test_relay_with_glued_meter_unit():
    """Leavitt 2008 '4x100m Relay', UNH 2021 "#22 Women's 4 x 100m Relay": every such relay had been dropped."""
    from backend.event_canon import canonical_event
    assert canonical_event('4x100m Relay', 'Girls') == ('Girls', '4x100 Meter Relay')
    assert canonical_event('4X800M Relay', 'Boys') == ('Boys', '4x800 Meter Relay')
    assert canonical_event("#22 Women's 4 x 100m Relay", 'Girls') == ('Girls', '4x100 Meter Relay')
    assert canonical_event('Girls JR 4x140y Relay', 'Girls') == ('Girls', '4x140 Yard Relay')


def test_hog_relay_is_not_the_4x100():
    """2015 Downeaster: the throwers' 'Hog relay' (52-66 s) had merged into the boys 4x100."""
    from backend.event_canon import canonical_event
    assert canonical_event('Boys 4x100 Meter Relay Hog relay', 'Boys') is None
    assert canonical_event('Boys 4x100 Meter Relay', 'Boys') == ('Boys', '4x100 Meter Relay')


# Seed/Finals sheet with a finals mark printed bare (10.5 in): it is the mark, not the seed
BARE_FINALS = """\
Event 27  Girls Long Jump
================================================================================
    Name                    Year School                  Seed     Finals  Points
================================================================================
  1 Grace Day                    John Bapst          14-07.00   15-00.00   10   
  2 Vanessa Annan                John Bapst          11-06.75   13-04.00    8   
 14 Kira Swimm                   Dexter              10-02.50      10.50  
"""


def test_bare_finals_mark_is_not_replaced_by_seed():
    res = Sub5ColumnParser('Results-girls-5.13.16.htm', text=BARE_FINALS).parse()
    rows = res['events'][0]['results']
    assert [r['result'] for r in rows[:2]] == ['15-00.00', '13-04.00']
    assert all(r['result'] != '10-02.50' for r in rows), rows


VERTICAL_BARE = """\
Girls Pole Vault OPEN DIVISION
=========================================================================
    Name                    Year School                  Seed     Finals
=========================================================================
  1    14 Reinfelder, Paige      Yarmouth             7-00.00    7-06.00
  2   190 Desjardins, Holly      PRHS                 5-00.00       5.00
 --   183 Dubois, Hope           PRHS                 5-00.00         NH
"""


def test_vertical_bare_finals_is_feet():
    res = Sub5ColumnParser('ResultsWMC1.htm', text=VERTICAL_BARE).parse()
    rows = res['events'][0]['results']
    assert [r['result'] for r in rows[:2]] == ['7-06.00', '5-00.00'], rows


def test_milesplit_varsity_score_table_and_year_beside_the_school():
    """Sacopee Valley 2018: 'Varsity Girls Team Scores' was read as three more javelin throws, and the class year
    stayed on the school's name where the columns touch."""
    from backend import milesplit as M
    ev, rk = M.parse("""
                   Varsity Girls Javelin Throw
=================================================================
    Name                  Yr Team                      Mark   Pts
-----------------------------------------------------------------
  1 Sam DeSouza           12 Lake Region High Sch   102-09      5

          Varsity Girls Team Scores (16 Events Scored)
==========================================================================
    Team                        Pts    Spr  Dst  Hrd  Rel  Thr  Jmp  Oth
--------------------------------------------------------------------------
  1 Lake Region High School     99     23   10   13    5   21   22    5
""")
    assert [(r['athlete'], r['result']) for e in ev for r in e['results']] == [('Sam DeSouza', '102-09')]
    assert rk == [{'gender': 'Girls', 'teams': [{'rank': 1, 'team': 'Lake Region High School', 'score': 99}]}]
    ev, _ = M.parse_race("""RaceTab by MileSplit
                       Open Boys 100 Meter Dash
=======================================================================
    Name                  Yr Team                      Time  Wind   Pts
-----------------------------------------------------------------------
  1 Bailey Desjardins     12 Sacopee Valley High     11.60    NWI     5
  2 Aidan Foley              Sacopee Valley High     11.70    NWI     3
""")
    assert [(r['school'], r['grade'], r['result']) for r in ev[0]['results']] == [
        ('Sacopee Valley High', '12', '11.60'), ('Sacopee Valley High', '', '11.70')]


def test_milesplit_two_spaces_inside_a_school_name():
    """Gorham freshman meet 2019 prints 'South  Portland': its runners were filed under Portland."""
    from backend import milesplit as M
    ev, _ = M.read_racetab_or_hytek("""RaceTab by MileSplit
                            Boys 100 Meter Dash
=======================================================================
    Name                  Yr Team                      Time  Wind   Pts
-----------------------------------------------------------------------
  1 Alexander Kellough       South  Portland         12.70    NWI     5
  2 Sam South                Portland                12.90    NWI     3
""")
    assert [(r['athlete'], r['school'], r['result']) for r in ev[0]['results']] == [
        ('Alexander Kellough', 'South Portland', '12.70'), ('Sam South', 'Portland', '12.90')]


def test_paragraph_relays_with_legs_or_exhibition():
    """Hampden 17 April 2004 lists each relay's runners in place of a squad letter: 19 relays went unread; Oxford Hills
    19 May 2011's 'B' teams print an x before the time: 8 more."""
    from backend.parsers.newsprint import ParagraphNewsParser
    d = ParagraphNewsParser().parse("""<pre>
Boys 4x100 Meter Relay
 1, HAMPDEN ACADEMY (Jeremy Tyler , Chris Standley , Chris Hawkins , Brad Simms
 ), 50.50. 2, Caribou High School (Shane Jones , Corey Vincent , Ethan Willey ,
 Matt Wong ), 52.80.
Girls 4x100 Meter Relay
 1, Brunswick 2011 Spring 'A' 52.15. 2, Mt. Ararat High School 'A' 53.55. 3,
 Mt. Ararat High School 'B' x57.81. --, Brunswick 2011 Spring 'B' X58.65.
</pre>""", 'x.htm', 'Outdoor')
    a, b = d['events']
    assert [(r['school'], r['result'], len(r['athletes'])) for r in a['results']] == [
        ('HAMPDEN ACADEMY', '50.50', 4), ('Caribou High School', '52.80', 4)]
    assert a['results'][1]['athletes'][3] == 'Matt Wong'
    assert [(r['school'], r['result'], r.get('exhibition')) for r in b['results']] == [
        ('Brunswick 2011 Spring', '52.15', None), ('Mt. Ararat High School', '53.55', None),
        ('Mt. Ararat High School', '57.81', True), ('Brunswick 2011 Spring', '58.65', True)]


def test_milesplit_plain_meet_manager_print():
    """MVC 2003: no 'Event n' and no rulers; the whole championship went unread."""
    from backend import milesplit as M
    ev, _ = M.read_racetab_or_hytek("""University of Southern Maine                     's MEET MANAGER  6:50 PM  5/31/03  Page 1
                                              Results
Boys 100 Meter Dash
     Name                         School                      Prelims          H#
Preliminaries
   1 Cayer, Dylan                 Mt. Valley High School        11.95 q         2
Boys 100 Meter Dash
     Name                         School                       Finals               Points
Finals
   1 Gallant, Brent               Mt. Valley High School        11.39                 10
Boys 800 Meter Run
     Name                         School                       Finals               Points
   4 Clark, Troy                  Lisbon High School          2:09.80                  4
   5 Burke, Joshua                Mt. Valley High School     J2:09.80                  2
(Boys 800 Meter Run)
     Name                         School                       Finals               Points
   8 Talmage, Taylor              Mt. Abram                   2:14.58
 --- Lincoln, Corey               Wiscasset High School            DQ
Boys 4x100 Meter Relay
     Team                         Relay                        Finals          H#   Points
   1 Mt. Valley High School       A                             46.31           2     10
      1) Westleigh, Eric   2) Blais, Jon        3) Cayer, Dylan      4) Gallant, Brent
""")
    rl = ev.pop()
    assert (rl['event'], rl['is_relay'], rl['results'][0]['school'], rl['results'][0]['result'], len(rl['results'][0]['athletes'])) == (
        'Boys 4x100 Meter Relay', True, 'Mt. Valley High School A', '46.31', 4)   # the squad letter goes when the file is written
    dq = ev[-1]['results'].pop()
    assert (dq['athlete'], dq['place'], dq['result']) == ('Lincoln, Corey', None, 'DQ')
    assert [(e['event'], r['athlete'], r['school'], r['result'], r['type']) for e in ev for r in e['results']] == [
        ('Boys 100 Meter Dash', 'Cayer, Dylan', 'Mt. Valley High School', '11.95', 'Prelims'),
        ('Boys 100 Meter Dash', 'Gallant, Brent', 'Mt. Valley High School', '11.39', 'Finals'),
        ('Boys 800 Meter Run', 'Clark, Troy', 'Lisbon High School', '2:09.80', 'Finals'),
        ('Boys 800 Meter Run', 'Burke, Joshua', 'Mt. Valley High School', '2:09.80', 'Finals'),
        ('Boys 800 Meter Run', 'Talmage, Taylor', 'Mt. Abram', '2:14.58', 'Finals')]


def test_milesplit_first_heading_without_its_first_letter():
    """Lisbon 2017: the paste starts 'irls 100 Meter Dash' and all 30 finishers went unread."""
    from backend import milesplit as M
    text = """irls 100 Meter Dash
==========================================================================
    Name                    Year School                  Finals  H# Points
==========================================================================
Finals
  1 Beardsley, Alexis            SPRUCE MOUNTAIN          13.95   5  10
  2 Davis, Shala                 Mount View               14.13   3   8
"""
    ev, _ = M.parse(text)
    assert [e['event'] for e in ev] == ['Girls 100 Meter Dash']
    assert [r['result'] for r in ev[0]['results']] == ['13.95', '14.13']


def test_milesplit_racetab_cut_school_open_titles_and_split_scores():
    """RaceTab sheets of 2016: a school cut at its column's width sits one space before the mark (the points
    were read as the mark), 'Open Men' titles, and team scores followed by their split by event group."""
    from backend import milesplit as M
    text = """RaceTab by MileSplit
                      Open Men Triple Jump
=======================================================================
    Name                  Yr Team                      Mark  Wind   Pts
-----------------------------------------------------------------------
  1 Simon Roussel            Gorham High School   36-08.50    NWI    10
  2 Alex Austin              Cheverus High School 31-10.00    NWI     6
  3 Dennis Kalloor           Cheverus High School 26-01.00    NWI
                   Open Women 3200 Meter Run
=================================================================
    Name                  Yr Team                      Time   Pts
-----------------------------------------------------------------
  1 Mackenzie Young          Marshwood High Schoo 12:25.90     10
  2 Taylor Arsenault         Noble High School    13:46.00      8
"""
    ev, _ = M.parse_race(text)
    assert [e['event'] for e in ev] == ['Boys Triple Jump', 'Girls 3200 Meter Run']
    assert [(r['athlete'], r['school'], r['result']) for r in ev[0]['results']] == [
        ('Simon Roussel', 'Gorham High School', '36-08.50'), ('Alex Austin', 'Cheverus High School', '31-10.00'),
        ('Dennis Kalloor', 'Cheverus High School', '26-01.00')]
    assert [(r['school'], r['result']) for r in ev[1]['results']] == [
        ('Marshwood High Schoo', '12:25.90'), ('Noble High School', '13:46.00')]
    _, rk = M.parse("""     Middle School Girls Team Scores (15 Events Scored)
==========================================================================
    Team                        Pts    Spr  Dst  Hrd  Rel  Thr  Jmp  Oth
---------------------------------------------------------------------------
  1 Cony Middle School         104.5   27    8   14   16    8  17.5  14
  2 WMS                        90.5    17    7    1    8   28   9.5  20
""")
    assert [(x['team'], x['score']) for x in rk[0]['teams']] == [('Cony Middle School', 104.5), ('WMS', 90.5)]


def test_milesplit_bib_column_layout():
    """MileSplit Live 'Completed' text with a bib column (EMITL Meet 1B 2027): read by parse_bib, prelims kept apart."""
    from backend import milesplit as ms
    text = """Girls 55 meter Hurdles
===================================================================================================
     #      Athlete                   Yr Team                                          Mark      H#
===================================================================================================
   1 11499  Caitlin Jenkins           10 Ellsworth High School                         8.87       1
   2 11416  Maddie Sullivan            9 John Bapst Memorial High Schoo               10.19       1

Girls 55 meter Hurdles Prelim
===================================================================================================
     #      Athlete                   Yr Team                                          Mark      H#
===================================================================================================
   1 11499  Caitlin Jenkins           10 Ellsworth High School                         8.81       1

Boys Shot Put
===================================================================================================
     #      Athlete                   Yr Team                                          Mark      H#
===================================================================================================
   1 11590  Sam Thing                 12 Old Town High School                       49-1.50       2
   2 1      Tyler Slate                  Hermon High School                         41-2.50       4
"""
    assert ms.BIB_HEAD.search(text)
    ev, rk = ms.parse_bib(text)
    assert rk == [] and [e['event'] for e in ev] == ['Girls 55 meter Hurdles', 'Boys Shot Put']
    h = ev[0]['results']
    assert [(r['place'], r['athlete'], r['grade'], r['school'], r['result'], r['type']) for r in h] == [
        (1, 'Caitlin Jenkins', '10', 'Ellsworth High School', '8.87', 'Finals'),
        (2, 'Maddie Sullivan', '9', 'John Bapst Memorial High Schoo', '10.19', 'Finals'),
        (1, 'Caitlin Jenkins', '10', 'Ellsworth High School', '8.81', 'Prelims')]
    sp = ev[1]['results']
    assert sp[1]['athlete'] == 'Tyler Slate' and sp[1]['grade'] == '' and sp[1]['result'] == '41-2.50'


def test_exhibition_x_left_on_the_name():
    from backend.scraper_v2 import exhibition_x_name
    assert exhibition_x_name('X Hook') == ('Hook', True)
    assert exhibition_x_name('x Gagnon') == ('Gagnon', True)
    assert exhibition_x_name('X McLeod') == ('McLeod', True)
    assert exhibition_x_name('Xavier Smith') == ('Xavier Smith', False)
    assert exhibition_x_name('Chappin, x') == ('Chappin, x', False)
    assert exhibition_x_name('Smith, X') == ('Smith, X', False)
    assert exhibition_x_name('') == ('', False)


def test_excel_place_grid_sheets():
    """SMAA dual-meet Excel pages (2004-2018): one-row 'Name CODE mark' cells, 'Name mark CODE', 'Name - CODE: mark',
    and the two-row form (names over a 'per/sc' row of 'mark CODE'); feet-inch marks typed with a space."""
    from backend.parsers.excelgrid import ExcelGridParser

    def page(rows):
        return '<table>' + ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>' for r in rows) + '</table>'

    one = page([['Boys 5/18/05', '', '', ''],
                ['Event', '1st', '2nd', '3rd', 'TA', 'B'],
                ['HH', 'D. Belanger B 14.6', 'Roy BE 14.8', 'Heathcock M 15.7', '1', '8'],
                ['LJ', "D. Belanger B 19' 5", "Lancaster BE 18' 8", "Heathcock M 17' .5", '2', '7'],
                ['PV', "Hoseit TA 10' 0 tie", "tie Elliot M 10' 0", "Moravick B/Mason TA 9' 0", '1', '1'],
                ['Jav.', 'Quigley 140.2 W', "Sok S 136' 6 1/2\"", 'Melo TA &amp; Born W 130.1', '1', '1'],
                ['4x1', 'BE 46.2', '47.8 S', 'TA 49.8', '1', '1'],
                ['800', 'Cook - Y: 2:01.0', 'Vogel: Y: 2:06.8', 'SchroeterTA2:13:2', '1', '1'],
                ['3200 Relay', 'SP 9:11', 'Kennebunk 9:28', '', '1', '1'],
                ['400', 'Polichronopolous, MW, 55.', 'Quentin TA 2:2.9', 'E. Fisk 56.1', '1', '1'],
                ['Discus', 'Charles, WI, 107=10.5', "Chick Sc 40' 5 .75", 'Moulin S 6:29:0', '1', '1'],
                ['300 H', 'Lambert T 43.9', 'Pierpont, J TA 44.0', "Moore D 132' 78", '1', '1'],
                ['T J', "Ruginski BE 45' 3", "Smith M 1' 10", "Doehler BE 39' 4", '1', '1'],
                ['3200', 'Pierce M 11:43.9', 'Cronin BE 5:32.6', 'Cyr B 14:07.1', '1', '1'],
                ['Shot Put', "Doehler BE 53' 3", "Martel !9' 6", "Green B 16' 4", '1', '1']])
    assert ExcelGridParser.matches(one)
    ev = {e['event']: e for e in ExcelGridParser().parse(one, 'x.htm', 'Outdoor')['events']}
    assert {e['gender'] for e in ev.values()} == {'Boys'}
    assert [(r['athlete'], r['school'], r['result']) for r in ev['110 Meter Hurdles']['results']][0] == ('D. Belanger', 'B', '14.6')
    assert [r['result'] for r in ev['Long Jump']['results']] == ['19-05', '18-08', '17-00.50']
    assert [(r['place'], r['athlete'], r['school']) for r in ev['Pole Vault']['results']] == [
        (1, 'Hoseit', 'TA'), (2, 'Elliot', 'M'), (3, 'Moravick', 'B'), (3, 'Mason', 'TA')]
    assert [(r['athlete'], r['result']) for r in ev['Javelin']['results']] == [
        ('Quigley', '140-02'), ('Sok', '136-06.50'), ('Melo', '130-01'), ('Born', '130-01')]
    assert [(r['school'], r['result']) for r in ev['4x100 Meter Relay']['results']] == [('BE', '46.2'), ('S', '47.8'), ('TA', '49.8')]
    assert [(r['athlete'], r['school']) for r in ev['800 Meter Run']['results']][:2] == [('Cook', 'Y'), ('Vogel', 'Y')]
    assert ev['4x800 Meter Relay']['results'][0]['school'] == 'SP'
    # typing slips: 'Name, CODE, mark', '55.', '=' for '-', "5 .75", and an unreadable '2:2.9' (no row)
    assert [(r['place'], r['athlete'], r['school'], r['result']) for r in ev['400 Meter Dash']['results']] == [
        (1, 'Polichronopolous', 'MW', '55'), (3, 'E. Fisk', 'Unknown', '56.1')]
    assert [(r['athlete'], r['school'], r['result']) for r in ev['Discus']['results']] == [
        ('Charles', 'WI', '107-10.50'), ('Chick', 'Sc', '40-05.75')]
    from backend.parsers.excelgrid import who_list
    cols = ('ta', 'bi', 'be', 'ma')
    assert who_list('Ibekilo, TA', cols) == [('Ibekilo', 'TA')]
    assert who_list('McCoubrie Mass.', cols) == [('McCoubrie', 'Mass')]
    assert who_list('Murphy, Bidd.', cols) == [('Murphy', 'Bidd')]
    assert who_list('Nakanishi, S,', ('b', 'k', 'sc')) == [('Nakanishi', 'S')]
    assert who_list('Coyne, La.', ('ta', 'we', 'sa', 'mc')) == [('Coyne, La.', '')]
    assert who_list('Barankvich, Ly', ()) == [('Barankvich, Ly', '')]
    # a bare 'T' is a team code, not a tie; 'Surname, I CODE'
    assert [(r['athlete'], r['school'], r['result']) for r in ev['300 Meter Hurdles']['results']] == [
        ('Lambert', 'T', '43.9'), ('Pierpont, J', 'TA', '44.0')]
    # 'T J' label; impossible marks (typing slips) give no row; '!' typed for '1'
    assert [(r['athlete'], r['result']) for r in ev['Triple Jump']['results']] == [('Ruginski', '45-03'), ('Doehler', '39-04')]
    assert [(r['athlete'], r['result']) for r in ev['3200 Meter Run']['results']] == [('Pierce', '11:43.9'), ('Cyr', '14:07.1')]
    assert [(r['athlete'], r['result']) for r in ev['Shot Put']['results']] == [('Doehler', '53-03'), ('Martel', '19-06'), ('Green', '16-04')]

    two = page([['place', '1st', '2nd', '3rd', 'TA', 'SP'],
                ['high jump', 'Hall', '�Tangney/tie', 'Lachance /Hackney', '1', '1'],
                ['per/sc', 'TA 5\'0"', '4\'4" TA', "M/M 4'4", '', ''],
                ['100m HH', 'Hall', 'Roberts', 'Wiley', '1', '1'],
                ['per/sc', '17.1 TA', '17.6 TA', '!7.9 TA', '', ''],
                ['1600', 'Flatley', 'Letourneau', 'Owens', '1', '1'],
                ['per/sc', '5:59.9 W', '6"12.3 SP', '6:12,5 SP', '', ''],
                ['4x100', 'TA', 'Wi', 'SP', '1', '1'],
                ['per/sc', '52.7', '57.3', '1:02', '', ''],
                ['LJ', 'Barankvich, Ly', 'Fisher, J', 'Swett', '1', '1'],
                ['per/sc', "14' 1 W", "14' 0 SP", "13' 9.5 TA", '', ''],
                ['3200', 'Clement', 'Clemmer/t', 'ie/Aubert', '1', '1'],
                ['per/sc', 'SP 10:12.3', 'W 11:15.2', 'M 11:15.2', '', '']])
    assert ExcelGridParser.matches(two)
    ev = {e['event']: e for e in ExcelGridParser().parse(two, 'x.htm', 'Outdoor')['events']}
    assert ev['100 Meter Hurdles']['gender'] == 'Girls'
    assert [(r['place'], r['athlete'], r['school'], r['result']) for r in ev['High Jump']['results']] == [
        (1, 'Hall', 'TA', '5-00'), (2, 'Tangney', 'TA', '4-04'), (3, 'Lachance', 'M', '4-04'), (3, 'Hackney', 'M', '4-04')]
    assert [r['result'] for r in ev['100 Meter Hurdles']['results']] == ['17.1', '17.6', '17.9']
    assert [r['result'] for r in ev['1600 Meter Run']['results']] == ['5:59.9', '6:12.3', '6:12.5']
    assert [(r['school'], r['result']) for r in ev['4x100 Meter Relay']['results']] == [('TA', '52.7'), ('Wi', '57.3'), ('SP', '1:02')]
    assert [r['athlete'] for r in ev['Long Jump']['results']] == ['Barankvich, Ly', 'Fisher, J', 'Swett']
    assert [(r['athlete'], r['school']) for r in ev['3200 Meter Run']['results']] == [('Clement', 'SP'), ('Clemmer', 'W'), ('Aubert', 'M')]

    # 'Name - Team: mark' with whole team names as the columns (Cape 5/1/2009), places 'First'..'Fifth'
    cape = page([['Event', 'First', 'Second', 'Third', 'Fourth', 'Fifth', 'CE', 'Free', 'Wells'],
                 ['100M', 'Rich - Wells: 11.1', 'Hodgkins - Wells: 11.7', 'Collet - Free: 11.8', 'Bass - CE: 12.0', 'Brown - Wells: 12.0', '2', '4', '15'],
                 ['200M', 'Rich - Wells: 22.6*', 'Brown - Wells: 24.5', 'Hodgkins - Wells: 24.9', 'Collet - Free: 25.2', 'Ames - Free: 25.5', '0', '3', '18'],
                 ['400M', 'Moulton - Wells: 56.1', 'Wold - Free: 56.7', 'Horor - Way: 61.2', 'Rubin - Way: 61.5', 'Dib - Wells: 62.1', '0', '6', '9'],
                 ['Long Jump', 'Rich - Wells: 19\'3"', 'Bass- CE: 18\'3"', 'Wajler - Way: 17\'2"', '', '', '9', '0', '9']])
    ev = {e['event']: e for e in ExcelGridParser().parse(cape, 'capeboys_may1.htm', 'Outdoor')['events']}
    assert [(r['athlete'], r['school']) for r in ev['200 Meter Dash']['results']][:2] == [('Rich', 'Wells'), ('Brown', 'Wells')]
    assert len(ev['100 Meter Dash']['results']) == 5
    assert [(r['athlete'], r['school']) for r in ev['Long Jump']['results']][1] == ('Bass', 'CE')

    # 'Relays' over a points column on a dual meet; times typed without the colon; 'Spencer tie Murphy'; 'Scar- 1:01.9'
    spg = page([['4-May-09', '', 'at South Portland', 'Relays', '', '', 'Score'],
                ['Event', 'First', 'Second', 'Third', 'Fourth', 'Fifth', 'SP', 'BE'],
                ['4x100 relay', 'Scar', 'BE', 'Kenn', 'SP', '', '0', '4'], ['', '52.1', '52.6', '57.6', '59.0'],
                ['400', 'Chick', 'Tagershell', 'Wilkes', 'Ouellette', 'Kepron', '5', '1'],
                ['', 'Scar- 1:01.9', 'K-1:05.4', 'SP-107.9', 'SP-108.3', 'BE-109.8'],
                ['800', 'Chamberlain', 'Dostie', 'Sumerson', 'Simmons', 'Libby', '0', '6'],
                ['', 'Sc 2:20.4', 'BE 2:38.0', 'Sc 2:43.8', 'BE 2:47.1', 'Sc 2:53.6'],
                ['200', 'Greene', 'Kirk', 'Carrier', 'Costa', 'Armishaw', '0', '5'],
                ['', 'Sc 27.0', 'Sc 27.4', 'BE 27.5', 'BE 27.6', 'Sc 30.3'],
                ['High Jump', 'Thompson', 'Dostie', 'Rogers', 'Spencer tie Murphy', '', '0', '4'],
                ['', 'K - 4-8', 'BE 4-8', 'Sc 4-4', 'Sc 4-2'],
                ['Shot Put', 'Manning', 'Bennett', 'Wallace', 'Carrier', 'Albert', '0', '5'],
                ['', 'Sc 35-4', 'K 33-1.5', 'BE 28-2.5', 'BE 27-4', 'K 26-3']])
    assert ExcelGridParser.matches(spg)
    ev = {e['event']: e for e in ExcelGridParser().parse(spg, 'southportlandgirls_may4.htm', 'Outdoor')['events']}
    assert [(r['school'], r['result']) for r in ev['400 Meter Dash']['results']] == [
        ('Scar', '1:01.9'), ('K', '1:05.4'), ('SP', '1:07.9'), ('SP', '1:08.3'), ('BE', '1:09.8')]
    assert [(r['place'], r['athlete']) for r in ev['High Jump']['results']][3:] == [(4, 'Spencer'), (4, 'Murphy')]

    # cells wrapped by the sheet's narrow columns (So. Portland girls 5/2/2007)
    wrap = page([['place', '1st', '2nd', '3rd', '4th', '5th', 'TA', 'SP'],
                 ['100', 'Mendez', 'Snyder', 'Vam Damm', 'Ermold', 'Broder,Soul e', '1', '1'],
                 ['', 'TA 13.2', 'Scar 13.4', 'Scar 13.6', 'TA 13.9', 'Mca 14.5 SP', ''],
                 ['400', 'Mendez', 'Durkin', 'Chamberlai n', 'Hill', 'Ek', '1', '1'],
                 ['', 'TA 59.5', 'McA 60.2', 'Scar 64.5', 'TA 66.3', 'Scar 68.5', ''],
                 ['1600', 'Saldanha', 'Lemay', 'Mckenzie', 'Bakke', 'Mckenney', '1', '1'],
                 ['', 'Scar 5:18. 3', 'TA 5:26.4', 'Mca 5:50.4', 'SP 5:58.1', 'Mca 6:02.0', ''],
                 ['3200', 'Hendry', 'LeMay', 'Fecteau', 'Glean', 'Moulin', '1', '1'],
                 ['', 'SP 12:10.6', 'TA 12:11.4', 'McA 12:32. 4', 'TA 12:51.6', 'Scar 13:43 .8', '']])
    ev = {e['event']: e for e in ExcelGridParser().parse(wrap, 'spgirls5_2.htm', 'Outdoor')['events']}
    assert [r['athlete'] for r in ev['100 Meter Dash']['results']] == ['Mendez', 'Snyder', 'Vam Damm', 'Ermold', 'Broder', 'Soule']
    assert [r['school'] for r in ev['100 Meter Dash']['results']][-2:] == ['Mca', 'SP']
    assert ev['400 Meter Dash']['results'][2]['athlete'] == 'Chamberlain'
    assert ev['1600 Meter Run']['results'][0]['result'] == '5:18.3'
    assert [r['result'] for r in ev['3200 Meter Run']['results']][2::2] == ['12:32.4', '13:43.8']

    # labels with letters O for zeros or misspelled, feet and inches typed with a comma (Noble 5/12/2005, Thornton 5/12/2004)
    from backend.parsers.excelgrid import event_of, split_cell
    assert [event_of(x) for x in ('3OO H', '1OO', '4OO', '300 Hurd', 'Mile Run', '2Mile', 'Tirple Jump', 'Lonh Jump')] == [
        '300 Meter Hurdles', '100 Meter Dash', '400 Meter Dash', '300 Meter Hurdles', '1600 Meter Run', '3200 Meter Run',
        'Triple Jump', 'Long Jump']
    assert [split_cell(x, 'throw')[1] for x in ('Libby Sc 38,8.5', 'Gaudette TA 35,.5', 'Maloney TA 108,7')] == [
        '38-08.50', '35-00.50', '108-07']

    # a relay carnival prints team sums in the field events: not this layout
    carnival = page([['Event', '1st', '2nd', '3rd'], ['HJ', "BE 14' 8", "TA 14' 4", "Sc. 13' 6"],
                     ['LJ', "San. 44' 7", "TA 43' 1", "Gor 42' 11"], ['SP', "TA 102' 11", "MD 83' 1", "Ke 74' 9"],
                     ['DMR', 'McA 13:09.3', 'Ma 13:34.3', 'BE 13:43.0'], ['4 x 100', 'TA 53.0', 'Sc 53.1', 'Go 54.5'],
                     ['4 x 400', 'Go 4:20.0', 'Ke 4:20.1', 'Sc 4:20.9']])
    assert not ExcelGridParser.matches(carnival)

    # a middle-school sheet with both halves: boys' events, a 'Girls' row, the same events again; 80 m hurdles
    both = page([['Falmouth MS Boys and Girls', '', '', ''], ['Event', '1st', '2nd', '3rd'],
                 ['80m Hurdles', 'Ames FMS 13.9', 'Bell DUR 14.2', 'Cole NYA 14.8'],
                 ['100m', 'Ames FMS 12.9', 'Dow DUR 13.2', 'Eck NYA 13.4'],
                 ['200m', 'Fox FMS 26.9', 'Gay DUR 27.2', 'Hay NYA 27.4'],
                 ['400m', 'Ivy FMS 61.9', 'Joy DUR 63.2', 'Kay NYA 64.4'],
                 ['Shot Put', "Lee FMS 30' 1", "May DUR 29' 2", "Ney NYA 28' 4"],
                 ['Girls', '', '', ''],
                 ['80m Hurdles', 'Oak FMS 14.9', 'Pye DUR 15.2', 'Que NYA 15.8'],
                 ['100m', 'Rae FMS 13.9', 'Sue DUR 14.2', 'Tia NYA 14.4']])
    ev = {(e['gender'], e['event']): e for e in ExcelGridParser(None).parse(both, 'falmouthmsmay5.html', 'Outdoor')['events']}
    assert [r['athlete'] for r in ev[('Boys', '100 Meter Dash')]['results']] == ['Ames', 'Dow', 'Eck']
    assert [r['athlete'] for r in ev[('Girls', '100 Meter Dash')]['results']] == ['Rae', 'Sue', 'Tia']
    assert [r['athlete'] for r in ev[('Girls', '80 Meter Hurdles')]['results']] == ['Oak', 'Pye', 'Que']
    # two-row middle-school form: a gender row carrying the weather, team names as columns, 'Lu, Fal' over '15.9'
    ms = page([['Boys', 'cool, windy', 'Falmouth, Yarmouth, NYA', '', '', '6', '4', '3'],
               ['', '1st', '2nd', '3rd', 'Falmouth', 'NYA', 'Yarmouth'],
               ['80m Hurdles', 'Lu, Fal', 'Cobb, NYA', 'Angers, Fal', '9', '5', ''], ['', '15.9', '16', '17.7'],
               ['100m', 'Clark, Yar', 'Pye, NYA', 'Dee, Fal', '1', '1', '1'], ['', '14.0-Tie', '14.0-Tie', '14.2'],
               ['200m', 'Gray, Fal', 'Ames, Fal', 'Bee, Yar', '1', '1', '1'], ['', '27.6', '28.8', '29.3'],
               ['400m', 'Owen, Yar', 'Bell, Yar', 'Rose, Fal', '1', '1', '1'], ['', '68.9', '71.9', '76'],
               ['800m', 'Ford, Fal', 'Lu, Fal', 'Moe, NYA', '1', '1', '1'], ['', '02:36.8', '02:38.8', '02:47.9'],
               ['Girls', 'cool, windy', 'Falmouth, Yarmouth, NYA', '', '', '6', '4', '3'],
               ['', '1st', '2nd', '3rd', 'Falmouth', 'NYA', 'Yarmouth'],
               ['80m Hurdles', 'Hankins, Yar', 'Ladd, Fal', 'Vail, NYA', '6', '3', '6'], ['', '16.8', '17.2', '18']])
    ev = {(e['gender'], e['event']): e for e in ExcelGridParser(None).parse(ms, '180430MS.html', 'Outdoor')['events']}
    assert [(r['athlete'], r['school'], r['result']) for r in ev[('Boys', '100 Meter Dash')]['results']] == [
        ('Clark', 'Yar', '14.0'), ('Pye', 'NYA', '14.0'), ('Dee', 'Fal', '14.2')]
    assert [(r['athlete'], r['school']) for r in ev[('Girls', '80 Meter Hurdles')]['results']] == [
        ('Hankins', 'Yar'), ('Ladd', 'Fal'), ('Vail', 'NYA')]

    # '1st Place (8)' headers; a girls' sheet (by its file name) that labels its hurdles '110 HH'; two tied entries in
    # one cell; a shot mark typed without the foot mark
    ng = page([['Event', '1st Place (8)', '2nd Place (6)', '3rd Place (4)'],
               ['110 HH', 'Ethers W 18.5', 'Champi C 18.7', 'Palluso W 19.1'],
               ['100m', 'Lyons C 12.9', '(t) Sorrell N- 11.3, Amerman N- 11.3', 'Shannon C 13.8'],
               ['Shot Put', "Grigware B 32' 7", 'Bennett K 32 1.25', "Morin TA 31' 9"],
               ['Javelin', 'Giddinge C 96-3/4', 'Wise C 87-10', 'Shapiro C 84-03.5']])
    ev = {(e['gender'], e['event']): e for e in ExcelGridParser(None).parse(ng, 'noblegirls_may4.htm', 'Outdoor')['events']}
    assert ('Girls', '100 Meter Hurdles') in ev
    assert [(r['place'], r['athlete'], r['school']) for r in ev[('Girls', '100 Meter Dash')]['results']] == [
        (1, 'Lyons', 'C'), (2, 'Sorrell', 'N'), (2, 'Amerman', 'N'), (3, 'Shannon', 'C')]
    assert [r['result'] for r in ev[('Girls', 'Shot Put')]['results']] == ['32-07', '32-01.25', '31-09']
    assert [r['result'] for r in ev[('Girls', 'Javelin')]['results']] == ['96-00.75', '87-10', '84-03.50']

    # 'Name-CODE' cells, 'First (6)' headers, 'Racewak', 'Mile', 'Triple Jum p', fractions of an inch, '11:3 5'
    wb = page([['Event', 'First (6)', 'Second (4)', 'Third (3)'],
               ['Racewak', 'Brochu-M 8:03', 'Hart-M 9:33', 'Hannon-W 10:30'],
               ['Mile', 'Tinkham-M 4:47', 'Cook-P 5:04', 'Gendron-M 5:07'],
               ['3200M', 'Crokett-P 10:19', 'Shanessy-W 11:3 5', 'Moody-M 11:37'],
               ['Triple Jum p', 'Ciez-W 37\'1/4"', 'Clements-W 36\'9"', 'Stanton-N 35\'7 3/4 "']])
    ev = {(e['gender'], e['event']): e for e in ExcelGridParser(None).parse(wb, 'windhamboys5_7.htm', 'Outdoor')['events']}
    assert [(r['athlete'], r['school']) for r in ev[('Boys', '1600 Meter Race Walk')]['results']][0] == ('Brochu', 'M')
    assert ('Boys', '1600 Meter Run') in ev
    assert [r['result'] for r in ev[('Boys', '3200 Meter Run')]['results']] == ['10:19', '11:35', '11:37']
    assert [r['result'] for r in ev[('Boys', 'Triple Jump')]['results']] == ['37-00.25', '36-09', '35-07.75']


def test_looselist_seed_finals_ruler_takes_the_finals():
    # (Central Maine freshman championships 2008-09, pdftotext of a Hy-Tek PDF: the column parser can't read it; the
    # loose reader had stored the Seed mark and left seeds in the school)
    from backend.parsers.looselist import LooseListParser
    text = '\n'.join([
        '  Boys Shot Put',
        '=' * 60,
        '  Name                Year School         Seed Finals Points',
        '=' * 60,
        ' 2 Olsen, Cam              Cheverus             31-08.00 8',
        ' 3 Peaco, Cory             Poland H. S.   73-09.00 31-07.75 6',
        ' 5 Rayder, Nick          NorthYarmputh Ac 5-02.00 4-08.00 1.50',
        '  Girls 300 Meter Hurdles',
        '  Name             Year School           Seed Finals H# Points',
        ' 3 Robbins, Emily        Scarborough,ME, ME 53.92      55.38 2 6',
        '  ....Girls 300 Meter Hurdles',
        '6 Wirth, Alex         Cheverus       1:04.27 1:02.09 1 1',
        '  Boys Discus Throw',
        ' 9 Peaco, Cory            Poland H. S.         31-04     74-01',
        '  Boys 100 Meter Dash',
        '  Name                Year School         Seed Finals Points',
        ' 1 Smith, Joe           Lewiston         11.95   12.31   10',
    ])
    evs = LooseListParser().parse(text, 'cmfroshchamps.pdf', 'Outdoor')['events']
    got = [(e['event'], [(r['athlete'], r['school'], r['result']) for r in e['results']]) for e in evs]
    assert got[0] == ('Shot Put', [('Olsen, Cam', 'Cheverus', '31-08.00'), ('Peaco, Cory', 'Poland H. S.', '31-07.75'),
                                   ('Rayder, Nick', 'NorthYarmputh Ac', '4-08.00')]), got[0]
    assert got[1][1] == [('Robbins, Emily', 'Scarborough,ME, ME', '55.38')], got[1]
    assert got[2][1] == [('Wirth, Alex', 'Cheverus', '1:02.09')], got[2]        # a page break keeps the ruler
    assert got[3][1] == [('Peaco, Cory', 'Poland H. S. 31-04', '74-01')], got[3]   # no ruler: unchanged reading
    assert got[4][1] == [('Smith, Joe', 'Lewiston', '12.31')], got[4]


def test_high_school_meet_at_a_middle_school_is_not_graded_ms():
    """2003 pi21may03: the dated title says "High School Track Meet", the line under it is only the venue."""
    from backend.parser import Sub5ColumnParser
    rule = '=' * 74

    def grades(title):
        text = '\n'.join([
            "Licensed to Presque Isle High School   Hy-Tek's Meet Manager 5/22/2003 07:47 AM",
            '                  ' + title, '                             Skyway Middle School',
            '                                    Results', '', 'Girls 100 Meter Dash', rule,
            '    Name                    Year School                  Finals  H# Points', rule,
            '  1 Acorn, Abby                  Presque Isle Hig         13.40   1   10  ',
            '  2 Birch, Bea                   Caribou High Sch         13.80   1    8  ', ''])
        res = Sub5ColumnParser('pi21may03.htm', text=text).parse()
        evs = res['events'] if isinstance(res, dict) else res
        return [r.get('grade') for e in evs for r in e['results']]
    got = grades('High School Track Meet 05/21/03 - 5/21/2003')
    assert len(got) == 2 and 'MS' not in got, got
    assert grades('Aroostook Track Meet - 5/21/2003') == ['MS', 'MS']


def test_class_year_teams():
    """A team with graduation years prints them for every runner; a team with grades keeps its grades."""
    from backend.scraper_v2 import class_year_teams as f
    nya = [('a', 'NYA', '12'), ('b', 'NYA', '11'), ('c', 'NYA', '14'), ('d', 'NYA', '14')]
    assert f(nya + [('e', 'Lisbon', '12'), ('f', 'Lisbon', '9')], 2010, 'XC') == {'NYA': {'12': '11', '11': '12'}}, 'NYA 2010: 12 is the class of 2012'
    assert f([('a', 'York', '10'), ('b', 'York', '07'), ('c', 'York', '08')], 2007, 'Outdoor') == {'York': {'10': '9'}}, 'York 2007: 10 is a freshman'
    assert f([('a', 'MAR', '11'), ('b', 'MAR', '12'), ('c', 'MAR', '13')], 2009, 'XC') == {}, 'one odd number is a typo'
    assert f([('a', 'K', '30'), ('b', 'K', '31'), ('c', 'K', '8')], 2026, 'Indoor') == {}, 'a team that also prints grades'
    assert f([('a', 'Greely', '11'), ('b', 'York', '11')], 2009, 'Outdoor', 'classbgirls') == {'Greely': {'11': '10'}}, 'a listed sheet, that school only'


def test_wrong_distance():
    """An 800 m walk filed as 1600 m is found by the walkers' own marks elsewhere; a slow race is not."""
    from backend import race_checks as rc

    def race(meet, event, marks, first=0, year='2013'):
        return [dict(year=year, season='Outdoor', meet_name=meet, event=event, athlete_id=f'a{first + n}',
                     athlete_name=f'A {n}', mark=m) for n, m in enumerate(marks)]
    perfs = []
    for i in range(0, 90, 3):
        perfs += race(f'm{i}', 'Boys 1600 Meter Race Walk', ['9:30', '10:00', '11:00'], i)
        perfs += race(f'n{i}', 'Boys 800 Meter Race Walk', ['4:30', '4:45', '5:15'], i)
    perfs += race('third', 'Boys 1600 Meter Race Walk', ['9:40', '10:10', '10:50'])   # so the wrong race stands alone
    perfs += race('bad','Boys 1600 Meter Race Walk', ['4:32', '4:50', '5:10'])
    perfs += race('slow', 'Boys 1600 Meter Race Walk', ['10:05', '10:40', '11:50'], 3)
    perfs += race('old', 'Boys 1600 Meter Race Walk', ['4:32', '4:50', '5:10'], year='2012')
    got = rc.wrong_distance(perfs, {('2013', 'Outdoor')})
    assert [(f['meet'], f['runners_off'], f['fits']) for f in got] == [('bad', 3, ['Boys 800 Meter Race Walk'])], got
    few = [p for p in perfs if p['athlete_id'] in ('a0', 'a1', 'a2')]   # no usual ratio yet: the distances give it
    assert [f['meet'] for f in rc.wrong_distance(few, {('2013', 'Outdoor')})] == ['bad']
    assert rc.wrong_distance(perfs, {('2012', 'Outdoor')}) == []   # nothing else that year to compare with


def test_misplaced_marks():
    """A 16-06 tied for third with a 10-06, a 5:13 second behind a 5:55; not sheet junk, prelims or a disordered list."""
    from backend import race_checks as rc

    def ev(name, *rows, **kw):
        return dict(event=name, gender='Boys', results=[dict(place=p, athlete=f'A{n}', school='X', result=m, **kw)
                                                        for n, (p, m) in enumerate(rows)])

    def marks(*events):
        return [(f['event'], f['place'], f['mark']) for f in rc.misplaced_marks({'events': list(events)})]
    assert marks(ev('Pole Vault', (1, '11-00'), (2, '11-00'), (3, '16-06.00'), (3, '10-06'), (5, '9-06'))) \
        == [('Boys Pole Vault', 3, '16-06.00')]
    assert marks(ev('1600 Meter Run', (1, '5:55'), (2, '5:13.2'), (3, '6:01'))) == [('Boys 1600 Meter Run', 2, '5:13.2')]
    assert marks(ev('Discus Throw', (1, '90-02'), (2, '88-00'), (3, '0.50')),
                 ev('Long Jump', (1, '14-00'), (2, '16-00'), (3, '13-00'), (4, '15-00')),
                 ev('200 Meter Dash', (1, '25.0'), (2, '22.0'), (3, '26.0'), type='Prelims')) == []
    assert rc.flag_key(dict(check='c', year='2026', mark='1')) != rc.flag_key(dict(check='c', year='2026', mark='2'))


def test_class_year_grades():
    """New England 2006 prints graduation years ('06 York'), read as grade 6; Dartmouth 2016 prints '09' for grade 9."""
    from backend.scraper_v2 import class_year_grades as f
    assert f(['06', '07', '08', '09'], 2006, 'Outdoor') == {'06': '12', '07': '11', '08': '10', '09': '9'}
    assert f(['05', '08', '11', '9'], 2004, 'XC') == {'05': '12', '08': '9'}
    assert f(['14', '17', ''], 2014, 'Indoor') == {'14': '12', '17': '9'}
    assert f(['32'], 2026, 'Indoor') == {'32': '6'}
    assert f(['09', '10', '12'], 2008, 'Indoor') == {}
    assert f(['09', '99', '26', None, 'JR'], 2016, 'Indoor') == {}

if __name__ == '__main__':
    qaqc._ensure_team_mapping()
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print('PASS', name)
            except Exception as e:  # noqa: BLE001
                failed += 1
                import traceback
                traceback.print_exc()
                print('FAIL', name, e)
    sys.exit(1 if failed else 0)
