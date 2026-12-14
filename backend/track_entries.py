"""Entry optimizer: what a team's championship entries should be.

The entry model (track_postseason) predicts what coaches will enter; this
decides what one team (the focal team) should enter - individual events and
relay lineups - under the meet's rules, against the other teams' entries:
known (an entry list, or what they actually entered), or, for a meet not yet
entered, drawn in every simulated meet from the entry model the way the
postseason predictor draws them (`suggest` below). Marks come from the predictor's held-out model with three measured
adjustments (2026-11-12, eve of every championship 2006-2026):

  fatigue  - a race costs ~1.3% per 1000 m the athlete has already run that
             day (1.2-1.6% in every event group) and more right after another
             race: 1.3% for sprints and hurdles, 4.9% for 800-3200;
             the number of events alone costs nothing (field events none).
             Same athlete, event and season, state meet vs conference meet.
             The model's marks carry the average load, so a row moves by
             its load's cost minus the average for that event.
  unusual  - entries the entry model gives a low chance run worse than the
             model's mark (0.3% running, 0.6% field below a 10% chance).
  lineup   - a relay moves by SLOPE x the change in its legs' mean
             leg-event mark against the expected lineup's (see LINEUP_SLOPE).

Live mode backtest (2026-11-13; contenders - each meet's top four - 2006-2026,
relays free, judged against rivals as they entered on fresh simulated meets):
entries chosen against drawn rivals gain +6.7 expected points at conference
meets and +3.5 at states over the coaches' entries (2012+), 95% of what knowing
the rivals' entries gains (+7.0 / +3.6); win chance +4.9 / +4.0 points, close
meets (20-80%) 0.46 -> 0.58. The gain the tool claims matches the one found
(+6.9 claimed / +6.7 found conference, +3.7 / +3.5 state). The entry model's
likeliest entries on their own score 0.8-2.8 points below the coaches'.

Rules: an athlete enters at most MAX_EVENTS events, relay legs included;
per team per event no more entrants than any team had at that meet; only
events the athlete has raced this season; at state meets only events where
their season best clears the meet's line (the 95th percentile of that
year's entrants' season bests).
"""
import collections

import numpy as np

import track_postseason as tp

KM_COST = 0.0133
B2B_COST = 0.013            # sprints and hurdles (1.3 +/- 0.4%)
B2B_DISTANCE = 0.049        # 800 / 1600 / 3200 right after a race (4.9 +/- 1.0%: the 400 into the 800)
DIST = {'4x100 Meter Relay': 100, '4x200 Meter Relay': 200, '4x400 Meter Relay': 400, '4x800 Meter Relay': 800,
        '55 Meter Dash': 55, '100 Meter Dash': 100, '200 Meter Dash': 200, '400 Meter Dash': 400,
        '800 Meter Run': 800, '1 Mile Run': 1609, '1600 Meter Run': 1600, '2 Mile Run': 3219,
        '3200 Meter Run': 3200, '55 Meter Hurdles': 55, '100 Meter Hurdles': 100, '110 Meter Hurdles': 110,
        '300 Meter Hurdles': 300, '1600 Meter Race Walk': 1600}
PENT_EDGES = np.array([0.1, 0.25, 0.5, 0.75, 0.9])
PENT_RUN = np.array([0.0032, 0.0013, 0.0012, 0.0001, -0.0005, -0.0007])
PENT_FIELD = np.array([0.0060, 0.0052, 0.0045, 0.0019, 0.0004, -0.0026])
# Across the lineups coaches chose, a relay's residual moves only 0.03-0.48 x
# its legs' mean gap to the expected lineup (4x400 0.03, 4x100 0.11, 4x800 0.31,
# indoor 4x200 0.29 / 4x800 0.48): coaches swap legs when they know something
# the marks don't. A forced swap costs what the legs' times add up to: slope 1,
# shrunk for noise in the legs' marks.
LINEUP_SLOPE = 0.8
MEASURED_SLOPE = {'4x200 Meter Relay': 0.29, '4x800 Meter Relay': 0.4, '4x100 Meter Relay': 0.11,
                  '4x400 Meter Relay': 0.03}
# a runner with no leg-event mark (relay-only): the likely legs' mean (leg chances
# as weights) plus 1%. Relays run with one or two such legs came in 0.05% / 0.33%
# slower than the model, so they are about average for the relay, not its slowest;
# guessing 'slowest + 3%' made benching them look like 1.35 of the 1.68 points per
# team the optimizer found in leg swaps.
UNKNOWN_LEG = 0.01
REGULAR_LEG = 0.2         # leg chance that makes a runner with no leg-event mark a relay choice


def pent_adj(pent, events):
    b = np.searchsorted(PENT_EDGES, np.nan_to_num(pent, nan=0.0), side='right')
    fld = np.array([tp.is_field(e) for e in events])
    return np.where(fld, PENT_FIELD[b], PENT_RUN[b])


def load_cost(events, order):
    """{event: fatigue cost (log units)} for one athlete's events at a meet."""
    out = {}
    for e in events:
        pos = order.get(e)
        if pos is None or tp.is_field(e):
            out[e] = 0.0
            continue
        before = [x for x in events if x != e and not tp.is_field(x) and order.get(x, 1e9) < pos]
        km = sum(DIST.get(x, 0) for x in before) / 1000
        b2b = any(pos - order[x] == 1 for x in before)
        out[e] = KM_COST * km + (B2B_DISTANCE if tp.FAMILY.get(e) in tp.DISTANCE_FAMILIES else B2B_COST) * b2b
    return out


def truth_entries(truth):
    """(individual {aid: set(events)}, relays {(unit, event): legs tuple or ()})."""
    ind = collections.defaultdict(set)
    rel = {}
    for ev, rs in truth['events'].items():
        for r in rs:
            if tp.is_relay_event(ev):
                if r['unit'] and (r['unit'], ev) not in rel:
                    rel[(r['unit'], ev)] = tuple(a for a in (r.get('legs') or ()) if a)
            elif r['aid']:
                ind[r['aid']].add(ev)
    return ind, rel


def mean_load(truths, champs_order):
    """Average fatigue cost of entered rows by event (individual entries and
    relay legs): the load the model's marks already carry."""
    tot, n = collections.Counter(), collections.Counter()
    for cid, t in truths.items():
        ind, rel = truth_entries(t)
        if not any(rel.values()):
            continue
        order = champs_order(cid)
        ev_of = collections.defaultdict(set)
        for a, evs in ind.items():
            ev_of[a] |= evs
        for (u, ev), legs in rel.items():
            for a in legs:
                ev_of[a].add(ev)
        for a, evs in ev_of.items():
            for e, c in load_cost(evs, order).items():
                tot[e] += c
                n[e] += 1
    return {e: tot[e] / n[e] for e in n}


