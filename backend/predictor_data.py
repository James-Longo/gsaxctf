"""Owen's Predictor data: ui/public/data/predictor.json.gz.

Every runner's season best in each predictor event, each school year apart,
over all teams, with indoor and outdoor kept apart (an indoor 800 and an
outdoor 800 are two events, keyed "Indoor Girls 800 Meter Run" and
"Outdoor Girls 800 Meter Run"), with the spellings the athlete catalog
merged counted as one runner and the entries it does not count as runners
(field relay team totals filed under the individual event) left out; plus a
least-squares line for every same-gender event pairing, indoor or outdoor
on either side, fit on every athlete-season with both events.

An athlete-season is one runner in one school year: a season's year label
is its school year (2024 Indoor is the winter of 2023-24, 2024 Outdoor the
spring of 2024), so an indoor-outdoor pair is that winter with the spring
after it, and its line carries the usual winter-to-spring gain. Lines on
all-time bests paired marks from different years, so they mixed years of
improvement into the event-to-event conversion (an indoor 400 run as a
freshman against an outdoor 400 run as a senior). The site only reads this
file.

Rebuilt by athlete_catalog.apply (so by every resync) or on its own:
    python3 -m backend.predictor_data
"""
import collections
import os

from backend import json_store as js

DEST = os.path.join(js.DATA_DIR, 'predictor.json.gz')

TRACK = ['55 Meter Dash', '200 Meter Dash', '400 Meter Dash', '800 Meter Run',
         '1 Mile Run', '2 Mile Run', '55 Meter Hurdles']
FIELD = ['Long Jump', 'Triple Jump', 'Shot Put', 'High Jump', 'Pole Vault']
OUTDOOR_TRACK = ['100 Meter Dash', '200 Meter Dash', '400 Meter Dash', '800 Meter Run',
                 '1600 Meter Run', '3200 Meter Run', '100 Meter Hurdles', '110 Meter Hurdles',
                 '300 Meter Hurdles']
OUTDOOR_FIELD = ['Long Jump', 'Triple Jump', 'Shot Put', 'Discus', 'Javelin', 'High Jump', 'Pole Vault']
SEASONS = ('Indoor', 'Outdoor')
# season -> (track events, field events)
EVENTS = {'Indoor': (TRACK, FIELD), 'Outdoor': (OUTDOOR_TRACK, OUTDOOR_FIELD)}
# An event needs this many runners to be offered: drops a handful of rows
# filed under the other gender's hurdles (Girls 110 Meter Hurdles).
MIN_RUNNERS = 100


# What a middle or high school athlete can really do, from a beginner's
# first meet to past the Maine records (seconds; inches for field events).
# Wide on purpose: a 3'10" sixth-grade long jump or a 2:04 400 is a real
# mark and belongs in the fit. Only what no school athlete can do is cut:
# typos, and marks filed under the wrong event, which qaqc check 16 finds at
# their source.
BOUNDS = {
    '55 Meter Dash': (6.0, 15.0),
    '200 Meter Dash': (20.5, 75.0),
    '400 Meter Dash': (46.0, 150.0),
    '800 Meter Run': (110.0, 330.0),
    '1 Mile Run': (240.0, 720.0),
    '2 Mile Run': (520.0, 1500.0),
    '55 Meter Hurdles': (7.0, 20.0),
    '100 Meter Dash': (10.0, 30.0),
    '1600 Meter Run': (240.0, 720.0),
    '3200 Meter Run': (520.0, 1500.0),
    '100 Meter Hurdles': (13.5, 40.0),
    '110 Meter Hurdles': (13.0, 40.0),
    '300 Meter Hurdles': (36.0, 110.0),
    'Long Jump': (36.0, 312.0),
    'Triple Jump': (120.0, 600.0),
    'Shot Put': (60.0, 780.0),
    'High Jump': (30.0, 90.0),
    'Pole Vault': (36.0, 204.0),
    'Discus': (120.0, 2700.0),
    'Javelin': (120.0, 2700.0),
}


