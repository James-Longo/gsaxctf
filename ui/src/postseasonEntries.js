// Which entries the Postseason Simulator gives each athlete (PerformanceList.jsx).
import { isDistanceEvent, parseMark, formatTime } from './utils.js'
import { RELAY_PREDICTOR_FITS } from './relayPredictorFits.js'

const base = (event) => event.replace(/^(Boys|Girls) /, '')

/** An event's place in the meet order `events` ('Boys 110m Hurdles' is the hurdles slot);
 * 99 when the meet has no such event. */
export function eventSlot(events, event) {
    const b = base(event)
    const i = events.indexOf(/^1[01]0m Hurdles$/.test(b) ? '100m/110m Hurdles' : b)
    return i < 0 ? 99 : i
}

/** The points each of `n` athletes tied at `rank` gets: the places they fill, shared evenly. */
export function tiePoints(table, rank, n = 1) {
    let sum = 0
    for (let i = rank - 1; i < rank - 1 + n; i++) sum += table[i] || 0
    return sum / n
}

/** Rank and points of each of one event's `results`, best first: ties share the points of the
 * places they fill, and marks tie by value ('7-6' and '7-06.00'). No rank for a mark that is
 * not one. `markOf(result)` is the mark to rank by. */
export function placePoints(results, markOf, table) {
    const values = results.map(r => parseMark(markOf(r))).map(p => p.valid ? p.value : null)
    const valid = values.filter(v => v != null)
    return values.map(v => {
        if (v == null) return { rank: null, pts: 0 }
        const rank = valid.indexOf(v) + 1
        return { rank, pts: tiePoints(table, rank, valid.lastIndexOf(v) + 2 - rank) }
    })
}

const SHORT_HURDLES = /^(55|100|110)m Hurdles$/, SHORT_DASH = /^(55|100)m Dash$/

/** Whether two individual events are run back to back: both running events with no other
 * individual running event between them in the meet order `events` (a relay between the two
 * gives no rest: the outdoor 1600 and 400 have only the 4x100 between them). Two doubles do
 * not count: the short hurdles into the dash, which costs no time (0.0 +/- 0.1% over 10,219
 * races) and is run as usual (48% of athletes who would score in both ran both), and the
 * race walk into the 1600 (few cases). */
export function backToBack(events, a, b) {
    const [x, y] = [base(a), base(b)]
    if ([x, y].some(e => isDistanceEvent(e) || /Race Walk/.test(e))) return false
    if ((SHORT_HURDLES.test(x) && SHORT_DASH.test(y)) || (SHORT_HURDLES.test(y) && SHORT_DASH.test(x))) return false
    const order = events.filter(e => !/Relay/.test(e))
    return Math.abs(eventSlot(order, a) - eventSlot(order, b)) === 1
}

/** How much slower (a fraction) the second of two back-to-back races is run at a
 * championship, by the second race. Championships 2006-2026, athletes seeded in the top 16
 * whose season best was set on a day without the race before, against the athletes who did
 * not run the race before: the 800 after the 400 +2.9 +/- 1.0% (25), the 300 hurdles after the
 * 400 +2.7 +/- 0.6% (26), the 400 after the 1600 +1.7 +/- 1.0% (15), all pairs +2.7 +/- 0.4%
 * (82). That is 0.6 of the cost over every meet (the same athlete's other races in the event
 * that season: 800 after the 400 +6.4%, after the 300 hurdles +5.2%, 300 hurdles after the 400
 * +4.4%, 400 after the mile or 1600 +2.6%, 200 after the 800 +1.8%), which gives the pairs
 * with few championship cases. An athlete whose season best was itself run right after the
 * race before loses nothing more (+0.4 +/- 0.4%, 38). */
const SLOWDOWN = { '800m Run': 0.03, '300m Hurdles': 0.025, '400m Dash': 0.015, '200m Dash': 0.01 }
const OTHER_SLOWDOWN = 0.005     // a distance race right after a dash

/** For two entries of one athlete: null, or [the later entry, the fraction slower it is run]
 * when the two are back to back in the meet order `events`. The slower time is SLOWDOWN on
 * the athlete's best from a day without the race before, or their best from a day with it
 * when that is faster (0 when that is the season best). `rows` are the season's results
 * (athlete_id, pvcTeam, date, mark) and `eventOf(row)` names a row's event as the entries do. */