class Meet:
    """One championship: every candidate row (all teams), leg candidates,
    the points table, residual draws shared by every entry set tried."""

    def __init__(self, champ_id, rows, legs, truth, z_ath, z_rel, sims=500, seed=0, avg_load=None, slope=None,
                 events=None, table=None, limit=None, line=None):
        """truth: the meet's results (a backtest), or None for a meet not yet
        run - then events and table are given, and limit ({event: entrants
        per team}) and line ({event: state meet line}) from its last edition."""
        self.id = champ_id
        self.seed = seed
        # set by qualify(): (athlete, event) pairs eligible without a mark this
        # season, the lowest height a jumper must clear to score, and a per-event
        # factor on the entry model's chances (its fields run small at EMITL Small)
        self.extra_ok = set()
        self.opener = {}
        self.entry_scale = {}
        self.slope = slope if slope is not None else LINEUP_SLOPE   # a number, or {relay event: slope}
        self.season = 'Indoor' if '-Indoor-' in champ_id else 'Outdoor'
        self.state = '-state-' in champ_id
        self.cap = tp.MAX_EVENTS[self.season]
        self.order = tp.event_order(champ_id)
        self.table = np.array(truth['table'] if table is None else table, float)
        self.events = sorted(truth['events'] if events is None else events)
        self.sims = sims
        self.avg_load = avg_load or {}
        rows = rows[rows.event.isin(self.events)].reset_index(drop=True)
        rows['aid'] = rows.aid.astype(str)
        self.rows = rows
        self.ix = {(a, e): i for i, (a, e) in enumerate(zip(rows.aid.values, rows.event.values))}
        self.teams = sorted({t for t in rows.team.values if t})
        self.tix = {t: i for i, t in enumerate(self.teams)}
        rng = np.random.default_rng(seed)
        n = len(rows)
        rel = rows.relay.values.astype(bool)
        Z = np.where(rel[None, :], rng.choice(z_rel, size=(sims, n)), rng.choice(z_ath, size=(sims, n)))
        self.base = rows['mean'].values + np.where(rel, 0.0, pent_adj(rows.pent.values, rows.event.values))
        self.noise = rows.scale.values[None, :] * Z
        self.truth = truth
        self.ind_true, self.rel_true = truth_entries(truth) if truth else ({}, {})
        self._drawn = None
        legs = legs.copy()
        legs['aid'] = legs.aid.astype(str)
        self.legs = legs
        # per (team, relay event): leg candidates with their gap to the team's 4th best,
        # and the expected lineup's mean gap (leg chances as weights): the relay's mark is that lineup's
        # leg_pool: runners the optimizer may put on a relay - a leg-event mark, or
        # no mark but likely on it already (a regular); a runner with neither (a
        # thrower, a jumper who never runs relays) is not a choice
        self.leg_gap, self.expected, self.leg_pool = {}, {}, {}
        for (t, e), g in legs.groupby(['team', 'event']):
            gaps = g.leg_gap.values
            w = np.nan_to_num(g.pleg.values.astype(float))
            ok = np.isfinite(gaps)
            likely = float((w[ok] * gaps[ok]).sum() / w[ok].sum()) if ok.any() and w[ok].sum() > 0 else 0.0
            filled = np.where(ok, gaps, likely + UNKNOWN_LEG)
            self.leg_gap[(t, e)] = dict(zip(g.aid.values, filled))
            self.leg_pool[(t, e)] = {a: v for a, v, k, p in zip(g.aid.values, filled, ok, w) if k or p >= REGULAR_LEG}
            self.expected[(t, e)] = float((w * filled).sum() / w.sum()) if w.sum() > 0 else np.nan
        if truth is None:
            self.limit = collections.defaultdict(lambda: 1, limit or {})
            self.line = dict(line or {}) if self.state else {}
            return
        # the meet's limits
        per = collections.Counter()
        for a, evs in self.ind_true.items():
            i0 = next((self.ix[(a, e)] for e in evs if (a, e) in self.ix), None)
            t = rows.team.values[i0] if i0 is not None else None
            for e in evs:
                per[(t, e)] += 1
        self.limit = collections.defaultdict(lambda: 1)
        for (t, e), k in per.items():
            if t:
                self.limit[e] = max(self.limit[e], k)
        self.line = {}
        if self.state:
            for e in self.events:
                sbs = [rows.sb.values[self.ix[(a, e)]] for a, evs in self.ind_true.items()
                       if e in evs and (a, e) in self.ix]
                sbs = [v for v in sbs if v == v]
                if sbs:
                    self.line[e] = float(np.quantile(sbs, 0.95))

    def drawn(self):
        """sims x rows: entered or not in each simulated meet, drawn from the
        entry model with the event limit applied (tp.simulate's draws)."""
        if self._drawn is None:
            r, lg = self.rows, self.legs
            lg = lg if 'pleg' in lg and len(lg) else None
            q, ql = tp._calibrate(r, self.cap, lg, self.seed) if lg is not None else (r.pent.values, None)
            if self.entry_scale:
                k = np.array([self.entry_scale.get(e, 1.0) for e in r.event.values])
                q = np.minimum(1.0, q * k)
            ent = np.random.default_rng(self.seed + 101).random((self.sims, len(r))) < q[None, :]
            tp._cap_entries(r, ent, self.cap, lg, np.random.default_rng(self.seed + 102), ql)
            self._drawn = ent
        return self._drawn

    def cleared(self, e, marks):
        """The team's jumps below the opening height made 'no height' (inf).
        Rivals' are left alone: their entry chances and marks come from
        finishers, so their no-heights are already out of the field."""
        op = self.opener.get(e)
        return marks if op is None else np.where(marks > op, np.inf, marks)

    # -- what an athlete may enter -----------------------------------------
    def eligible(self, aid, ev):
        i = self.ix.get((aid, ev))
        if i is None or tp.is_relay_event(ev):
            return False
        if ev in self.ind_true.get(aid, ()) or (aid, ev) in self.extra_ok:
            return True
        r = self.rows
        if not (r.cur_same_n.values[i] >= 1):
            return False
        if self.state:
            sb, line = r.sb.values[i], self.line.get(ev)
            return line is not None and sb == sb and sb <= line
        return True

    def relay_shift(self, team, ev, lineup, loads):
        """Relay mark change for a lineup: SLOPE x (legs' mean gap - best four's),
        plus a quarter of each leg's fatigue beyond the average."""
        gaps = self.leg_gap.get((team, ev), {})
        exp = self.expected.get((team, ev), np.nan)
        s = 0.0
        if len(lineup) >= 4 and np.isfinite(exp) and all(a in gaps for a in lineup):
            k = self.slope.get(ev, 0.4) if isinstance(self.slope, dict) else self.slope
            s += k * (np.mean([gaps[a] for a in lineup]) - exp)
        if lineup:
            # a leg 1% slower is a quarter of the relay: the mean over the legs
            s += np.mean([loads.get(a, {}).get(ev, 0.0) for a in lineup]) - self.avg_load.get(ev, 0.0)
        return s


class Plan:
    """A team's entries: individual {aid: set(events)} and relays {event: lineup tuple}."""

    def __init__(self, ind=None, rel=None):
        self.ind = {a: set(e) for a, e in (ind or {}).items() if e}
        self.rel = dict(rel or {})

    def copy(self):
        return Plan(self.ind, self.rel)

    def events_of(self, aid):
        out = set(self.ind.get(aid, ()))
        out |= {e for e, lu in self.rel.items() if aid in lu}
        return out

    def load(self, aid):
        return len(self.events_of(aid))

    def athletes(self):
        return set(self.ind) | {a for lu in self.rel.values() for a in lu}

    def key(self):
        return (tuple(sorted((a, tuple(sorted(e))) for a, e in self.ind.items() if e)),
                tuple(sorted(self.rel.items())))


