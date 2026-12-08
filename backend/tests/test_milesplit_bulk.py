"""MileSplit bulk staging: when a track meet is one we already hold.

Run:  python3 backend/tests/test_milesplit_bulk.py      (or pytest, if installed)
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend import milesplit_bulk as mb  # noqa: E402


def _ev(gender, event, rows, relay=False):
    return dict(gender=gender, event=f'{gender} {event}', is_relay=relay,
                results=[dict(athlete=a, school=s, result=m) for a, s, m in rows])


def test_same_marks_across_sources_match():
    """MileSplit's 'Discus Throw' at '125-03' is sub5's 'Discus' at '125-03.00'."""
    a = mb._mark_keys(dict(events=[_ev('Boys', 'Discus Throw', [('Walker, Isaac', 'GNG', '125-03')])]))
    b = mb._mark_keys(dict(events=[_ev('Boys', 'Discus', [('Isaac Walker', 'Gray New Gloucester', '125-03.00')])]))
    assert a == b and a


def test_throwers_meet_two_days_later_is_new():
    """2025 GNG throwers meet (6/2): the WMC schools and throwers of the 5/31 championship, other marks."""
    held = {k: 'WMC-boys-1' for k in mb._mark_keys(dict(events=[
        _ev('Boys', 'Shot Put', [('A One', 'X', '40-01'), ('B Two', 'Y', '39-00'), ('C Three', 'Z', '38-02')])]))}
    mb._SEASON_MARKS[(1999, 'Outdoor')] = ({k: {v} for k, v in held.items()}, {})
    new = dict(events=[_ev('Boys', 'Shot Put', [('A One', 'X', '41-05'), ('B Two', 'Y', '38-07'), ('C Three', 'Z', '37-11')])])
    assert mb.track_event_homes(new, 1999, 'Outdoor') == [None]


def test_partly_held_meet_keeps_new_events_and_drops_held_relay():
    """A meet whose shot put we hold (and one of its two relay teams) keeps only its new event."""
    held_doc = dict(events=[
        _ev('Girls', 'Shot Put', [('D Four', 'X', '30-01'), ('E Five', 'Y', '29-00'), ('F Six', 'Z', '28-02')]),
        _ev('Girls', '4x400 Meter Relay', [('', 'Yarmouth High School', '4:20.11')], relay=True)])
    mb._SEASON_MARKS[(1998, 'Outdoor')] = ({k: {'held'} for k in mb._mark_keys(held_doc)}, {})
    new = dict(events=[
        held_doc['events'][0],
        _ev('Girls', '4x400 Meter Relay', [('', 'Yarmouth', '4:20.11'), ('', 'York', '4:31.00')], relay=True),
        _ev('Girls', 'Long Jump', [('D Four', 'X', '15-01'), ('E Five', 'Y', '14-00'), ('F Six', 'Z', '13-02')])])
    assert mb.track_event_homes(new, 1998, 'Outdoor') == ['held', 'small', None]   # (a 2-team relay is held only when one file has both teams)


def test_entries_and_converted_pages_are_not_results():
    """2011 SMAA Southwesterns: the Boys Entries list (seed marks) and the Converted postings were read as results."""
    from backend.milesplit import NOT_RESULTS
    for t in ('SMAA Southwestern Championship 2011 - Boys Entries (Raw)', 'Girls Coverted (Raw)',
              'Converted Boys', 'Meet Program', 'Psych Sheet'):
        assert NOT_RESULTS.search(t), t
    for t in ('SMAA Southwestern Championship 2011 - Boys (Raw)', 'Results', 'Girls Results', 'Boys Varsity'):
        assert not NOT_RESULTS.search(t), t




def test_date_conflict_cleared_by_the_runners_year():
    # a 2026 meet posted with a reused file's title 'GRAY - 5/10/2024': its runners first appear in 2026
    from backend import milesplit_bulk as mb
    names = [f'Runner {i}' for i in range(30)]
    idx = {n.lower(): {2026} for n in names[:20]}
    idx.update({n.lower(): {2025, 2026} for n in names[20:29]})
    idx[names[29].lower()] = {2024}   # one gone before
    mb._RUNNER_YEARS[('Outdoor', 2026)] = idx
    doc = {'events': [{'is_relay': False, 'results': [{'athlete': n} for n in names]}],
           'date_conflict': 'result sheet dated 2024, MileSplit lists 2026-05-08'}
    why = [w for w in mb.check(doc, 'Outdoor', 2026) if 'dated' in w]
    assert not why and 'date_conflict' not in doc and '20 of its 30 runners first appear' in doc['notes']
    mb._RUNNER_YEARS[('Outdoor', 2025)] = {n.lower(): {2021, 2022} for n in names}   # all gone: the conflict stands
    doc = {'events': [{'is_relay': False, 'results': [{'athlete': n} for n in names]}], 'date_conflict': 'x'}
    assert 'x' in mb.check(doc, 'Outdoor', 2025)


def test_indoor_listing_takes_december_from_the_previous_list_year():
    # MileSplit lists by calendar year: Indoor 2027's December meets (EMITL Meet 1A/1B, Dec 4/5 2026) sit in year=2026
    from backend import milesplit as ms
    assert ms.list_sources(2027, 'Indoor') == [(2027, set(range(1, 7))), (2026, set(range(7, 13)))]
    assert ms.list_sources('2026', 'Outdoor') == [(2026, None)] and ms.list_sources(2026, 'XC') == [(2026, None)]
    assert ms.list_month('Dec 5') == 12 and ms.list_month(' Jan 30-31 ') == 1 and ms.list_month('') is None



def test_live_gaps_lists_what_the_results_text_left_out():
    # EMITL Meet 1B 2027: the 'Completed' text had every individual event, no relays and no
    # team scores; Meet 1A's raw text printed relays as schools only (legs on MileSplit Live)
    from backend import milesplit as ms
    ind = {'event': 'Girls 55 meter Dash', 'gender': 'Girls', 'is_relay': False, 'results': [{'athlete': 'A'}]}
    assert ms.live_gaps({'events': [ind]}) == ['no team scores', 'no relays']
    rel = {'event': 'Girls 4x200 Meter Relay', 'gender': 'Girls', 'is_relay': True,
           'results': [{'school': 'Orono', 'result': '1:59.89', 'athletes': []},
                       {'school': 'Central', 'result': 'NT', 'athletes': []}]}
    ranks = [{'gender': 'Girls', 'teams': [{'team': 'Orono', 'score': 10}]}]
    assert ms.live_gaps({'events': [ind, rel], 'team_rankings': ranks}) == ['Girls 4x200 Meter Relay: legs missing']
    rel['results'][0]['athletes'] = ['Cassie Pasquer', 'Miranda Shorey', 'Sophie Kulikouski', 'Sam Reidy']
    assert ms.live_gaps({'events': [ind, rel], 'team_rankings': ranks}) == []

if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