def _valid(event, value):
    """event: a store event name ("Girls 800 Meter Run")."""
    lo, hi = BOUNDS[event.split(' ', 1)[1]]
    return lo <= value <= hi


def keys(season, kind):
    """The predictor's event keys for a season: kind 'track', 'field' or 'all',
    in display order ("Indoor Boys 55 Meter Dash", "Indoor Girls 55 Meter Dash", ...)."""
    track, field = EVENTS[season]
    evs = track if kind == 'track' else field if kind == 'field' else track + field
    return [f'{season} {g} {e}' for e in evs for g in ('Boys', 'Girls')]


def _runner_of():
    """store athlete id -> (runner id, catalog name)."""
    owner = {}
    for a in js._load_json(js.ATHLETES_PATH, []):
        if a.get('kind') == 'relay':
            continue
        for sid in a.get('members') or [a['id']]:
            owner[sid] = (a['id'], a['name'])
    return owner


def collect_bests():
    """{season event key: {(runner id, year): season best}} and {runner id: name}."""
    track = {s: {f'{g} {e}' for g in ('Boys', 'Girls') for e in EVENTS[s][0]} for s in SEASONS}
    field = {s: {f'{g} {e}' for g in ('Boys', 'Girls') for e in EVENTS[s][1]} for s in SEASONS}
    owner = _runner_of()
    bests = collections.defaultdict(dict)
    names = {}
    for team in js.list_teams():
        d = js.team_dir(team)
        if not os.path.isdir(d):
            continue
        for key, fn in js._chunk_files(d):
            season = next((s for s in SEASONS if key.endswith(s)), None)
            if season is None:
                continue
            year = int(key[:4])
            rows = js.enrich_rows(team, key, js._load_json(os.path.join(d, fn), []))
            for p in rows:
                event = p.get('event')
                is_track = event in track[season]
                if not is_track and event not in field[season]:
                    continue
                value, _ = js.parse_mark_value(p.get('mark'), event)
                if value is None or not _valid(event, value):
                    continue
                if p['athlete_id'] not in owner:
                    continue  # a team entry ("Brewer A": a field relay's total), not a runner
                rid, name = owner[p['athlete_id']]
                names.setdefault(rid, name)
                k = f'{season} {event}'
                old = bests[k].get((rid, year))
                if old is None or (value < old if is_track else value > old):
                    bests[k][(rid, year)] = value
    return bests, names


def fit(xs, ys):
    """Least-squares y = slope * x + intercept."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0
    return slope, my - slope * mx


def build(quiet=False):
    bests, names = collect_bests()
    for ev in [ev for ev, by in bests.items() if len({r for r, _ in by}) < MIN_RUNNERS]:
        del bests[ev]
    runners = sorted({r for ev in bests.values() for r, _ in ev})
    index = {r: i for i, r in enumerate(runners)}
    # [runner index, school year, season best]
    events = {ev: sorted([index[r], y, round(v, 2)] for (r, y), v in by.items())
              for ev, by in sorted(bests.items())}
    fits = {}
    order = [ev for s in SEASONS for ev in keys(s, 'all') if ev in bests]
    for g in ('Boys', 'Girls'):
        evs = [ev for ev in order if ev.split(' ')[1] == g]
        for y_ev in evs:
            for x_ev in evs:
                if x_ev == y_ev:
                    continue
                both = bests[x_ev].keys() & bests[y_ev].keys()
                if len(both) < 2:
                    continue
                slope, intercept = fit([bests[x_ev][r] for r in both], [bests[y_ev][r] for r in both])
                fits[f'{y_ev}|{x_ev}'] = dict(n=len(both), slope=round(slope, 6),
                                              intercept=round(intercept, 4))
    out = dict(seasons=list(SEASONS), order=order,
               track=[ev for s in SEASONS for ev in keys(s, 'track') if ev in bests],
               names=[names[r] for r in runners], events=events, fits=fits)
    js._atomic_write(DEST, out)
    if not quiet:
        print(f'{DEST}: {len(runners)} runners, '
              f'{sum(len(v) for v in events.values())} season bests, {len(fits)} event pairings')
    return out


if __name__ == '__main__':
    build()
