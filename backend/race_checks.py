"""
race_checks.py - two checks of indoor and outdoor results, run by `routine qaqc`.

wrong_distance  A race stored under the wrong event (a 1600 m walk that was 800 m, a whole race
                timed wrong). Each runner's mark is compared with the same runner's marks of that
                year at other meets, whatever the event; the usual ratio between two events is
                measured from the data. A race is listed when most runners are off the same way.
misplaced_marks A mark that does not fit its printed place while the rows around it are in order
                (16-06 tied for third with a 10-06): usually a typed digit.

Both only list. Nothing is changed: real slow races and odd printed places exist, so each one is
read on its sheet (docs/agents/update-routine.md, "Race checks").

Not caught: two events run in the same time (boys' 100 and 110 hurdles).

    python3 -m backend.race_checks 2026 [Outdoor]
"""

import collections
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PARSED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'parsed_results')
MIN_RUNNERS = 3      # runners with other marks to compare with, and runners off the same way
MIN_SHARE = .6       # of the runners compared
MIN_PAIR = 25        # runners who did both events, before their ratio is used
PLACE_TOL = 1.08     # a mark this much better than the place above it
_median = statistics.median
_FIELD = re.compile(r'jump|vault|put|discus|javelin|hammer|weight|throw(?!ers)', re.I)


def mark_value(mark, event):
    """(number, is_distance): inches for feet-inches, seconds for a time; None when the mark is not
    one of the event's kind (a bare number in a field event is sheet junk)."""
    m = str(mark or '').strip().rstrip('hH')
    if _FIELD.search(event):
        x = re.fullmatch(r'(\d+)[-\'] ?(\d+(?:\.\d+)?)"?', m)
        v = int(x.group(1)) * 12 + float(x.group(2)) if x else 0
        return (v, True) if v else None
    x = re.fullmatch(r'(?:(\d+):)?(\d+(?:\.\d+)?)', m)
    v = int(x.group(1) or 0) * 60 + float(x.group(2)) if x else 0
    return (v, False) if v else None


def _kind(event):
    """Events whose marks are compared with each other."""
    if re.search(r'jump|vault', event, re.I):
        return 'jump ' + event.split(' ', 1)[-1]
    if _FIELD.search(event):
        return 'throw'
    return 'walk' if 'Walk' in event else 'steeple' if 'teeple' in event else 'hurdle' if 'urdle' in event else 'run'


def _metres(event):
    m = re.search(r'\b(\d+) (Meter|Yard|Mile)\b', event)
    return int(m.group(1)) * {'Meter': 1, 'Yard': .9144, 'Mile': 1609.34}[m.group(2)] if m else None


def _by_distance(a, b):
    """The usual ratio of two runs or two walks from their distances, for a pair too few runners
    have done (the 800 and 1600 m walks); None below 400 m or beyond a factor of 4."""
    if _kind(a) != _kind(b) or _kind(a) not in ('run', 'walk') or a.split(' ')[0] != b.split(' ')[0]:
        return None
    x, y = _metres(a), _metres(b)
    return (x / y) ** 1.08 if x and y and min(x, y) >= 400 and .25 <= x / y <= 4 else None


def _bounds(kind):
    return (.72, 1.4) if kind == 'throw' else (.8, 1.25) if kind.startswith('jump') else (.88, 1.14)


def wrong_distance(perfs, seasons, person=lambda athlete_id: athlete_id):
    """Flags for the races of `seasons` ({(year, season)}). perfs: every stored performance (the
    ratios between events come from all years); person: store athlete id -> athlete."""
    best = collections.defaultdict(lambda: collections.defaultdict(dict))  # (person, year) -> event -> race -> mark
    for p in perfs:
        ev = p.get('event') or ''
        if p.get('season') == 'XC' or not re.match(r'(Boys|Girls) ', ev) or re.search(r'relay|athlon', ev, re.I) \
                or not p.get('athlete_name'):
            continue
        v = mark_value(p.get('mark'), ev)
        if not v:
            continue
        race = (str(p.get('year')), p.get('season'), p.get('meet_name'))
        d = best[(person(p.get('athlete_id')), race[0])][ev]
        d[race] = (max if v[1] else min)(v[0], d[race]) if race in d else v[0]

    ratios = collections.defaultdict(list)
    for d in best.values():
        typical = {ev: _median(x.values()) for ev, x in d.items()}
        for a in typical:
            for b in typical:
                if a < b and a.split(' ')[0] == b.split(' ')[0] and _kind(a) == _kind(b):
                    ratios[(a, b)].append(typical[a] / typical[b])
    usual = {}
    for (a, b), x in ratios.items():
        by_distance = _by_distance(a, b)
        f = _median(x) if len(x) >= MIN_PAIR else by_distance
        if f and by_distance and not 1 / 1.3 < f / by_distance < 1.3:
            f = by_distance   # measured mostly on wrongly labelled races
        if f:
            usual[(a, b)], usual[(b, a)] = f, 1 / f

    races = collections.defaultdict(list)
    for d in best.values():
        for ev, marks in d.items():
            for race, v in marks.items():
                if race[:2] not in seasons:
                    continue
                expected = []   # what this runner's other meets say about ev; the same event counts double
                for other, om in d.items():
                    f = 1 if other == ev else usual.get((ev, other))
                    if f:
                        expected += [x * f for r, x in om.items() if r != race] * (2 if other == ev else 1)
                if expected:
                    races[race + (ev,)].append(v / _median(expected))
    out = []
    for (year, season, meet, ev), x in sorted(races.items()):
        lo, hi = _bounds(_kind(ev))
        off = max(sum(r < lo for r in x), sum(r > hi for r in x))
        if off < max(MIN_RUNNERS, MIN_SHARE * len(x)):
            continue
        ratio = _median(x)
        fits = sorted((abs(1 / (ratio * f) - 1), b) for (a, b), f in usual.items() if a == ev)
        out.append(dict(check='wrong-distance', year=year, season=season, meet=meet, event=ev,
                        ratio=round(ratio, 2), runners_off=off, runners=len(x),
                        fits=[b for s, b in fits if s < .08][:2]))
    return out