class Field:
    """Everyone's marks for each event, the focal team's from its plan."""

    def __init__(self, meet, focal, opp_entries=None):
        """opp_entries: (ind, rel) for the other teams (default: what they
        actually entered); a relay's lineup may be () when unknown. 'drawn':
        drawn from the entry model in each simulated meet."""
        self.m = meet
        self.focal = focal
        self.fi = meet.tix[focal]
        self.cache = {}
        if isinstance(opp_entries, str) and opp_entries == 'drawn':
            ent = meet.drawn()
            team = meet.rows.team.values
            self.opp = {}
            for e, idx in meet.rows.groupby('event').indices.items():
                idx = idx[team[idx] != focal]
                marks = np.where(ent[:, idx], meet.base[idx][None, :] + meet.noise[:, idx], np.inf)
                self.opp[e] = (marks, np.array([meet.tix.get(team[i], -1) for i in idx], int))
            for e in meet.events:
                self.opp.setdefault(e, (np.zeros((meet.sims, 0)), np.zeros(0, int)))
            return
        ind, rel = opp_entries or (meet.ind_true, meet.rel_true)
        rows = meet.rows
        team = rows.team.values
        # opponents' entrants and marks, fixed
        loads = {}
        ev_of = collections.defaultdict(set)
        for a, evs in ind.items():
            ev_of[a] |= evs
        for (u, e), lu in rel.items():
            for a in lu:
                ev_of[a].add(e)
        for a, evs in ev_of.items():
            loads[a] = load_cost(evs, meet.order)
        self.opp = {}
        for e in meet.events:
            idx, shift = [], []
            if tp.is_relay_event(e):
                for (u, ev), lu in rel.items():
                    i = meet.ix.get((str(('relay', u)), ev))
                    if ev == e and i is not None and u != focal:
                        idx.append(i)
                        shift.append(meet.relay_shift(u, e, lu, loads))
            else:
                for a, evs in ind.items():
                    i = meet.ix.get((a, e))
                    if e in evs and i is not None and team[i] != focal:
                        idx.append(i)
                        shift.append(loads.get(a, {}).get(e, 0.0) - meet.avg_load.get(e, 0.0))
            idx = np.array(idx, int)
            marks = meet.base[idx][None, :] + np.array(shift)[None, :] + meet.noise[:, idx] if len(idx) \
                else np.zeros((meet.sims, 0))
            self.opp[e] = (marks, np.array([meet.tix.get(team[i], -1) for i in idx], int))

    def focal_marks(self, plan, e):
        m = self.m
        if tp.is_relay_event(e):
            lu = plan.rel.get(e)
            i = m.ix.get((str(('relay', self.focal)), e))
            if not lu or i is None:
                return np.zeros((m.sims, 0))
            loads = {a: load_cost(plan.events_of(a), m.order) for a in lu}
            return (m.base[i] + m.relay_shift(self.focal, e, lu, loads) + m.noise[:, i])[:, None]
        cols = []
        for a, evs in plan.ind.items():
            if e in evs:
                i = m.ix[(a, e)]
                c = load_cost(plan.events_of(a), m.order)[e] - m.avg_load.get(e, 0.0)
                cols.append(m.base[i] + c + m.noise[:, i])
        return np.stack(cols, 1) if cols else np.zeros((m.sims, 0))

    def event_points(self, plan, e, sig):
        """sims x teams points in event e; cached by the focal entrants' signature."""
        k = (e, sig)
        if k in self.cache:
            return self.cache[k]
        om, ot = self.opp[e]
        fm = self.focal_marks(plan, e)
        marks = np.concatenate([om, self.m.cleared(e, fm)], 1)
        tid = np.concatenate([ot, np.full(fm.shape[1], self.fi)])
        sims, n = marks.shape
        pts = np.zeros((sims, len(self.m.teams) + 1))
        L = min(len(self.m.table), n)
        if L:
            order = np.argsort(marks, axis=1)[:, :L]
            ar = np.arange(sims)
            for p in range(L):
                col = order[:, p]
                ok = np.isfinite(marks[ar, col])                      # inf: not entered in that sim
                np.add.at(pts, (ar[ok], tid[col[ok]]), self.m.table[p])     # -1 (no team) lands in the last column
        pts = pts[:, :-1]
        if len(self.cache) > 20000:
            self.cache.clear()
        self.cache[k] = pts
        return pts

    def sig(self, plan, e):
        """What the focal team's points in e depend on: its entrants there and their loads."""
        if tp.is_relay_event(e):
            lu = plan.rel.get(e)
            return ('R', tuple(sorted((a, tuple(sorted(plan.events_of(a)))) for a in lu)) if lu else ())
        return tuple(sorted((a, tuple(sorted(plan.events_of(a)))) for a, evs in plan.ind.items() if e in evs))

    def total(self, plan):
        return sum(self.event_points(plan, e, self.sig(plan, e)) for e in self.m.events)


def objective(pts, fi, kind='points'):
    if kind == 'points':
        return float(pts[:, fi].mean())
    noise = np.random.default_rng(3).random(pts.shape) * 1e-6
    rank = (-(pts + noise)).argsort(1).argsort(1)[:, fi]
    if kind == 'win':
        return float((rank == 0).mean()) + 1e-4 * float(pts[:, fi].mean())
    if kind == 'top3':
        return float((rank < 3).mean()) + 1e-4 * float(pts[:, fi].mean())
    raise ValueError(kind)


class Optimizer:
    """Best-improvement local search over a team's entries."""

    def __init__(self, field, kind='points', eps=0.02, available=None, fix_relays=False, force=(), forbid=()):
        """available: athletes who may be entered (default: anyone with a row);
        fix_relays: keep the starting plan's relays and lineups as they are;
        force / forbid: (athlete, event) pairs that must / must not be in the
        plan (a relay event: on its lineup)."""
        self.force, self.forbid = set(force), set(forbid)
        self.f = field
        self.m = field.m
        self.kind = kind
        self.eps = eps if kind == 'points' else 0.002
        m = self.m
        team = m.rows.team.values
        ok = (lambda a: True) if available is None else (lambda a: a in available)
        self.ath = sorted({a for a, t, r in zip(m.rows.aid.values, team, m.rows.relay.values)
                           if t == field.focal and not r and ok(a)})
        self.elig = {a: [e for e in m.events if m.eligible(a, e)] for a in self.ath}
        self.relays = [] if fix_relays else \
            [e for e in m.events if tp.is_relay_event(e) and (str(('relay', field.focal)), e) in m.ix]
        self.pool = {e: {a: g for a, g in m.leg_pool.get((field.focal, e), {}).items() if ok(a)} for e in self.relays}
        self.n_eval = 0

    def score(self, plan):
        self.n_eval += 1
        return objective(self.f.total(plan), self.f.fi, self.kind)

    def feasible(self, plan):
        m = self.m
        cnt = collections.Counter(e for evs in plan.ind.values() for e in evs)
        if any(k > m.limit[e] for e, k in cnt.items()):
            return False
        if any(e in plan.events_of(a) for a, e in self.forbid) or \
                any(e not in plan.events_of(a) for a, e in self.force):
            return False
        return all(plan.load(a) <= m.cap for a in plan.athletes())

    def best_lineup(self, plan, e, exclude=()):
        """Fastest four by leg gap among runners with room."""
        cands = sorted((g, a) for a, g in self.pool[e].items()
                       if a not in exclude and (a, e) not in self.forbid and plan.load(a) < self.m.cap)
        return tuple(a for _, a in cands[:4]) if len(cands) >= 4 else None

    def moves(self, plan):
        m = self.m
        cnt = collections.Counter(e for evs in plan.ind.values() for e in evs)
        for a in self.ath:
            mine = plan.ind.get(a, set())
            room = plan.load(a) < m.cap
            for e in self.elig[a]:
                if e in mine:
                    p = plan.copy(); p.ind[a].discard(e); yield ('drop', a, e), p
                    for e2 in self.elig[a]:
                        if e2 not in mine and cnt[e2] < m.limit[e2]:
                            p = plan.copy(); p.ind[a].discard(e); p.ind[a].add(e2); yield ('swap', a, e, e2), p
                elif room and cnt[e] < m.limit[e]:
                    p = plan.copy(); p.ind.setdefault(a, set()).add(e); yield ('add', a, e), p
        for e in self.relays:
            lu = plan.rel.get(e)
            if lu:
                p = plan.copy(); p.rel.pop(e); yield ('drop relay', e), p
                for k, out in enumerate(lu):
                    for a in self.pool[e]:
                        if a in lu:
                            continue
                        if plan.load(a) < m.cap:
                            p = plan.copy(); p.rel[e] = lu[:k] + (a,) + lu[k + 1:]; yield ('leg', e, out, a), p
                        # a runner at the cap gives up one individual event for the leg
                        elif plan.load(a) == m.cap:
                            for e2 in plan.ind.get(a, ()):
                                p = plan.copy(); p.ind[a].discard(e2); p.rel[e] = lu[:k] + (a,) + lu[k + 1:]
                                yield ('event->leg', e, out, a, e2), p
                    # the runner leaving takes an individual event instead
                    for e2 in self.elig.get(out, ()):
                        if e2 in plan.ind.get(out, ()) or cnt[e2] >= m.limit[e2]:
                            continue
                        sub = [a for a in sorted(self.pool[e], key=self.pool[e].get)
                               if a not in lu and plan.load(a) < m.cap]
                        if sub:
                            p = plan.copy(); p.rel[e] = lu[:k] + (sub[0],) + lu[k + 1:]
                            p.ind.setdefault(out, set()).add(e2)
                            yield ('leg->event', e, out, sub[0], e2), p
            else:
                lu = self.best_lineup(plan, e)
                if lu:
                    p = plan.copy(); p.rel[e] = lu; yield ('add relay', e), p

    def run(self, start, max_steps=200):
        cur = start.copy()
        cur_s = self.score(cur)
        hist = []
        for _ in range(max_steps):
            best = None
            for mv, p in self.moves(cur):
                if not self.feasible(p):
                    continue
                s = self.score(p)
                if best is None or s > best[0]:
                    best = (s, mv, p)
            if best is None or best[0] <= cur_s + self.eps:
                break
            cur_s, mv, cur = best
            hist.append((mv, cur_s))
        return cur, cur_s, hist