export function slowAfter(events, rows, eventOf) {
    const days = new Map()    // athlete -> day -> event -> best time that day (null: no time)
    rows.forEach(r => {
        const day = (r.date || '').slice(0, 10)
        if (r.isRelay || !/^\d{4}-\d\d-\d\d$/.test(day)) return
        const who = `${r.athlete_id}|${r.pvcTeam}`
        if (!days.has(who)) days.set(who, new Map())
        if (!days.get(who).has(day)) days.get(who).set(day, new Map())
        const evs = days.get(who).get(day), ev = eventOf(r), p = parseMark(r.mark)
        const t = p.valid && p.isTime && p.value > 0 ? p.value : null
        evs.set(ev, t != null && (evs.get(ev) ?? Infinity) > t ? t : evs.get(ev) ?? null)
    })
    return (a, b) => {
        if (!backToBack(events, a.event, b.event)) return null
        const [first, second] = eventSlot(events, a.event) < eventSlot(events, b.event) ? [a, b] : [b, a]
        const cost = SLOWDOWN[base(second.event)] ?? OTHER_SLOWDOWN
        let after = Infinity, fresh = Infinity
        days.get(`${second.athlete_id}|${second.pvcTeam}`)?.forEach(d => {
            const t = d.get(second.event)
            if (t == null) return
            if (d.has(first.event)) after = Math.min(after, t)
            else fresh = Math.min(fresh, t)
        })
        const best = Math.min(after, fresh)
        return [second, best === Infinity ? cost : Math.min(after, fresh * (1 + cost)) / best - 1]
    }
}

/** The best of one athlete's possible entries, `limit` at most: the most points, then the
 * fewest back-to-back pairs, then the most entries, then the best ranks. `value(set)` gives
 * a set's { pts, pairs, rank }. */
function bestSet(cands, limit, value) {
    cands.sort((a, b) => b.pts - a.pts || a.rank - b.rank)
    let top = { pts: -1 }
    const EPS = 1e-9          // shared points are fractions
    const cur = []
    const go = (from) => {
        const v = value(cur)
        if (v.pts > top.pts + EPS || (v.pts > top.pts - EPS && (v.pairs < top.pairs || (v.pairs === top.pairs
            && (cur.length > top.set.length || (cur.length === top.set.length && v.rank < top.rank))))))
            top = { ...v, set: cur.slice() }
        if (cur.length === limit) return
        for (let j = from; j < cands.length; j++) {
            cur.push(cands[j])
            go(j + 1)
            cur.pop()
        }
    }
    go(0)
    return top.set
}

// the runners a relay's season best names ('A, B, C, D'; a bare team name is no runner)
export const relayRunners = (relay) => [...new Set((relay.athlete_name || '').split(',').map(n => n.trim())
    .filter(n => n && !/school|relay/i.test(n)))]

/** Stable key for one individual or relay entry within a season. */
export const entryKey = (entry) => entry.isRelay
    ? `rel|${entry.pvcTeam}|${entry.event}`
    : `ind|${entry.pvcTeam}|${entry.athlete_id ?? entry.athlete_name}|${entry.event}`

// Build a scorer for an individual entry run `pct` slower than its season best.
function makeSlowed(individual, table) {
    const fields = new Map()  // event -> every athlete's season best, in seconds
    const field = (event) => {
        if (!fields.has(event)) fields.set(event, individual.filter(e => e.event === event).map(e => parseMark(e.mark)).filter(p => p.valid).map(p => p.value))
        return fields.get(event)
    }
    return (entry, pct) => {
        const parsed = parseMark(entry.mark)
        const t = parsed.value * (1 + pct)
        const all = field(entry.event)
        const rank = 1 + all.filter(x => x < t - 1e-9).length - (pct > 0 ? 1 : 0)
        // the others at the same time (a season best kept as it is counts itself in `all`)
        const tied = all.filter(x => Math.abs(x - t) <= 1e-9).length + (pct > 0 ? 1 : 0)
        const pts = table ? tiePoints(table(entry), rank, tied) : (entry.potentialPts || 0)
        return { pct, t, rank, pts }
    }
}

