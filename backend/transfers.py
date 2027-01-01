"""One athlete on two high-school pages: a change of school no route or town explains.

link_across_schools (athlete_catalog.py) joins moves the data itself supports (one town, a route several
runners take). A lone transfer -- Shauna Lynch, Ellsworth but for one spring at George Stevens Academy --
needs other evidence. The name alone is not enough: of the same full names at two high schools within four
years, about 70% of the rare names are one athlete, few of the common ones. So a pair is joined only when

  - no season has both schools, no race has both, four school years in all, and only two high-school
    runners in the state have the name (or only two of that class, at schools that share runners);
  - printed grades give both one class, and one of: events and marks fit; the name is rare and an event
    is shared; the two schools share other runners (Maine Coast Waldorf in the fall, NYA in the spring:
    no event in common, so marks say nothing);
  - or, with no grades to compare, the name is rare and events and marks fit very well, or the schools
    share runners;
  - or the name is very rare: of about 300 such pairs that do print both classes none is two or more
    classes apart (strangers would be, half the time), so marks and events are not asked.

Events and marks are scored by weights fitted on careers whose answer is known (held out, a score of 3 passes
29% of one-athlete careers and 0.6% of two-athlete pairs). Printed classes check the rule: unrelated runners
agree 17% of the time, so the pairs that disagree say how many agree by chance: about 1 join in 100. (A rare
name of one class with no event shared, at schools that share nobody, would be 1 in 10: a reviewer's.) Every
other pair that fits is listed (catalog['transfers']) for a ruling in athlete_decisions.json, which joins or
parts any two schools.

Three schools or more (Jazmin Channon: Piscataquis, Central, Dexter) are joined when the name is rare, every two
could be one athlete's and no printed class disagrees.

Then a runner of a team two schools share (Limestone/MSSM) is joined to the runner of that name at one of its
schools (`at_home`): a shared team is not a change of school. Those left are compared with every other school.

    python3 -m backend.transfers list            pairs waiting for a ruling, likeliest first
    python3 -m backend.transfers list doubles    one rare name at two schools in one season: a wrong school code?
    python3 -m backend.transfers fit             fit the weights again and print the held-out errors
"""
import collections
import math
import re
import sys

EXPECT_MAX = 0.1       # other bearers of the name chance would give: first-name count x surname count / runners
SCORE_MIN = 3.0        # log likelihood ratio, one athlete against two: no printed classes to compare
RARE = 0.03            # a rare name
VERY_RARE = 0.01       # a name that is one athlete's alone
CLASS_MIN = 2.0        # one class and any name
WAY = 3                # two schools share runners: this many other rare names of one class at both
WAY_EXPECT = 0.5       # one other such runner, an event shared: names no commoner than this
HIGH = ('me-hs-', 'coop-')     # a high school, or a team two of them share (Limestone and MSSM)
SPAN = 3               # school years from the first to the last
MIN_ROWS = 200         # an event needs this many marks to have a scale
WEIGHTS = (-2.292, -1.392, 1.462, 1.047, -0.37, 0.329, -0.164, 0.357, 1.739, -0.277, -0.144)     # `fit`


def number(mark):
    """Seconds, or minus inches for a field mark; None for DQ, NH and the like."""
    m = str(mark).strip()
    f = re.fullmatch(r'(\d+)-(\d+(?:\.\d+)?)', m)
    if f:
        return -(int(f[1]) * 12 + float(f[2])) or None
    try:
        t = 0.0
        for p in re.sub(r'[^0-9:.]', '', m).split(':'):
            t = t * 60 + float(p)
        return t or None
    except ValueError:
        return None


_KINDS = (('xc', 'cross|run cc'), ('hurdles', 'hurdle'), ('vault', 'vault'), ('jump', 'jump'),
          ('throw', 'shot|discus|javelin|weight|hammer'), ('walk', 'walk'))


def kind(event):
    e = event.lower()
    for k, w in _KINDS:
        if re.search(w, e):
            return k
    d = re.match(r'(\d+)', e)
    d = int(d[1]) if d else 0
    return 'sprint' if 20 <= d <= 300 else 'middle' if 300 < d <= 600 else 'distance'