def likely_plan(meet, focal, available=None):
    """The entry model's likeliest entries for a team: each relay it more
    likely runs than not, on it the four likeliest legs; then each athlete's
    likelier-than-not events, likeliest first, while under the cap and the
    event limit."""
    r = meet.rows
    ok = (lambda a: True) if available is None else (lambda a: a in available)
    plan = Plan()
    for i in np.flatnonzero((r.team.values == focal) & r.relay.values.astype(bool) & (r.pent.values >= 0.5)):
        e = r.event.values[i]
        lg = meet.legs[(meet.legs.team == focal) & (meet.legs.event == e)].sort_values('pleg', ascending=False)
        lu = tuple(a for a in lg.aid.values if ok(a) and not a.startswith('?')
                   and plan.load(a) < meet.cap)[:4]
        if len(lu) == 4:
            plan.rel[e] = lu
    cnt = collections.Counter()
    ind = r[(r.team.values == focal) & ~r.relay.values.astype(bool) & (r.pent.values >= 0.5)]
    for a, e in zip(*[ind.sort_values('pent', ascending=False)[c].values for c in ('aid', 'event')]):
        if ok(a) and plan.load(a) < meet.cap and cnt[e] < meet.limit[e]:
            plan.ind.setdefault(a, set()).add(e)
            cnt[e] += 1
    return plan


def limits_of(truth):
    """{event: the most entrants any one team had} at a meet."""
    per = collections.Counter()
    for ev, rs in truth['events'].items():
        if not tp.is_relay_event(ev):
            for r in rs:
                if r['unit'] and r['aid']:
                    per[(r['unit'], ev)] += 1
    out = collections.defaultdict(lambda: 1)
    for (u, e), k in per.items():
        out[e] = max(out[e], k)
    return dict(out)


def actual_plan(meet, focal):
    team = meet.rows.team.values
    ind = {}
    for a, evs in meet.ind_true.items():
        mine = {e for e in evs if (a, e) in meet.ix and team[meet.ix[(a, e)]] == focal}
        if mine:
            ind[a] = mine
    rel = {e: lu for (u, e), lu in meet.rel_true.items() if u == focal and lu}
    return Plan(ind, rel)


# ---------------------------------------------------------------------------
# Live: suggested entries for a coming meet
# ---------------------------------------------------------------------------
#
#   python3 backend/track_entries.py meets --year 2027
#   python3 backend/track_entries.py suggest --meet 2027-Indoor-state-B-Girls [--plan entries.txt]
#        [--scratch NAME ...] [--force NAME=EVENT ...] [--forbid NAME=EVENT ...] [--relays-fixed]
#
# A plan file is one line per athlete or relay, '#' starts a comment:
#   Jane Doe: 55, 200, LJ
#   4x200: Jane Doe, Amy Smith, Kay Lee, Bo Diaz
# Events can be short (55, 55H, mile, 2 mile, 4x8, HJ, shot); names are
# matched to the team's athletes (full name, else a unique last or first name).

import os
import pickle
import re
import sys

TEAM = 'me-hs-gsa'
LIVE_DIR = os.path.join(tp.CACHE_DIR, 'entries')
LIVE_SIMS, CHECK_SIMS = 1500, 4000


def _stamp():
    p = os.path.join(tp.CACHE_DIR, 'athletes.pkl')
    return f'{int(os.path.getmtime(p))}' if os.path.exists(p) else '0'


def live_inputs(meet_id, asof, quiet=False):
    """The predictor's rows for one coming meet (results before asof), cached
    by meet, day and dataset: {pred, legs, table, events, lines, limits, z,
    names, cutoff, avg_load}."""
    os.makedirs(LIVE_DIR, exist_ok=True)
    tp.ensure_dataset()
    path = os.path.join(LIVE_DIR, f'{meet_id}_{asof}_{_stamp()}.pkl')
    if os.path.exists(path):
        with open(path, 'rb') as f:
            return pickle.load(f)
    year = int(meet_id[:4])
    if not quiet:
        print(f'predicting {meet_id} from results before {asof} (a few minutes; cached after)', file=sys.stderr)
    out, model = tp.predict_season(year, asof, sims=1, quiet=True, only={meet_id})
    if not out:
        raise SystemExit(f'no prediction for {meet_id} as of {asof}: not a coming championship, '
                         f'or no meet of the season yet among its teams')
    o = out[0]
    fz, tr = tp._G['fz'], tp._G['tr']
    nm = {str(k): v for k, v in fz.s.name.items()}
    pred = o['pred'].drop(columns=['win', 'top3', 'exp_pts', 'entered'], errors='ignore')
    pred['aid'] = pred.aid.astype(str)
    legs = o['legs'].copy() if o['legs'] is not None else None
    if legs is not None:
        legs['aid'] = legs.aid.astype(str)
    limits = limits_of(o['last_truth'])
    if o['held']:
        for e, k in limits_of(tr[meet_id]).items():
            limits[e] = max(limits.get(e, 1), k)
    d = dict(pred=pred, legs=legs, table=o['table'], events=sorted(set(pred.event)), lines=o['lines'],
             limits=limits, z=model.z_for(meet_id), cutoff=o['cutoff'],
             names={a: nm.get(a, a) for a in set(pred.aid) | (set(legs.aid) if legs is not None else set())},
             avg_load=mean_load(tr, tp.event_order))
    with open(path, 'wb') as f:
        pickle.dump(d, f, protocol=pickle.HIGHEST_PROTOCOL)
    return d


def live_meet(meet_id, d, sims, seed):
    return Meet(meet_id, d['pred'], d['legs'] if d['legs'] is not None else d['pred'].iloc[:0][['team', 'event', 'aid']],
                None, *d['z'], sims=sims, seed=seed, avg_load=d['avg_load'],
                events=d['events'], table=d['table'], limit=d['limits'], line=d['lines'])


# -- reading what a coach types ---------------------------------------------

def _squash(t):
    return re.sub(r'[^a-z0-9]', '', t.lower())


def event_aliases(events):
    al = {}
    hurdles = [e for e in events if 'Hurdles' in e]
    for e in events:
        el = e.lower()
        al[_squash(e)] = e
        m = re.match(r'4x(\d+)', el)
        if m:
            for k in (f'4x{m.group(1)}', f'4x{m.group(1)[0]}', f'{m.group(1)}relay'):
                al[k] = e
            continue
        m = re.match(r'(\d+) meter (dash|run|race walk)', el)
        if m:
            al[m.group(1) + ('walk' if 'walk' in el else '')] = e
        m = re.match(r'(\d+) meter hurdles', el)
        if m:
            for k in (f'{m.group(1)}h', f'{m.group(1)}mh', f'{m.group(1)}hurdles'):
                al[k] = e
            if len(hurdles) == 1:
                al['hurdles'] = al['h'] = e
        if el == '1 mile run':
            for k in ('mile', '1mile', 'onemile', '1600'):
                al.setdefault(k, e)
        if el == '2 mile run':
            for k in ('2mile', 'twomile', '3200'):
                al.setdefault(k, e)
        if tp.is_field(e):
            w = el.split()
            al[w[0][0] + w[1][0]] = e          # hj, lj, tj, pv, sp, dt, jt
            al[w[0]] = e                        # high, long, triple, pole, shot, discus, javelin
    return al


def parse_event(text, aliases):
    e = aliases.get(_squash(text))
    if e is None:
        raise SystemExit(f"event '{text}' is not one of this meet's (try 55, 55H, mile, 4x8, HJ, shot)")
    return e