/** The entries that run: each athlete's best set of at most `limit` events, relay legs
 * included; a relay runs when every runner of its season-best lineup keeps the leg. Entries
 * carry pvcTeam, athlete_name, event, mark, and potentialPts / tempRank (points and rank
 * with everyone entered everywhere; tied marks share the points of the places they fill).
 *
 * The second of two back-to-back individual races is run slower: `after(entryA, entryB)`
 * gives null, or [the later entry, the fraction slower] (slowAfter), and the entry scores
 * the points of that slower time against every athlete's season best (`table(entry)`: points
 * by place). The pair is entered only when it is worth it: more points than the athlete's
 * best set without it. Such an entry is returned as a copy with `slow` (the fraction),
 * `after` (the race before), `simMark` (the slower time) and the slower time's potentialPts
 * and tempRank. Relay legs slow nothing: a leg next to an individual event is run as often
 * as any other (4x100 leg and the 400: 55% both, 4x100 leg and the 100: 70%).
 *
 * Worth the points is not the same as run. On 320 championships (2006-2026) the pairs this
 * enters for athletes at the meet were really run 20% of the time (24 of 119), by how many
 * meets that season the athlete had run both at: never 9%, one 20%, two or more 67%; the
 * points the pair adds say little (1-2 points 13%, 7 or more 29%). Team predictions tie with
 * no back-to-back pairs at all (winner called -0.6 +/- 0.4 points, podium teams -0.1 +/- 0.2). */
export function chooseEntries(individual, relays, limit, { after, table } = {}) {
    const legs = new Map(relays.map(r => [r, relayRunners(r)]))
    const cands = new Map()   // 'team|name' -> the athlete's possible entries
    const add = (team, name, c) => {
        const k = `${team}|${name}`
        if (!cands.has(k)) cands.set(k, [])
        cands.get(k).push(c)
    }
    individual.forEach(e => add(e.pvcTeam, e.athlete_name, { entry: e, pts: e.potentialPts, rank: e.tempRank || 999 }))
    relays.forEach(r => legs.get(r).forEach(n => add(r.pvcTeam, n, { entry: r, leg: true, pts: r.potentialPts, rank: r.tempRank || 999 })))

    const slowed = makeSlowed(individual, table)
    // each entry of a set as it would be run: [candidate, null or its slower run and the race before]
    const runs = (set) => set.map(c => {
        let hit = null
        if (after && !c.leg) set.forEach(d => {
            const a = d === c || d.leg ? null : after(d.entry, c.entry)
            if (a && a[0] === c.entry && (!hit || a[1] > hit.pct)) hit = { ...slowed(c.entry, a[1]), first: d.entry }
        })
        return [c, hit]
    })
    const value = (set) => runs(set).reduce((v, [c, hit]) => ({ pts: v.pts + (hit ? hit.pts : c.pts), pairs: v.pairs + (hit ? 1 : 0), rank: v.rank + (hit ? hit.rank : c.rank) }),
        { pts: 0, pairs: 0, rank: 0 })

    const out = new Set()     // relays that cannot run
    const pick = new Map()
    const solve = (k) => pick.set(k, bestSet(cands.get(k).filter(c => !out.has(c.entry)), limit, value))
    cands.forEach((_, k) => solve(k))
    for (;;) {
        const kept = new Map()
        pick.forEach(set => set.forEach(c => { if (c.leg) kept.set(c.entry, (kept.get(c.entry) || 0) + 1) }))
        const short = relays.filter(r => !out.has(r) && (kept.get(r) || 0) < legs.get(r).length)
        if (!short.length) break
        // the least valuable relay a runner gave up goes; its runners choose again
        const drop = short.reduce((a, b) => (b.potentialPts - a.potentialPts || (a.tempRank || 999) - (b.tempRank || 999)) < 0 ? b : a)
        out.add(drop)
        legs.get(drop).forEach(n => solve(`${drop.pvcTeam}|${n}`))
    }
    const entered = [...pick.values()].flatMap(set => runs(set).filter(([c]) => !c.leg)
        .map(([c, hit]) => hit ? { ...c.entry, slow: hit.pct, after: hit.first.event, simMark: formatTime(hit.t), potentialPts: hit.pts, tempRank: hit.rank } : c.entry))
    return [...entered, ...relays.filter(r => !out.has(r))]
}

/** Apply user entry overrides ({ [entryKey]: boolean }) on top of `baseline` entries,
 * recomputing back-to-back race slowdowns for every athlete's resulting individual set. */