def scales(rows):
    """(sex, event) -> (median, spread) of the log marks."""
    marks = collections.defaultdict(list)
    for g, r in rows:
        if r[1]:
            marks[(g, r[0])].append(math.log(abs(r[1])))
    out = {}
    for k, v in marks.items():
        if len(v) >= MIN_ROWS:
            v.sort()
            n = len(v)
            out[k] = (v[n // 2], max(v[3 * n // 4] - v[n // 4], .02) / 1.35)
    return out


def profile(rows, g, scale):
    """An athlete's best standing in each event (0 the median mark, higher better) and rows by kind of event."""
    best, kinds = {}, collections.Counter()
    for event, v in ((r[0], r[1]) for r in rows):
        kinds[kind(event)] += 1
        s = scale.get((g, event))
        if v and s:
            z = (math.log(abs(v)) - s[0]) / s[1]
            best[event] = max(best.get(event, -99), z if v < 0 else -z)
    return best, kinds


def features(a, b):
    (ba, ka), (bb, kb) = a, b
    gaps = sorted(abs(ba[e] - bb[e]) for e in ba if e in bb)
    n = len(gaps)
    med = 0 if not n else (gaps[n // 2] + gaps[(n - 1) // 2]) / 2
    dot = sum(ka[k] * kb[k] for k in ka)
    cos = dot / math.sqrt(sum(v * v for v in ka.values()) * sum(v * v for v in kb.values())) if ka and kb else 0
    lev = min(abs(sum(ba.values()) / len(ba) - sum(bb.values()) / len(bb)), 4) if ba and bb else 1
    med, many = min(med, 4), min(n, 5)
    return [1, med, n > 0, many, min(gaps[-1], 5) if n else 0, cos, lev, med ** 2, cos ** 2, med * many, lev ** 2]


def score(a, b):
    return sum(w * x for w, x in zip(WEIGHTS, features(a, b)))


def careers(groups, ents, rows, high=HIGH):
    """The high-school part of each runner with a full name: dict per group index."""
    group_of = {sid: i for i, ks in enumerate(groups) for k in ks for sid in ents[k]['members']}
    mine = collections.defaultdict(list)
    for r in rows:
        i = group_of.get(r[7])
        if i is not None and str(r[2]).startswith(high) and ',' not in r[6]:
            mine[i].append((r[8].split(' ', 1)[-1], number(r[9]), r[5], (r[3], r[4]), (r[3], r[4], r[11], r[8]), r[2]))
    out = {}
    for i, rr in mine.items():
        es = [ents[k] for k in groups[i] if ents[k]['unit'].startswith(high)]
        names, sexes, grads = collections.Counter(), collections.Counter(), collections.Counter()
        for e in es:
            if len(e['toks']) >= 2 and all(len(t) >= 2 for t in e['toks']):
                names[' '.join(e['toks'])] += e['n']
            sexes[e['g']] += e['n']
            grads.update(e['grads'])
        g = sexes.most_common(1)[0][0] if sexes else None
        if names and g in ('Boys', 'Girls'):
            out[i] = dict(name=min(names, key=lambda n: (-names[n], n)), g=g, rows=rr, keys=[k for k in groups[i] if ents[k]['unit'].startswith(high)],
                          ays={r[2] for r in rr}, seasons={r[3] for r in rr}, races={r[4] for r in rr},
                          units=sorted({r[5] for r in rr}), grad=grads.most_common(1)[0][0] if grads else None)
    return out


def at_home(groups, ents, rows, decisions):
    """Pairs of group indexes: a runner on a shared team's page and the same name at the schools that share it."""
    from backend import school_catalog as sc
    from backend.athlete_catalog import pair_key
    C = careers(groups, ents, rows)
    schools_of = {c['id']: set(c['members']) for c in sc._load()[0].get('coops', [])}
    by_name = collections.defaultdict(list)
    for i, c in C.items():
        by_name[(c['name'], c['g'])].append(i)

    def fits(i, j):
        a, b = C[i], C[j]
        ays, grad = a['ays'] | b['ays'], a['grad'] or b['grad']
        return not (a['races'] & b['races'] or max(ays) - min(ays) > SPAN or a['grad'] and b['grad'] and a['grad'] != b['grad']
                    or grad and not all(grad - 3 <= y <= grad for y in ays)
                    or any(decisions.get(pair_key(x, y), {}).get('decision') in ('different', 'unsure') for x in a['keys'] for y in b['keys']))

    def own(i):
        return set().union(*(schools_of.get(u, {u}) for u in C[i]['units']))

    def shared(i):
        return set().union(*(schools_of.get(u, set()) for u in C[i]['units']))

    joins = []
    for (name, g), ix in sorted(by_name.items()):
        for i in sorted(ix, key=lambda i: C[i]['units']):
            # (Sophie Moore, joined from Camden Hills to Limestone/MSSM, is still the one at MSSM)
            if not shared(i):
                continue
            # (Houlton shares a team with one school, and another with two: any pages of one school are one runner's)
            home = [j for j in ix if j != i and shared(i) & own(j) and fits(i, j)]
            if all(own(j) & own(k) and fits(j, k) for j in home for k in home if j < k):
                joins += [(i, j, C[i]['units'] + C[j]['units'] + [name]) for j in home]
    return joins


def one_athlete(expect, s, a, b, shared, way):
    """expect, s: the name's commonness, the marks; a, b: printed classes; shared: an event at both schools;
    way: other runners the two schools share."""
    if expect <= VERY_RARE:
        return not (a and b) or a == b
    if a and b:
        return a == b and (s >= CLASS_MIN or way >= WAY or shared and (expect <= RARE or way and expect <= WAY_EXPECT))
    return expect <= EXPECT_MAX and s >= SCORE_MIN or expect <= RARE and way >= WAY


def find(groups, ents, rows, decisions, high=HIGH):
    """(joins, waiting, doubles): pairs of group indexes to join, and the pairs a reviewer should see."""
    from backend.athlete_catalog import pair_key
    C = careers(groups, ents, rows, high)
    scale = scales((c['g'], r) for c in C.values() for r in c['rows'])
    firsts = collections.Counter((c['name'].split()[0], c['g']) for c in C.values())
    lasts = collections.Counter(c['name'].split()[-1] for c in C.values())
    by_name = collections.defaultdict(list)
    for i, c in C.items():
        by_name[(c['name'], c['g'])].append(i)
    fits, joins, waiting, doubles = [], [], [], []
    for (name, g), ix in sorted(by_name.items()):
        expect = firsts[(name.split()[0], g)] * lasts[name.split()[-1]] / len(C)
        ix = sorted(ix, key=lambda i: C[i]['units'])
        for n, i in enumerate(ix):
            for j in ix[n + 1:]:
                a, b = C[i], C[j]
                ays = a['ays'] | b['ays']
                if set(a['units']) & set(b['units']) or max(ays) - min(ays) > SPAN:
                    continue
                if any(decisions.get(pair_key(x, y), {}).get('decision') in ('different', 'unsure') for x in a['keys'] for y in b['keys']):
                    continue
                pa, pb = profile(a['rows'], g, scale), profile(b['rows'], g, scale)
                s = round(score(pa, pb), 2)
                got = dict(name=name, sex=g, schools=[a['units'], b['units']], score=s, expect=round(expect, 3), bearers=len(ix),
                           seasons=[[f'{y} {t}' for y, t in sorted(c['seasons'])] for c in (a, b)], classes=[a['grad'], b['grad']],
                           keys=[a['keys'][0], b['keys'][0]])
                if a['seasons'] & b['seasons'] or a['races'] & b['races']:
                    if expect <= EXPECT_MAX and not a['races'] & b['races']:
                        doubles.append(got)
                elif a['grad'] and b['grad'] and (abs(a['grad'] - b['grad']) > 1 or a['grad'] != b['grad'] and s < CLASS_MIN):
                    continue        # (a year apart with marks that fit may be a misprinted grade: a reviewer sees it)
                else:
                    fits.append((i, j, got, bool(set(pa[0]) & set(pb[0])), {(x, y) for x in a['units'] for y in b['units']}))
    pairs_of = collections.Counter((f[2]['name'], f[2]['sex']) for f in fits)
    printed = collections.defaultdict(set)
    for f in fits:
        printed[(f[2]['name'], f[2]['sex'])].update(set(f[2]['classes']) - {None})
    one_class = [f for f in fits if f[2]['classes'][0] and f[2]['classes'][0] == f[2]['classes'][1]]
    ways = collections.Counter(tuple(sorted(w)) for f in one_class if f[2]['expect'] <= RARE for w in f[4])
    # (and the runners already joined, one class printed at both: a ruling on one is still a way for the next)
    for c in C.values():
        if len(c['units']) > 1 and firsts[(c['name'].split()[0], c['g'])] * lasts[c['name'].split()[-1]] / len(C) <= RARE:
            printed_at = collections.defaultdict(collections.Counter)
            for k in c['keys']:
                printed_at[ents[k]['unit']].update(ents[k]['grads'])
            top = {u: n.most_common(1)[0][0] for u, n in printed_at.items() if n}
            ways.update((u, v) for u in top for v in top if u < v and top[u] == top[v])
    partners = collections.Counter(i for f in one_class for i in f[:2])
    for i, j, got, shared, at in fits:
        (a, b), expect = got['classes'], got['expect']
        one = bool(a) and a == b
        way = max(ways[tuple(sorted(w))] for w in at) - (one and expect <= RARE)
        # (a class printed at one school only: the seasons at the other are that class's four years --
        # Sally Li, GSA class of 2011, is not the one at Waynflete in 2012 and 2013)
        in_school = bool(a) == bool(b) or all((a or b) - 3 <= y <= (a or b) for y in C[j if a else i]['ays'])
        who, n = (got['name'], got['sex']), got['bearers']
        whole = expect <= RARE and pairs_of[who] == n * (n - 1) // 2 and len(printed[who]) <= 1
        alone = n == 2 or whole or one and way >= WAY and partners[i] == partners[j] == 1
        if alone and in_school and one_athlete(expect, got['score'], a, b, shared, way):
            joins.append((i, j, got))
        else:
            waiting.append(got)

    def odds(o):
        return (o['score'] - math.log(max(o['expect'], .003)), o['name'])
    return joins, sorted(waiting, key=odds, reverse=True), sorted(doubles, key=odds, reverse=True)


def merge(groups, joins):
    at, out = list(range(len(groups))), [list(g) for g in groups]
    for i, j, _ in joins:
        while at[i] != i:
            i = at[i]
        while at[j] != j:
            j = at[j]
        if i != j:
            out[i] += out[j]
            at[j] = i
    return [g for n, g in enumerate(out) if at[n] == n]


def fit():
    import random
    import numpy as np
    from backend import athlete_catalog as ac
    random.seed(2)
    rows = ac.load_rows()
    ents, _ = ac.build_entities(rows)
    groups, _ = ac.cluster(ents, ac.candidate_pairs(ents), ac.load_decisions())
    C = careers(groups, ents, rows)
    scale = scales((c['g'], r) for c in C.values() for r in c['rows'])
    ids = sorted(C)
    random.shuffle(ids)
    one, two = [], []
    for i in ids:
        c = C[i]
        ys = sorted(c['ays'])
        if 2 <= len(ys) and ys[-1] - ys[0] <= SPAN and len(c['units']) == 1 and len(one) < 9000:
            cut = random.choice(ys[1:])
            one.append(features(*(profile([r for r in c['rows'] if (r[2] < cut) == early], c['g'], scale) for early in (True, False))))
    sexes = {g: [i for i in ids if C[i]['g'] == g] for g in ('Boys', 'Girls')}
    while len(two) < 9000:
        g = random.choice(('Boys', 'Girls'))
        a, b = (C[random.choice(sexes[g])] for _ in range(2))
        if max(a['ays']) < min(b['ays']) and max(b['ays']) - min(a['ays']) <= SPAN:
            two.append(features(profile(a['rows'], g, scale), profile(b['rows'], g, scale)))
    P, N = np.array(one, float), np.array(two, float)
    h, k = len(P) // 2, len(N) // 2
    X, y = np.vstack([P[:h], N[:k]]), np.r_[np.ones(h), np.zeros(k)]
    each = np.r_[np.full(h, k / h), np.ones(k)]
    w = np.zeros(X.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        w += np.linalg.solve((X * (each * p * (1 - p))[:, None]).T @ X + 1e-3 * np.eye(len(w)), X.T @ (each * (y - p)) - 1e-3 * w)
    print('WEIGHTS =', [round(float(v), 3) for v in w])
    for t in (0, 1, 2, 3, 4):
        print(f'score >= {t}: one athlete {(P[h:] @ w >= t).mean():.3f}, two athletes {(N[k:] @ w >= t).mean():.4f}')


def main(argv):
    if argv[:1] == ['fit']:
        return fit()
    from backend import athlete_catalog as ac
    got = ac.load_catalog().get('transfers', {})
    for o in got.get('doubles' if 'doubles' in argv else 'waiting', []):
        print(o['score'], o['expect'], o['bearers'], o['name'], o['sex'], *(f"{'/'.join(u)} {c or ''} {', '.join(s)}" for u, c, s in
                                                                         zip(o['schools'], o['classes'], o['seasons'])), sep=' | ')


if __name__ == '__main__':
    main(sys.argv[1:])
