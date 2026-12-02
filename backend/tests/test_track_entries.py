import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import track_entries as te  # noqa: E402

OUT = {'4x800 Meter Relay': 0, '110 Meter Hurdles': 1, '100 Meter Dash': 2, '1600 Meter Run': 3,
       '4x100 Meter Relay': 4, '400 Meter Dash': 5, '300 Meter Hurdles': 6, '800 Meter Run': 7,
       '200 Meter Dash': 8, '3200 Meter Run': 9, '4x400 Meter Relay': 10}
IND = {'1 Mile Run': 0, '400 Meter Dash': 1, '800 Meter Run': 2}


def test_distance_already_run_costs():
    c = te.load_cost({'1600 Meter Run', '3200 Meter Run'}, OUT)
    assert c['1600 Meter Run'] == 0
    assert c['3200 Meter Run'] == pytest.approx(1.6 * te.KM_COST)


def test_back_to_back_into_the_800_costs_more_than_sprints():
    c = te.load_cost({'400 Meter Dash', '800 Meter Run'}, IND)
    assert c['800 Meter Run'] == pytest.approx(0.4 * te.KM_COST + te.B2B_DISTANCE)
    c = te.load_cost({'400 Meter Dash', '300 Meter Hurdles'}, OUT)
    assert c['300 Meter Hurdles'] == pytest.approx(0.4 * te.KM_COST + te.B2B_COST)


def test_field_events_carry_no_load():
    c = te.load_cost({'Long Jump', '100 Meter Dash', '200 Meter Dash'}, OUT)
    assert c['Long Jump'] == 0
    assert c['200 Meter Dash'] == pytest.approx(0.1 * te.KM_COST)


def test_plan_counts_relay_legs_toward_the_cap():
    p = te.Plan({'a': {'400 Meter Dash', '200 Meter Dash'}}, {'4x400 Meter Relay': ('a', 'b', 'c', 'd')})
    assert p.load('a') == 3 and p.load('b') == 1
    q = p.copy()
    q.ind['a'].discard('200 Meter Dash')
    assert p.load('a') == 3 and q.load('a') == 2


def test_short_event_names():
    al = te.event_aliases(['55 Meter Dash', '55 Meter Hurdles', '1 Mile Run', '2 Mile Run', '4x800 Meter Relay',
                           'High Jump', 'Shot Put'])
    assert te.parse_event('55', al) == '55 Meter Dash'
    assert te.parse_event('55H', al) == '55 Meter Hurdles'
    assert te.parse_event('mile', al) == '1 Mile Run'
    assert te.parse_event('2 mile', al) == '2 Mile Run'
    assert te.parse_event('4x8', al) == '4x800 Meter Relay'
    assert te.parse_event('HJ', al) == 'High Jump'
    assert te.parse_event('shot', al) == 'Shot Put'
    with pytest.raises(SystemExit):
        te.parse_event('pole vault', al)


def test_plan_file(tmp_path):
    r = te.Roster(['a1', 'a2', 'a3', 'a4', 'a5'], {'a1': 'Jane Doe', 'a2': 'Amy Smith', 'a3': 'Kay Lee',
                                                   'a4': 'Bo Diaz', 'a5': 'Jane Roe'})
    al = te.event_aliases(['200 Meter Dash', 'Long Jump', '4x400 Meter Relay'])
    p = tmp_path / 'plan.txt'
    p.write_text('# GSA\nJane Doe: 200, LJ\nSmith: 200\n4x400: Jane Roe, Amy Smith, Lee, Diaz\n')
    plan = te.read_plan(str(p), r, al)
    assert plan.ind == {'a1': {'200 Meter Dash', 'Long Jump'}, 'a2': {'200 Meter Dash'}}
    assert plan.rel == {'4x400 Meter Relay': ('a5', 'a2', 'a3', 'a4')}
    with pytest.raises(SystemExit):
        r.find('Jane')            # two Janes