export function applyEntryOverrides(individual, relays, baseline, overrides, { after, table } = {}) {
    if (!overrides || Object.keys(overrides).length === 0) return baseline
    const baseSet = new Set(baseline.map(entryKey))
    const keep = (e) => {
        const k = entryKey(e)
        return Object.prototype.hasOwnProperty.call(overrides, k) ? !!overrides[k] : baseSet.has(k)
    }
    const pickedInd = individual.filter(keep)
    const pickedRel = relays.filter(keep)
    if (!after) return [...pickedInd, ...pickedRel]

    const slowed = makeSlowed(individual, table)
    const byAthlete = new Map()
    pickedInd.forEach(e => {
        const who = `${e.pvcTeam}|${e.athlete_id ?? e.athlete_name}`
        if (!byAthlete.has(who)) byAthlete.set(who, [])
        byAthlete.get(who).push(e)
    })
    const entered = [...byAthlete.values()].flatMap(set => set.map(e => {
        let hit = null
        set.forEach(d => {
            if (d === e) return
            const a = after(d, e)
            if (a && a[0] === e && (!hit || a[1] > hit.pct)) hit = { ...slowed(e, a[1]), first: d }
        })
        return hit ? { ...e, slow: hit.pct, after: hit.first.event, simMark: formatTime(hit.t), potentialPts: hit.pts, tempRank: hit.rank } : e
    }))
    return [...entered, ...pickedRel]
}

// Exact individual leg event and safe clamping bounds (seconds) for each relay.
const RELAY_LEG_META = {
    '4x100m Relay': { legEvent: '100m Dash', min: 10.5, max: 24.0, fallback: [['200m Dash', 0.495], ['55m Dash', 1.78], ['400m Dash', 0.24]] },
    '4x200m Relay': { legEvent: '200m Dash', min: 21.5, max: 48.0, fallback: [['400m Dash', 0.47], ['100m Dash', 2.06], ['55m Dash', 3.55]] },
    '4x400m Relay': { legEvent: '400m Dash', min: 48.0, max: 115.0, fallback: [['200m Dash', 2.15], ['800m Run', 0.455], ['100m Dash', 4.45]] },
    '4x800m Relay': { legEvent: '800m Run', min: 110.0, max: 280.0, fallback: [['1600m Run', 0.475], ['1 Mile Run', 0.472], ['400m Dash', 2.25], ['3200m Run', 0.225], ['2 Mile Run', 0.224]] },
}

const genderOf = (event) => (event || '').startsWith('Girls') ? 'Girls' : 'Boys'

/** Estimate one athlete's leg time for `relayEvent` from their map of `{ [baseEvent]: mark }`.
 * Prefers an actual season-best result in the exact leg distance; otherwise uses the highest-R^2
 * same-season Owen's Predictor linear fit from any of the athlete's other marks.
 * Returns `{ seconds, source: 'result' | 'predictor' | 'ratio', fromEvent }` or null. */
export function estimateLegDetail(relayEvent, athleteMarks, { season } = {}) {
    const meta = RELAY_LEG_META[base(relayEvent)]
    if (!meta || !athleteMarks) return null
    // 1. Actual result in the exact leg distance
    const exactRaw = athleteMarks[meta.legEvent]
    if (exactRaw) {
        const p = parseMark(exactRaw)
        if (p.valid && p.isTime && p.value > 0) {
            return { seconds: p.value, source: 'result', fromEvent: meta.legEvent }
        }
    }
    // 2. Owen's Predictor same-season fits, ordered by R^2 descending
    const g = genderOf(relayEvent)
    const seasonsToTry = season ? [season] : (base(relayEvent) === '4x200m Relay' ? ['Indoor'] : ['Outdoor', 'Indoor'])
    for (const s of seasonsToTry) {
        const fits = RELAY_PREDICTOR_FITS[`${s}|${g}|${meta.legEvent}`]
        if (!fits) continue
        for (const [srcEvent, slope, intercept] of fits) {
            const raw = athleteMarks[srcEvent]
            if (!raw) continue
            const p = parseMark(raw, isDistanceEvent(srcEvent))
            if (!p.valid || !(p.value > 0)) continue
            const pred = slope * p.value + intercept
            if (Number.isFinite(pred) && pred > 0) {
                const clamped = Math.min(meta.max, Math.max(meta.min, pred))
                return { seconds: clamped, source: 'predictor', fromEvent: srcEvent }
            }
        }
    }
    // 3. Fallback ratio if no predictor key matched
    for (const [ev, factor] of meta.fallback) {
        const raw = athleteMarks[ev]
        if (!raw) continue
        const p = parseMark(raw)
        if (p.valid && p.isTime && p.value > 0) {
            return { seconds: Math.min(meta.max, Math.max(meta.min, p.value * factor)), source: 'ratio', fromEvent: ev }
        }
    }
    return null
}