class Roster:
    """The focal team's athletes, matched by name."""

    def __init__(self, aids, names):
        self.names = {a: names.get(a, a) for a in aids}
        self.by_key = collections.defaultdict(list)
        for a, n in self.names.items():
            w = re.findall(r'[a-z]+', (n or '').lower())
            self.by_key[('full', tp.name_key(n))].append(a)
            if w:
                self.by_key[('last', w[-1])].append(a)
                self.by_key[('first', w[0])].append(a)

    def find(self, text):
        w = re.findall(r'[a-z]+', text.lower())
        for k in (('full', tp.name_key(text)), ('last', w[-1] if w else ''), ('first', w[0] if w else '')):
            hit = self.by_key.get(k, [])
            if len(hit) == 1:
                return hit[0]
            if len(hit) > 1 and k[0] == 'full':
                break
        raise SystemExit(f"no single athlete on the team matches '{text}'")

    def name(self, a):
        return self.names.get(a, a)


def read_plan(path, roster, aliases):
    plan = Plan()
    for raw in open(path, encoding='utf-8'):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        if ':' not in line:
            raise SystemExit(f"plan line without 'name: events': {line}")
        head, rest = (x.strip() for x in line.split(':', 1))
        items = [x.strip() for x in re.split(r'[,;]', rest) if x.strip()]
        ev = aliases.get(_squash(head))
        if ev and tp.is_relay_event(ev):
            plan.rel[ev] = tuple(roster.find(x) for x in items)
        else:
            plan.ind.setdefault(roster.find(head), set()).update(parse_event(x, aliases) for x in items)
    return plan


def pairs(specs, roster, aliases):
    out = []
    for s in specs or ():
        if '=' not in s:
            raise SystemExit(f"'{s}': write NAME=EVENT")
        n, e = s.split('=', 1)
        out.append((roster.find(n), parse_event(e, aliases)))
    return out


# -- the advice ------------------------------------------------------------

def entrant_points(field, plan, e):
    """[(focal entrant: athlete id or 'relay', expected points)] in event e."""
    m = field.m
    om, ot = field.opp[e]
    fm = field.focal_marks(plan, e)
    who = ['relay'] if tp.is_relay_event(e) else [a for a, evs in plan.ind.items() if e in evs]
    if not fm.shape[1]:
        return []
    marks = np.concatenate([om, m.cleared(e, fm)], 1)
    sims = marks.shape[0]
    pts = np.zeros((sims, fm.shape[1]))
    order = np.argsort(marks, axis=1)[:, :min(len(m.table), marks.shape[1])]
    ar = np.arange(sims)
    for p in range(order.shape[1]):
        col = order[:, p]
        ok = np.isfinite(marks[ar, col]) & (col >= om.shape[1])
        np.add.at(pts, (ar[ok], col[ok] - om.shape[1]), m.table[p])
    return list(zip(who, pts.mean(0)))


def fit_constraints(plan, meet, force, forbid):
    """The plan with forbidden entries out and forced ones in (an athlete
    over the cap gives up their likeliest-to-be-dropped other event)."""
    p = plan.copy()
    for a, e in forbid:
        if tp.is_relay_event(e) and a in p.rel.get(e, ()):
            p.rel.pop(e)
        p.ind.get(a, set()).discard(e)
    for a, e in force:
        if tp.is_relay_event(e):
            if a not in p.rel.get(e, ()):
                lu = list(p.rel.get(e, ()))
                p.rel[e] = tuple(lu[:3] + [a]) if len(lu) >= 4 else tuple(lu + [a])
        else:
            p.ind.setdefault(a, set()).add(e)
        while p.load(a) > meet.cap:
            other = [x for x in p.ind.get(a, ()) if (a, x) not in force]
            if not other:
                break
            p.ind[a].discard(min(other, key=lambda x: meet.rows.pent.values[meet.ix[(a, x)]]))
    return p


def describe_move(mv, name):
    k = mv[0]
    if k == 'add':
        return f'add {name(mv[1])} to the {mv[2]}'
    if k == 'drop':
        return f'take {name(mv[1])} out of the {mv[2]}'
    if k == 'swap':
        return f'{name(mv[1])}: {mv[2]} -> {mv[3]}'
    if k == 'leg':
        return f'{mv[1]}: {name(mv[3])} runs for {name(mv[2])}'
    if k == 'event->leg':
        return f'{mv[1]}: {name(mv[3])} runs for {name(mv[2])} (gives up the {mv[4]})'
    if k == 'leg->event':
        return f'{mv[1]}: {name(mv[3])} runs for {name(mv[2])}, who enters the {mv[4]}'
    if k == 'add relay':
        return f'enter the {mv[1]}'
    if k == 'drop relay':
        return f'scratch the {mv[1]}'
    return str(mv)


def summary(field, plan):
    p = field.total(plan)
    fi = field.fi
    noise = np.random.default_rng(1).random(p.shape) * 1e-6
    rank = (-(p + noise)).argsort(1).argsort(1)[:, fi]
    return dict(pts=p[:, fi].mean(), p10=np.percentile(p[:, fi], 10), p90=np.percentile(p[:, fi], 90),
                win=(rank == 0).mean(), top3=(rank < 3).mean(), all=p.mean(0))