def test_drawn_rivals_score_only_when_entered():
    import numpy as np
    import pandas as pd
    rows = pd.DataFrame(dict(aid=['f1', 'r1', 'r2'], team=['F', 'R', 'R'], event=['200 Meter Dash'] * 3,
                             mean=[3.30, 3.20, 3.10], scale=[0.001] * 3, pent=[1.0, 0.0, 1.0],
                             relay=[False] * 3, cur_same_n=[2, 2, 2], sb=[3.3] * 3, field_rank=[3, 2, 1]))
    legs = pd.DataFrame(columns=['team', 'event', 'aid', 'pleg', 'leg_gap'])
    m = te.Meet('2027-Outdoor-state-C-Girls', rows, legs, None, np.zeros(10), np.zeros(10), sims=50,
                events=['200 Meter Dash'], table=[10, 8, 6], limit={}, line={})
    f = te.Field(m, 'F', 'drawn')
    pts = f.total(te.Plan({'f1': {'200 Meter Dash'}}))
    # r1 never enters: F is second behind r2, every simulated meet
    assert pts[:, m.tix['F']].mean() == pytest.approx(8)
    assert pts[:, m.tix['R']].mean() == pytest.approx(10)


def _meet(event, means, pent, cur, teams, table=(10, 8, 6)):
    import numpy as np
    import pandas as pd
    n = len(means)
    rows = pd.DataFrame(dict(aid=[f'a{i}' for i in range(n)], team=teams, event=[event] * n, mean=means,
                             scale=[0.001] * n, pent=pent, relay=[False] * n, cur_same_n=cur,
                             sb=means, field_rank=list(range(1, n + 1))))
    legs = pd.DataFrame(columns=['team', 'event', 'aid', 'pleg', 'leg_gap'])
    return te.Meet('2027-Indoor-emitl-Small-Girls', rows, legs, None, np.zeros(10), np.zeros(10), sims=50,
                   events=[event], table=list(table), limit={}, line={})


def test_jump_below_the_opening_height_scores_nothing():
    # a0 (focal) 3-10 = 46 in, a1 (rival) 4-06 = 54 in; the bar opens at 4-00 = 48 in
    import math
    m = _meet('High Jump', [-math.log(46), -math.log(54)], [1.0, 1.0], [1, 1], ['F', 'R'])
    f = te.Field(m, 'F', 'drawn')
    plan = te.Plan({'a0': {'High Jump'}})
    assert f.total(plan)[:, m.tix['F']].mean() == 8          # second of two
    m.opener['High Jump'] = -math.log(48)
    f = te.Field(m, 'F', 'drawn')
    assert f.total(plan)[:, m.tix['F']].mean() == 0          # no height


def test_rivals_below_the_opening_height_still_score():
    # rivals' marks come from finishers: one predicted under the opener is not a no-height
    import math
    m = _meet('High Jump', [-math.log(54), -math.log(46)], [1.0, 1.0], [1, 1], ['F', 'R'])
    m.opener['High Jump'] = -math.log(48)
    f = te.Field(m, 'F', 'drawn')
    pts = f.total(te.Plan({'a0': {'High Jump'}}))
    assert pts[:, m.tix['F']].mean() == 10
    assert pts[:, m.tix['R']].mean() == 8


def test_an_event_without_a_mark_this_season_opens_only_when_allowed():
    m = _meet('2 Mile Run', [6.7, 6.6], [0.0, 1.0], [0, 2], ['F', 'R'])
    assert not m.eligible('a0', '2 Mile Run')
    m.extra_ok.add(('a0', '2 Mile Run'))
    assert m.eligible('a0', '2 Mile Run')


def test_entry_scale_fills_a_field_the_entry_model_runs_short():
    m = _meet('800 Meter Run', [5.0, 5.1, 5.2], [0.0, 0.5, 0.5], [1, 1, 1], ['F', 'R', 'R'])
    few = m.drawn()[:, 1:].sum(1).mean()
    m.entry_scale = {'800 Meter Run': 2.0}
    m._drawn = None
    assert few < 1.6 and m.drawn()[:, 1:].sum(1).mean() == 2