/** Estimated leg time in seconds for one athlete from their map of base event -> best mark string. */
export function estimateLegSeconds(relayEvent, athleteMarks, opts = {}) {
    return estimateLegDetail(relayEvent, athleteMarks, opts)?.seconds ?? null
}

/** Estimate a 4-leg relay mark from its runners' season-best marks (using actual results or
 * Owen's Predictor). Returns `{ mark, seconds }` when all 4 runners have an estimate, else null. */
export function estimateRelayTime(relayEvent, runners, marksByAthlete, opts = {}) {
    if (!runners || runners.length < 4) return null
    let total = 0
    for (let i = 0; i < 4; i++) {
        const leg = estimateLegSeconds(relayEvent, marksByAthlete[runners[i]], opts)
        if (leg == null) return null
        total += leg
    }
    return { seconds: total, mark: formatTime(total) }
}

/** Pick the fastest 4-runner lineup for `relayEvent`, preferring athletes who still have
 * room under `eventLimit` before falling back to the fastest remaining runners. */
export function suggestRelayLineup(relayEvent, rosterNames, marksByAthlete, eventCounts = {}, eventLimit = 4, opts = {}) {
    const scored = [...new Set(rosterNames)]
        .map(name => ({ name, sec: estimateLegSeconds(relayEvent, marksByAthlete[name], opts), count: eventCounts[name] || 0 }))
        .filter(x => x.sec != null)
        .sort((a, b) => (a.count >= eventLimit) - (b.count >= eventLimit) || a.sec - b.sec || a.name.localeCompare(b.name))
    const picked = scored.slice(0, 4)
    if (picked.length < 4) return { runners: picked.map(x => x.name), mark: '' }
    const total = picked.reduce((s, x) => s + x.sec, 0)
    return { runners: picked.map(x => x.name), mark: formatTime(total), seconds: total }
}

/** Auto-assign relays for every team that does not already have an active recorded relay in
 * each scoring relay event (since teams do not need a regular-season qualifying mark to run
 * a postseason relay). Uses actual leg results or Owen's Predictor to pick the fastest valid
 * 4-runner lineup where each athlete either has an open event slot (< limit) or 1/4 of the
 * anticipated relay points exceeds their lowest-scoring entered individual event's points.
 * Pulled-in full athletes drop their lowest-scoring individual event to stay within `limit`. */