def suggest(meet_id, team=TEAM, asof=None, plan_path=None, scratch=(), force=(), forbid=(), fix_relays=False,
            kind='points', out=sys.stdout):
    from datetime import date
    asof = asof or date.today().isoformat()
    d = live_inputs(meet_id, asof)
    m = live_meet(meet_id, d, LIVE_SIMS, seed=5)
    if team not in m.tix:
        raise SystemExit(f'{team} has no athletes in the prediction for {meet_id}')
    rows = m.rows
    mine = rows[(rows.team == team) & ~rows.relay.astype(bool)]
    legs_mine = m.legs[m.legs.team == team] if len(m.legs) else m.legs
    roster = Roster(set(mine.aid) | set(legs_mine.aid), d['names'])
    al = event_aliases(m.events)
    out_ = {roster.find(n) for n in scratch or ()}
    force, forbid = pairs(force, roster, al), pairs(forbid, roster, al)
    avail = set(roster.names) - out_
    f = Field(m, team, 'drawn')
    starts = {'likely': likely_plan(m, team, available=avail)}
    if plan_path:
        starts['yours'] = read_plan(plan_path, roster, al)
        bad = [(a, e) for a, evs in starts['yours'].ind.items() for e in evs if (a, e) not in m.ix]
        for a, e in bad:
            print(f'note: {roster.name(a)} has no {e} mark to go on; left out of your plan', file=out)
            starts['yours'].ind[a].discard(e)
    best = None
    for nm, st in starts.items():
        st = fit_constraints(st, m, force, forbid)
        starts[nm] = st
        opt = Optimizer(f, kind=kind, available=avail, fix_relays=fix_relays, force=force, forbid=forbid)
        plan, s, hist = opt.run(st)
        if best is None or s > best[1] + 1e-9:
            best = (plan, s, hist, nm)
    plan, _, hist, start_name = best
    base_name = 'yours' if plan_path else 'likely'
    if start_name != base_name:
        # the moves from the coach's plan: run again from it, then list what differs
        opt = Optimizer(f, kind=kind, available=avail, fix_relays=fix_relays, force=force, forbid=forbid)
        _, _, hist = opt.run(starts[base_name])
    # judged on fresh simulated meets (rivals and marks drawn anew)
    chk = live_meet(meet_id, d, CHECK_SIMS, seed=77)
    fc = Field(chk, team, 'drawn')
    s_base, s_best = summary(fc, starts[base_name]), summary(fc, plan)
    name = roster.name
    w = lambda *a: print(*a, file=out)  # noqa: E731
    w(f"{meet_id}  {team}  results before {d['cutoff']}  (rivals' entries drawn from the entry model)")
    lbl = 'your plan' if plan_path else 'likely entries'
    w(f"  {lbl:16} {s_base['pts']:5.1f} pts (80%: {s_base['p10']:.0f}-{s_base['p90']:.0f})  "
      f"win {100 * s_base['win']:3.0f}%  top 3 {100 * s_base['top3']:3.0f}%")
    w(f"  {'suggested':16} {s_best['pts']:5.1f} pts (80%: {s_best['p10']:.0f}-{s_best['p90']:.0f})  "
      f"win {100 * s_best['win']:3.0f}%  top 3 {100 * s_best['top3']:3.0f}%")
    riv = sorted(((v, t) for t, v in zip(chk.teams, s_best['all']) if t != team), reverse=True)[:4]
    w('  rivals: ' + ', '.join(f"{t.replace('me-hs-', '')} {v:.0f}" for v, t in riv))
    if hist:
        w(f'\nchanges from {lbl}, expected points each (on the optimizer\'s own simulated meets):')
        prev = Optimizer(f, kind=kind).score(starts[base_name])
        for mv, s in hist:
            w(f'  {s - prev:+5.2f}  {describe_move(mv, name)}')
            prev = s
    else:
        w(f'\nno change to {lbl} gains {Optimizer(f).eps:.2f}+ points')
    w('\nsuggested entries (predicted mark, expected points):')
    base = starts[base_name]
    for e in sorted(m.events, key=lambda x: m.order.get(x, 99)):
        ep = dict(entrant_points(fc, plan, e))
        if tp.is_relay_event(e):
            lu = plan.rel.get(e)
            was = base.rel.get(e)
            if not lu and not was:
                continue
            i = m.ix.get((str(('relay', team)), e))
            mk = tp.mark_str(m.base[i] + m.relay_shift(team, e, lu, {a: load_cost(plan.events_of(a), m.order) for a in lu}), e) \
                if lu and i is not None else ''
            txt = ', '.join(name(a) for a in lu) if lu else '(not entered)'
            chg = '' if tuple(lu or ()) == tuple(was or ()) else '   was: ' + (', '.join(name(a) for a in was) if was else 'not entered')
            w(f"  {e:20} {txt}  {mk}  {ep.get('relay', 0):.1f}{chg}")
            continue
        now = sorted(a for a, evs in plan.ind.items() if e in evs)
        was = sorted(a for a, evs in base.ind.items() if e in evs)
        if not now and not was:
            continue
        parts = []
        for a in now:
            i = m.ix[(a, e)]
            c = load_cost(plan.events_of(a), m.order)[e] - m.avg_load.get(e, 0.0)
            parts.append(f"{'+' if a not in was else ''}{name(a)} {tp.mark_str(m.base[i] + c, e)} ({ep.get(a, 0):.1f})")
        parts += [f'-{name(a)}' for a in was if a not in now]
        w(f"  {e:20} " + '; '.join(parts))
    w('\nper athlete: ' + '; '.join(f"{name(a)} {len(plan.events_of(a))}" for a in sorted(plan.athletes(), key=name)))
    return plan, s_base, s_best


# ---------------------------------------------------------------------------
# Qualify: which events are worth getting a mark in before a conference meet
# ---------------------------------------------------------------------------
#
#   python3 backend/track_entries.py qualify --meet 2027-Indoor-emitl-Small-Girls [--asof DAY]
#
# At a conference championship an athlete may enter an individual event only
# with a mark in it this season (James, 2026-12-02; EMITL Small 2019-2026: 1 of
# 834 running and 0 of 541 field finishers had none). Relays need no mark (72 of
# 412 EMITL Small legs had not run that relay before that season). So the
# regular season decides which places a team can fill. For every athlete and
# individual event without a mark this season, this scores the entries with
# that event open to them (re-searched from the best entries without it),
# against rivals drawn from the entry model, and lists the events worth a try.
#
# A try-out's mark: the predictor's conversion from the athlete's best source
# (this season, else earlier with 3%/year drift) plus a bias and spread by
# target and source event group (TRYOUT_BY, else TRYOUT by target). Measured
# 2026-12-02 on 14,342 athletes' first indoor marks in a new event (2015-2026,
# season best in the new event vs the conversion from that season's earlier
# marks): a sprinter's first shot put lands 12% short of the conversion, a
# first pole vault 8%, a sprinter's first 2 mile 3% slow; a distance runner's
# new distance event lands on it. Owen's Predictor (predictor.json.gz lines,
# best source by its spread) is printed beside each try-out as a check.
# Re-measured 2026-12-14 with its same-school-year lines (17,568 try-outs,
# 2015-2026: each athlete's first indoor season in an event with marks in
# other events before it; lines refit without the try-out's school year):
# median error 3.48% for Owen's and for the conversion (2.75 vs 2.80% from
# the same event group, 5.01 vs 4.79% from another); the all-time-best lines
# it replaced had 3.59%. An athlete with the event in an earlier season (not
# a try-out) keeps the predictor's own estimate.
#
# Field sizes: the entry model's chances, summed, run small at EMITL Small
# (2019-2026, held-out fits: -2.3 entrants per event on Dec 20, -1.2 Jan 10,
# -0.75 the eve), which would make free places look commoner than they are.
# Halfway between that and the median at past editions, plus 0.5, was closest
# (mean abs error 1.52 entrants on Jan 10, 1.37 the eve, vs 1.84 for history
# alone; thin events, under the scoring places, called right 86% vs 80%). The
# rivals' entry chances in each event are scaled to that size.
TRYOUT = {
    '55 Meter Dash': (0.000, 0.048), '200 Meter Dash': (-0.003, 0.050), '400 Meter Dash': (0.003, 0.049),
    '800 Meter Run': (0.008, 0.063), '1 Mile Run': (0.007, 0.057), '2 Mile Run': (0.000, 0.062),
    '55 Meter Hurdles': (0.037, 0.086), 'High Jump': (0.032, 0.068), 'Long Jump': (0.018, 0.122),
    'Triple Jump': (0.017, 0.082), 'Pole Vault': (0.084, 0.121), 'Shot Put': (0.100, 0.165)}
# (target group, source group): (bias, sd), log units; groups of 30+ try-outs
TRYOUT_BY = {
    ('distance', 'distance'): (-0.005, 0.050), ('distance', 'sprint'): (0.030, 0.077),
    ('hurdles', 'LJ'): (0.038, 0.075), ('hurdles', 'TJ'): (0.042, 0.091), ('hurdles', 'sprint'): (0.030, 0.085),
    ('HJ', 'distance'): (0.023, 0.058), ('HJ', 'hurdles'): (0.015, 0.076), ('HJ', 'LJ'): (0.038, 0.064),
    ('HJ', 'TJ'): (0.030, 0.065), ('HJ', 'sprint'): (0.030, 0.071),
    ('LJ', 'distance'): (0.072, 0.159), ('LJ', 'hurdles'): (-0.009, 0.098), ('LJ', 'SP'): (0.113, 0.173),
    ('LJ', 'TJ'): (-0.010, 0.087), ('LJ', 'sprint'): (0.014, 0.119),
    ('PV', 'distance'): (0.083, 0.123), ('PV', 'sprint'): (0.080, 0.122),
    ('SP', 'distance'): (0.075, 0.182), ('SP', 'hurdles'): (0.068, 0.160), ('SP', 'HJ'): (0.044, 0.134),
    ('SP', 'LJ'): (0.142, 0.185), ('SP', 'TJ'): (0.082, 0.149), ('SP', 'sprint'): (0.116, 0.164),
    ('TJ', 'hurdles'): (0.037, 0.087), ('TJ', 'HJ'): (0.031, 0.067), ('TJ', 'LJ'): (0.004, 0.080),
    ('TJ', 'sprint'): (0.028, 0.085),
    ('sprint', 'distance'): (0.006, 0.051), ('sprint', 'hurdles'): (-0.001, 0.048), ('sprint', 'HJ'): (0.020, 0.056),
    ('sprint', 'LJ'): (0.002, 0.048), ('sprint', 'SP'): (0.048, 0.093), ('sprint', 'TJ'): (0.009, 0.054),
    ('sprint', 'sprint'): (-0.005, 0.042)}