def _events(x):
    if isinstance(x, dict):
        if 'event' in x and isinstance(x.get('results'), list):
            yield x
        else:
            for v in x.values():
                yield from _events(v)
    elif isinstance(x, list):
        for v in x:
            yield from _events(v)


def misplaced_marks(parsed):
    """Flags for one parsed file (no meet fields): at most one mark per event."""
    out = []
    for e in _events(parsed):
        ev = str(e.get('event') or '')
        rows = []
        for r in e['results']:
            v = mark_value(r.get('result'), ev)
            if v and isinstance(r.get('place'), int) and r.get('type', 'Finals') != 'Prelims':
                rows.append((r['place'], v, r))
        places = [x[0] for x in rows]
        if len(rows) < 3 or places != sorted(places) or len(places) - len(set(places)) > 2:
            continue   # heats or divisions run together

        def better(a, b):
            return a[1][0] / b[1][0] if a[1][1] else b[1][0] / a[1][0]
        for i in range(1, len(rows)):
            rest = rows[:i] + rows[i + 1:]
            if better(rows[i], rows[i - 1]) > PLACE_TOL and all(better(b, a) <= 1.02 for a, b in zip(rest, rest[1:])):
                r, near = rows[i][2], lambda k: f'{rows[k][0]}. {rows[k][2]["result"]}'
                name = ev if re.match(r'(Boys|Girls) ', ev) else f'{e.get("gender") or ""} {ev}'.strip()
                out.append(dict(check='misplaced-mark', event=name, athlete=r.get('athlete') or r.get('school'),
                                team=r.get('school'), place=rows[i][0], mark=r['result'], above=near(i - 1),
                                below=near(i + 1) if i + 1 < len(rows) else None))
                break
    return out


def misplaced_in(seasons, meets=None, base=PARSED):
    """misplaced_marks of every parsed indoor and outdoor file of `seasons`; meets: only these
    keys (YEAR_SEASON_STEM)."""
    out = []
    for year, season in sorted(seasons):
        folder = os.path.join(base, year, season)
        if season == 'XC' or not os.path.isdir(folder):
            continue
        for fn in sorted(os.listdir(folder)):
            stem = fn[:-5]
            if not fn.endswith('.json') or (meets is not None and f'{year}_{season}_{stem}' not in meets):
                continue
            with open(os.path.join(folder, fn), encoding='utf-8') as f:
                parsed = json.load(f)
            out += [dict(x, year=year, season=season, meet=stem) for x in misplaced_marks(parsed)]
    return out


def flag_key(f):
    """A flag's identity from run to run; a corrected mark gives a new one."""
    return '|'.join(str(f.get(k) or '') for k in ('check', 'year', 'season', 'meet', 'event', 'athlete', 'mark'))


def check(perfs, seasons, meets=None):
    """Both checks over `seasons`, [(year, season)]."""
    from backend.athlete_catalog import resolver
    seasons = {(str(y), s) for y, s in seasons if s != 'XC'}
    if not seasons:
        return []
    return wrong_distance(perfs, seasons, resolver()) + misplaced_in(seasons, meets)


if __name__ == '__main__':
    from backend import qaqc
    want = [(sys.argv[1], s) for s in (sys.argv[2:] or ['Indoor', 'Outdoor'])]
    for flag in check(qaqc.load_all_performances()[0], want):
        print(json.dumps(flag, ensure_ascii=False))