export function autoAssignRelays(individual, recordedRelays, baselineEntries, limit, { seasonRelays = [], season = '', year = '', after, table } = {}) {
    if (!seasonRelays.length) return { baselineEntries, autoRelays: [] }

    const activeInd = baselineEntries.filter(e => !e.isRelay)
    const activeRecordedRel = baselineEntries.filter(e => e.isRelay)

    // Score currently entered individual events so every athlete's lowest-scoring event has real points
    const curPtsByKey = new Map()
    const curRankByKey = new Map()
    const indByEvent = new Map()
    activeInd.forEach(e => {
        if (!indByEvent.has(e.event)) indByEvent.set(e.event, [])
        indByEvent.get(e.event).push(e)
    })
    indByEvent.forEach(rows => {
        const run = r => r.simMark || r.mark
        rows.sort((a, b) => {
            const pa = parseMark(run(a), isDistanceEvent(a.event))
            const pb = parseMark(run(b), isDistanceEvent(b.event))
            if (!pa.valid && !pb.valid) return 0
            if (!pa.valid) return 1
            if (!pb.valid) return -1
            return pa.isTime ? pa.value - pb.value : pb.value - pa.value
        })
        const tab = table ? table(rows[0]) : [10, 8, 6, 4, 2, 1]
        placePoints(rows, run, tab).forEach(({ rank, pts }, i) => {
            const k = entryKey(rows[i])
            curPtsByKey.set(k, pts)
            curRankByKey.set(k, rank ?? 999)
        })
    })

    // Per-athlete state: active individual entries (sorted lowest-scoring first), relay leg count, and all season marks
    const athInd = new Map()       // 'team|name' -> Entry[]
    const athRelCount = new Map()  // 'team|name' -> number
    const athMarks = new Map()     // 'team|name' -> { [baseEvent]: mark }
    const rosters = { Boys: new Map(), Girls: new Map() } // gender -> team -> Set<name>
    const addRoster = (g, team, name) => {
        if (!rosters[g].has(team)) rosters[g].set(team, new Set())
        rosters[g].get(team).add(name)
    }

    individual.forEach(e => {
        const g = genderOf(e.event)
        addRoster(g, e.pvcTeam, e.athlete_name)
        const who = `${e.pvcTeam}|${e.athlete_name}`
        if (!athMarks.has(who)) athMarks.set(who, {})
        athMarks.get(who)[base(e.event)] = e.mark
    })
    recordedRelays.forEach(r => {
        const g = genderOf(r.event)
        relayRunners(r).forEach(n => addRoster(g, r.pvcTeam, n))
    })
    activeInd.forEach(e => {
        const who = `${e.pvcTeam}|${e.athlete_name}`
        if (!athInd.has(who)) athInd.set(who, [])
        athInd.get(who).push(e)
    })
    athInd.forEach(list => {
        list.sort((a, b) => (curPtsByKey.get(entryKey(a)) ?? 0) - (curPtsByKey.get(entryKey(b)) ?? 0)
            || (curRankByKey.get(entryKey(b)) ?? 999) - (curRankByKey.get(entryKey(a)) ?? 999))
    })
    activeRecordedRel.forEach(r => {
        relayRunners(r).forEach(n => {
            const who = `${r.pvcTeam}|${n}`
            athRelCount.set(who, (athRelCount.get(who) || 0) + 1)
        })
    })

    const hasActiveRecorded = new Set(activeRecordedRel.map(r => `${r.pvcTeam}|${r.event}`))
    const autoRelays = []
    const droppedIndKeys = new Set()
    const EPS = 1e-9

    for (const gender of ['Boys', 'Girls']) {
        // Precompute candidates and recorded relay times for every scoring relay in this gender
        const relayJobs = new Map() // ev -> { relayBase, tab, recTimes, teamsNeeding, candsByTeam }
        for (const relayBase of seasonRelays) {
            const ev = `${gender} ${relayBase}`
            const tab = table ? table({ event: ev, isRelay: true }) : [10, 8, 6, 4, 2, 1]
            const recTimes = activeRecordedRel
                .filter(r => r.event === ev)
                .map(r => parseMark(r.mark))
                .filter(p => p.valid && p.value > 0)
                .map(p => p.value)

            const teamsNeeding = []
            const candsByTeam = new Map()
            rosters[gender].forEach((namesSet, team) => {
                if (hasActiveRecorded.has(`${team}|${ev}`)) return
                const cands = []
                namesSet.forEach(name => {
                    const who = `${team}|${name}`
                    const det = estimateLegDetail(ev, athMarks.get(who), { season })
                    if (det != null) cands.push({ name, who, sec: det.seconds, source: det.source })
                })
                if (cands.length >= 4) {
                    teamsNeeding.push(team)
                    candsByTeam.set(team, cands)
                }
            })
            if (teamsNeeding.length) {
                relayJobs.set(ev, { relayBase, tab, recTimes, teamsNeeding, candsByTeam })
            }
        }
        if (!relayJobs.size) continue

        const teamInfo = (cands) => cands.map(c => {
            const inds = athInd.get(c.who) || []
            const rels = athRelCount.get(c.who) || 0
            const open = (inds.length + rels) < limit
            const low = inds[0] || null
            const cost = open ? 0 : (low ? (curPtsByKey.get(entryKey(low)) ?? 0) : Infinity)
            return { ...c, open, low, cost }
        })

        const ptsFor = (tab, sec, otherTimes) => {
            const rank = 1 + otherTimes.filter(x => x < sec - EPS).length
            const tied = 1 + otherTimes.filter(x => Math.abs(x - sec) <= EPS).length
            return tiePoints(tab, rank, tied)
        }

        const evalTeam = (cands, tab, otherTimes) => {
            const items = teamInfo(cands)
            let best = null
            const consider = (pick, requireShare) => {
                if (pick.length < 4) return
                const sec = pick.reduce((s, c) => s + c.sec, 0)
                const actualPts = ptsFor(tab, sec, otherTimes)
                if (requireShare) {
                    for (const c of pick) {
                        if (!c.open && !(actualPts / 4 > c.cost + EPS)) return
                    }
                }
                const droppedCost = pick.reduce((s, c) => s + (c.open ? 0 : c.cost), 0)
                const net = actualPts - droppedCost
                const droppedCount = pick.filter(c => !c.open).length
                if (!best
                    || net > best.net + EPS
                    || (Math.abs(net - best.net) <= EPS && (sec < best.sec - EPS
                        || (Math.abs(sec - best.sec) <= EPS && droppedCount < best.droppedCount)))) {
                    best = { runners: pick, sec, pts: actualPts, net, droppedCount }
                }
            }

            // Evaluate every scoring point tier P (1/4 * P > lowest individual event pts)
            const tiers = [...new Set(tab)].filter(p => p > 0)
            for (const P of tiers) {
                const share = P / 4
                const elig = items.filter(c => c.open || (c.low && c.cost < share - EPS))
                if (elig.length < 4) continue
                const fastest = [...elig].sort((a, b) => a.sec - b.sec || (b.open - a.open) || a.cost - b.cost || a.name.localeCompare(b.name)).slice(0, 4)
                consider(fastest, true)
                const zeroCost = elig.filter(c => c.cost === 0)
                if (zeroCost.length >= 4) {
                    const fastestFree = [...zeroCost].sort((a, b) => a.sec - b.sec || (b.open - a.open) || a.name.localeCompare(b.name)).slice(0, 4)
                    consider(fastestFree, true)
                }
            }

            // Zero-cost fallback so every team with 4+ open/0-pt athletes still runs a relay
            const freeElig = items.filter(c => c.open || (c.low && c.cost === 0))
            if (freeElig.length >= 4) {
                const fallback = [...freeElig].sort((a, b) => (b.open - a.open) || a.sec - b.sec || a.name.localeCompare(b.name)).slice(0, 4)
                consider(fallback, false)
            }

            return best
        }

        // Pass 1: Estimate every relay's field independently (without locking athlete slots yet)
        const prelimPicks = new Map() // ev -> Map(team -> pick)
        relayJobs.forEach((job, ev) => {
            const picks = new Map()
            job.teamsNeeding.forEach(team => {
                const items = teamInfo(job.candsByTeam.get(team))
                const init = [...items].sort((a, b) => (b.open - a.open) || a.cost - b.cost || a.sec - b.sec || a.name.localeCompare(b.name)).slice(0, 4)
                picks.set(team, { runners: init, sec: init.reduce((s, c) => s + c.sec, 0), pts: 0, net: 0 })
            })
            for (let pass = 0; pass < 3; pass++) {
                let changed = false
                for (const team of job.teamsNeeding) {
                    const otherTimes = [...job.recTimes]
                    picks.forEach((p, t) => { if (t !== team && p) otherTimes.push(p.sec) })
                    const next = evalTeam(job.candsByTeam.get(team), job.tab, otherTimes)
                    const prevSig = picks.get(team)?.runners.map(r => r.name).join(',') || ''
                    const nextSig = next?.runners.map(r => r.name).join(',') || ''
                    if (nextSig !== prevSig) {
                        picks.set(team, next)
                        changed = true
                    }
                }
                if (!changed) break
            }
            prelimPicks.set(ev, picks)
        })

        // Pass 2: Commit (team, relay) pairs greedily by highest current anticipated relay points
        // so higher-scoring relays always get first pick of open slots and a lower-scoring relay
        // never displaces a scoring individual event (e.g. Pole Vault) when share <= event pts.
        const remaining = []
        relayJobs.forEach((job, ev) => {
            job.teamsNeeding.forEach(team => remaining.push({ ev, team }))
        })

        while (remaining.length > 0) {
            let bestIdx = 0
            let bestEval = null
            for (let i = 0; i < remaining.length; i++) {
                const { ev, team } = remaining[i]
                const job = relayJobs.get(ev)
                const picks = prelimPicks.get(ev)
                const otherTimes = [...job.recTimes]
                picks.forEach((p, t) => { if (t !== team && p) otherTimes.push(p.sec) })
                const cand = evalTeam(job.candsByTeam.get(team), job.tab, otherTimes)
                const pts = cand?.pts ?? -1
                const net = cand?.net ?? -Infinity
                const bPts = bestEval?.pts ?? -1
                const bNet = bestEval?.net ?? -Infinity
                if (!bestEval
                    || pts > bPts + EPS
                    || (Math.abs(pts - bPts) <= EPS && net > bNet + EPS)) {
                    bestIdx = i
                    bestEval = cand
                }
            }
            const { ev, team } = remaining.splice(bestIdx, 1)[0]
            const job = relayJobs.get(ev)
            const picks = prelimPicks.get(ev)
            picks.set(team, bestEval)
            if (!bestEval) continue
            autoRelays.push({
                isRelay: true,
                isAutoRelay: true,
                pvcTeam: team,
                team,
                event: ev,
                originalCanonical: job.relayBase,
                derivedType: season || '',
                derivedYear: year || '',
                groupTitle: `${ev} (${season || ''} ${year || ''})`.trim(),
                athlete_name: bestEval.runners.map(c => c.name).join(', '),
                mark: formatTime(bestEval.sec),
                potentialPts: 0,
                tempRank: 999,
            })
            bestEval.runners.forEach(c => {
                const inds = athInd.get(c.who) || []
                const rels = athRelCount.get(c.who) || 0
                const wasFull = (inds.length + rels) >= limit
                athRelCount.set(c.who, rels + 1)
                if (wasFull && inds.length > 0) {
                    const dropped = inds.shift()
                    droppedIndKeys.add(entryKey(dropped))
                }
            })
        }
    }

    if (!autoRelays.length) return { baselineEntries, autoRelays: [] }

    const allRelays = [...activeRecordedRel, ...autoRelays]
    const survivingInd = activeInd.filter(e => !droppedIndKeys.has(entryKey(e)))
    if (droppedIndKeys.size > 0 && after) {
        // Recompute back-to-back slowdowns cleanly now that displaced individual events were dropped
        const autoKeys = new Set(autoRelays.map(entryKey))
        const mergedRelays = [...recordedRelays.filter(r => !autoKeys.has(entryKey(r))), ...autoRelays]
        const overrides = {}
        droppedIndKeys.forEach(k => { overrides[k] = false })
        autoRelays.forEach(r => { overrides[entryKey(r)] = true })
        const rebuilt = applyEntryOverrides(individual, mergedRelays, baselineEntries, overrides, { after, table })
        return { baselineEntries: rebuilt, autoRelays }
    }
    return { baselineEntries: [...survivingInd, ...allRelays], autoRelays }
}