FIELD_PAD = 0.5
OWEN_APART = 0.05          # log units
SCREEN = 14                # pairs searched in full after a one-move screen


def champ_of(meet_id):
    """(the championship, its past editions newest first) for an id, held or coming."""
    champs = tp.load_champs()
    have = next((c for c in champs if c['id'] == meet_id), None)
    key = meet_id[5:]
    year = int(meet_id[:4])
    past = sorted((c for c in champs if c['id'][5:] == key and c['year'] < year), key=lambda c: -c['year'])
    if have is None:
        if not past:
            raise SystemExit(f'no edition of {key} on file')
        have = tp.next_edition(past[0], year)
    return have, past


_OWEN = {}


def owen_estimate(g, ev, srcs):
    """Owen's Predictor: (log mark, source event) from the line with the
    smallest spread among the athlete's source events {event: log mark}."""
    import gzip
    import json
    import math
    if not _OWEN:
        p = os.path.join(tp.BASE, 'ui', 'public', 'data', 'predictor.json.gz')
        if not os.path.exists(p):
            return None
        d = json.load(gzip.open(p))
        pts = {e: {(i, y): v for i, y, v in rows} for e, rows in d['events'].items()}   # athlete-seasons
        for k, f in d['fits'].items():
            if not k.startswith('Indoor '):
                continue
            yev, xev = k.split('|')
            both = pts[xev].keys() & pts[yev].keys()
            r = [math.log(pts[yev][i] / (f['intercept'] + f['slope'] * pts[xev][i])) for i in both
                 if f['intercept'] + f['slope'] * pts[xev][i] > 0]
            _OWEN[k] = (f, float(np.std(r)) if len(r) > 20 else None)
    best = None
    for x, p in srcs.items():
        f, sd = _OWEN.get(f'Indoor {g} {ev}|Indoor {g} {x}', (None, None))   # indoor lines only
        if f is None or sd is None:
            continue
        v = math.exp(-p) if tp.is_field(x) else math.exp(p)
        y = f['intercept'] + f['slope'] * v
        if y > 0 and (best is None or sd < best[0]):
            best = (sd, -math.log(y) if tp.is_field(ev) else math.log(y), x)
    return best[1:] if best else None


def _group(ev):
    f = tp.FAMILY.get(ev)
    if f in ('short', '200', '400'):
        return 'sprint'
    if f in tp.DISTANCE_FAMILIES:
        return 'distance'
    return f if f in ('hurdles', 'HJ', 'LJ', 'TJ', 'PV', 'SP') else None


def tryout_mark(fz, aid, g, ev, year, cutoff, champ_date):
    """(log mark, spread, source block, source event, Owen's (log mark, source)
    or None) for an athlete's first try at an event, or None."""
    slots = tp.slots_for(year, 'I')
    tkey = ('I', ev)
    best = None
    for blk in slots:
        lookup = {sk: v for sk, v, _ in fz.sources(aid, blk, cutoff)}
        # the predictor's pick (Featurizer.estimate): the lowest-sigma conversion on hand
        if tkey in lookup:      # ran it in an earlier season
            hit = (tkey, lookup[tkey], 0.0)
        else:
            hit = next(((sk, a + b * lookup[sk], sig) for sk, a, b, sig in fz.conv.get((g, tkey), ())
                        if sk in lookup), None)
        if hit is None:
            continue
        age = max(0, tp._days(min(tp._block_mid(blk), cutoff), champ_date)) / 365.0 if blk != slots[0] else 0.0
        cost = hit[2] ** 2 + (tp.DRIFT * age) ** 2
        if best is None or cost < best[0]:
            best = (cost, hit[1], age, blk, hit[0][1])
    if best is None:
        return None
    if best[4] == ev:
        bias, sd = 0.0, TRYOUT_BY.get((_group(ev), _group(ev)), (0.0, 0.05))[1]
    else:
        bias, sd = TRYOUT_BY.get((_group(ev), _group(best[4])), TRYOUT.get(ev, (0.0, 0.1)))
    cur = {sk[1]: v for sk, v, _ in fz.sources(aid, slots[0], cutoff) if sk[0] == 'I'}
    ow = owen_estimate(g, ev, cur)
    mark = best[1] + bias
    if ow and abs(ow[0] - mark) > OWEN_APART:
        # 2015-2026 try-outs where Owen's line and the conversion (bias applied)
        # were 5%+ apart (17%): the conversion's errors spread 12% instead of 6%,
        # and the mark landed toward Owen's either way (2.9% slower than the
        # conversion where Owen's was slower, 4.7% faster where it was faster,
        # medians). Halfway to Owen's: median error 3.46 -> 3.33% over all
        # try-outs, 6.63 -> 5.42% on these (2015-2020 and 2021-2026 alike).
        # It replaced +1.5% where Owen's was slower, nothing where faster.
        sd = max(sd, 0.12)
        mark += 0.5 * (ow[0] - mark)
    return mark, float(np.hypot(sd, tp.DRIFT * best[2])), best[3], best[4], ow