/** Merge user-defined/edited relays (`customRelays`: { [relKey]: { team, event, runners, mark, active } })
 * into the season's `allRelays` and `overrides` map before calling `applyEntryOverrides`. */
export function mergeCustomRelays(allRelays, customRelays, overrides, { season, year } = {}) {
    if (!customRelays || Object.keys(customRelays).length === 0) {
        return { relays: allRelays, overrides }
    }
    const nextOverrides = { ...overrides }
    const seen = new Set()
    const relays = allRelays.map(r => {
        const k = entryKey(r)
        const c = customRelays[k]
        if (!c) return r
        seen.add(k)
        nextOverrides[k] = !!c.active
        return {
            ...r,
            athlete_name: (c.runners || []).filter(Boolean).join(', '),
            mark: c.mark || r.mark,
            isCustomRelay: true,
        }
    })
    Object.entries(customRelays).forEach(([k, c]) => {
        if (seen.has(k) || !c) return
        nextOverrides[k] = !!c.active
        if (!c.mark || !parseMark(c.mark).valid) return
        const baseName = base(c.event)
        relays.push({
            isRelay: true,
            pvcTeam: c.team,
            team: c.team,
            event: c.event,
            originalCanonical: baseName,
            derivedType: season || '',
            derivedYear: year || '',
            groupTitle: `${c.event} (${season || ''} ${year || ''})`.trim(),
            athlete_name: (c.runners || []).filter(Boolean).join(', '),
            mark: c.mark,
            potentialPts: 0,
            tempRank: 999,
            isCustomRelay: true,
        })
    })
    return { relays, overrides: nextOverrides }
}