def qualify(meet_id, team=TEAM, asof=None, out=sys.stdout, screen=SCREEN):
    from datetime import date
    asof = asof or date.today().isoformat()
    d = live_inputs(meet_id, asof)
    champ, past = champ_of(meet_id)
    if champ['kind'] == 'state':
        raise SystemExit('qualify is for conference meets (state meets have qualifying lines)')
    fz = tp._G.get('fz') or tp.setup()[0]
    tr = tp._G.get('tr') or tp.truths(fz.s, tp.load_champs())
    g, year, cutoff = champ['gender'], champ['year'], d['cutoff']
    pred = d['pred'].copy()
    events = d['events']
    have = {(a, e): i for i, (a, e) in enumerate(zip(pred.aid.values, pred.event.values))}
    # the indoor team: athletes with a mark this indoor season (before the
    # season starts, last winter's, still in school)
    roster = fz.candidates(champ, {team}, cutoff)
    for blk in ((year, 'I'), (year - 1, 'I')):
        on = {a for a in roster if fz.sources(a, blk, cutoff)}
        if on:
            roster = on
            break
    mine = pred[(pred.team == team) & ~pred.relay.astype(bool)]
    if not len(mine):
        raise SystemExit(f'{team} has no athletes in the prediction for {meet_id}')
    template = mine.iloc[0]
    names = dict(d['names'])
    extra, info, add = set(), {}, []
    for aid in sorted(roster, key=str):
        a = str(aid)
        names.setdefault(a, fz.s.name.get(aid, a))
        for ev in events:
            if tp.is_relay_event(ev) or ev not in TRYOUT:
                continue
            i = have.get((a, ev))
            if i is not None and pred.cur_same_n.values[i] >= 1:
                continue
            if i is not None:       # the predictor's own estimate (an event from an earlier season)
                cur = {sk[1]: v for sk, v, _ in fz.sources(aid, (year, 'I'), cutoff) if sk[0] == 'I'}
                extra.add((a, ev))
                info[(a, ev)] = (pred['mean'].values[i], pred.scale.values[i], None, ev,
                                 owen_estimate(g, ev, cur))
                continue
            t = tryout_mark(fz, aid, g, ev, year, cutoff, champ['date'])
            if t is None:
                continue
            extra.add((a, ev))
            info[(a, ev)] = t
            r = template.copy()
            r['aid'], r['event'], r['mean'], r['scale'], r['pent'] = a, ev, t[0], t[1], 0.0
            r['cur_same_n'], r['sb'] = 0, np.nan
            add.append(r)
    if add:
        import pandas as pd
        pred = pd.concat([pred, pd.DataFrame(add)], ignore_index=True)
    dd = dict(d, pred=pred)
    m = live_meet(meet_id, dd, LIVE_SIMS, seed=5)
    # one team limit for every event: the most any team entered in one event
    top = max(d['limits'].values()) if d['limits'] else 1
    m.limit = collections.defaultdict(lambda: top)
    # jumps: below the opening height (the lowest height cleared, median of the last three editions) scores nothing
    for e in events:
        if e in ('High Jump', 'Pole Vault'):
            lows = [max(r['p'] for r in tr[c['id']]['events'][e]) for c in past[:3] if tr[c['id']]['events'].get(e)]
            if lows:
                m.opener[e] = float(np.median(lows))
    # field sizes: rivals' expected entrants vs the past editions'
    hist = {e: float(np.median([sum(1 for r in tr[c['id']]['events'].get(e, []) if r['unit'] != team)
                                for c in past])) if past else np.nan for e in events}
    team_v = m.rows.team.values
    ent = m.drawn()
    model_n = {e: float(ent[:, idx[team_v[idx] != team]].sum(1).mean())
               for e, idx in m.rows.groupby('event').indices.items()}
    target = {e: (hist[e] + model_n.get(e, 0.0)) / 2 + FIELD_PAD if hist[e] == hist[e] else model_n.get(e, 0.0)
              for e in events}
    # scaled up, chances top out at 1 and the event cap trims them: re-aim a few times
    m.entry_scale = {e: 1.0 for e in events if model_n.get(e, 0) > 0}
    got = model_n
    for _ in range(4):
        m.entry_scale = {e: float(np.clip(k * target[e] / max(got[e], 0.1), 0.5, 4.0)) for e, k in m.entry_scale.items()}
        m._drawn = None
        ent = m.drawn()
        got = {e: float(ent[:, idx[team_v[idx] != team]].sum(1).mean())
               for e, idx in m.rows.groupby('event').indices.items()}
    m._drawn = None
    f = Field(m, team, 'drawn')
    avail = {str(a) for a in roster} | set(mine.aid)
    opt = Optimizer(f, available=avail)
    base, base_s, _ = opt.run(likely_plan(m, team, available=avail))
    name = lambda a: names.get(a, a)  # noqa: E731
    w = lambda *x: print(*x, file=out)  # noqa: E731
    w(f"{meet_id}  {team}  results before {cutoff}")
    w(f"  best entries from current marks: {base_s:.1f} expected pts")
    # the events: field size and the points nobody scores
    w('\nfields (rival entrants: entry model / past editions -> aimed (drawn); places worth points nobody scores, expected):')
    for e in sorted(events, key=lambda x: m.order.get(x, 99)):
        pts = f.event_points(base, e, f.sig(base, e))
        free = float(m.table[:min(len(m.table), 99)].sum() - pts.sum(1).mean())
        flag = '  <- free points' if free >= 1 else ''
        w(f"  {e:20} {model_n.get(e, 0):4.1f} / {hist[e]:4.1f} -> {target[e]:4.1f} ({got.get(e, 0):4.1f} drawn)"
          f"   unscored {free:4.1f}{flag}")
    # screen: one move from the best entries
    gains = []
    for pair in sorted(extra):
        a, e = pair
        m.extra_ok = {pair}
        o = Optimizer(f, available=avail)
        best = 0.0
        p0 = base.copy()
        cands = []
        if p0.load(a) < m.cap:
            p = p0.copy(); p.ind.setdefault(a, set()).add(e); cands.append(p)
        for old in list(p0.ind.get(a, ())):
            p = p0.copy(); p.ind[a].discard(old); p.ind[a].add(e); cands.append(p)
        for p in cands:
            if o.feasible(p):
                best = max(best, o.score(p) - base_s)
        gains.append((best, pair))
    gains.sort(reverse=True)
    w('\nevents worth a mark this season (expected points gained at the meet, with entries re-searched):')
    rows = []
    for g1, pair in gains[:screen]:
        if g1 <= 0.05:
            break
        a, e = pair
        m.extra_ok = {pair}
        o = Optimizer(f, available=avail, force={pair})
        p = fit_constraints(base, m, {pair}, ())
        plan, s, _ = o.run(p)
        rows.append((s - base_s, pair, plan))
    m.extra_ok = set()
    for gain, (a, e), plan in sorted(rows, key=lambda x: -x[0]):
        mk, sd, blk, src_ev, ow = info[(a, e)]
        old = sorted(base.events_of(a) - plan.events_of(a))
        ep = dict(entrant_points(f, plan, e)).get(a, 0.0)
        gap = abs(ow[0] - mk) if ow else 0.0
        ow_txt = (f"; Owen's {tp.mark_str(ow[0], e)} from {ow[1]}" + (f' ({gap:.0%} apart: check)' if gap > OWEN_APART else '')
                  if ow else '')
        src = (' (predictor)' if blk is None else
               f" (from {src_ev}{'' if blk == (year, 'I') else f' {blk[1]} {blk[0]}'})")
        w(f"  {gain:+5.1f}  {name(a):24} {e:18} est {tp.mark_str(mk, e)}{src}{ow_txt}; scores {ep:.1f} there"
          + (f"; instead of {', '.join(old)}" if old else ''))
    if not rows:
        w('  none worth 0.05+ points')
    # all of them at once (several new entrants in one event share its places)
    m.extra_ok = {pair for _, pair, _ in rows}
    if len(rows) > 1:
        o = Optimizer(f, available=avail)
        plan, s, _ = o.run(base)
        new = sorted((name(a), e) for a, evs in plan.ind.items() for e in evs if (a, e) in m.extra_ok)
        w(f"\n  with all of these open: {s:.1f} pts ({s - base_s:+.1f}); "
          f"new events used: {', '.join(f'{n} {e}' for n, e in new) or 'none'}")
    m.extra_ok = set()
    return base_s, rows, f, base


def coming_meets(year, team=TEAM):
    """The championships the team went to at their last edition, named for `year`."""
    with open(os.path.join(tp.CACHE_DIR, 'truths.pkl'), 'rb') as f:
        tr = pickle.load(f)
    latest = {}
    for c in tp.load_champs():
        k = (c['season'], c['kind'], c.get('conference'), c['division'], c['gender'])
        if c['year'] < year and (k not in latest or c['year'] > latest[k]['year']):
            latest[k] = c
    out = []
    for c in latest.values():
        if c['year'] >= year - 2 and team in tp.champ_units(tr[c['id']]):
            out.append(tp.next_edition(c, year))
    return sorted(out, key=lambda c: c['date'])


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='Suggested championship entries for a team.')
    sub = ap.add_subparsers(dest='cmd')
    mp_ = sub.add_parser('meets', help="the team's coming championships")
    mp_.add_argument('--year', type=int, required=True, help='academic year, named by its spring (2027)')
    mp_.add_argument('--team', default=TEAM)
    sp = sub.add_parser('suggest', help='suggested entries for one meet')
    sp.add_argument('--meet', required=True, help='championship id, e.g. 2027-Indoor-state-B-Girls')
    sp.add_argument('--team', default=TEAM)
    sp.add_argument('--asof', help='use results before this day (default today)')
    sp.add_argument('--plan', help='your entries, to check and improve (see the file header)')
    sp.add_argument('--scratch', nargs='*', default=[], metavar='NAME', help='not available')
    sp.add_argument('--force', nargs='*', default=[], metavar='NAME=EVENT', help='must be entered')
    sp.add_argument('--forbid', nargs='*', default=[], metavar='NAME=EVENT', help='must not be entered')
    sp.add_argument('--relays-fixed', action='store_true', help='keep relays and lineups as in the plan')
    sp.add_argument('--goal', default='points', choices=['points', 'win', 'top3'])
    qp = sub.add_parser('qualify', help='events worth getting a mark in before a conference meet')
    qp.add_argument('--meet', required=True, help='championship id, e.g. 2027-Indoor-emitl-Small-Girls')
    qp.add_argument('--team', default=TEAM)
    qp.add_argument('--asof', help='use results before this day (default today)')
    a = ap.parse_args(argv)
    if a.cmd == 'meets':
        for c in coming_meets(a.year, a.team):
            print(f"{c['id']:34} {c['date']}{' (date estimated)' if c.get('estimated_date') else ''}")
    elif a.cmd == 'suggest':
        suggest(a.meet, a.team, a.asof, a.plan, a.scratch, a.force, a.forbid, a.relays_fixed, a.goal)
    elif a.cmd == 'qualify':
        qualify(a.meet, a.team, a.asof)
    else:
        ap.print_help()


if __name__ == '__main__':
    main()
