// Which entries the Postseason Simulator gives each athlete (PerformanceList.jsx).
import { isDistanceEvent, parseMark, formatTime } from './utils.js'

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

// Individual events (in preference order) and conversion factors used to estimate one leg
// of each relay when a team hasn't recorded that relay or edits its lineup.
const RELAY_LEG_SOURCES = {
    '4x100m Relay': [['100m Dash', 1.0], ['200m Dash', 0.495], ['55m Dash', 1.78], ['400m Dash', 0.24]],
    '4x200m Relay': [['200m Dash', 1.0], ['400m Dash', 0.47], ['100m Dash', 2.06], ['55m Dash', 3.55]],
    '4x400m Relay': [['400m Dash', 1.0], ['200m Dash', 2.15], ['800m Run', 0.455], ['100m Dash', 4.45]],
    '4x800m Relay': [['800m Run', 1.0], ['1600m Run', 0.475], ['1 Mile Run', 0.472], ['400m Dash', 2.25], ['3200m Run', 0.225], ['2 Mile Run', 0.224]],
}

/** Estimated leg time in seconds for one athlete from their map of base event -> best mark string. */
export function estimateLegSeconds(relayEvent, athleteMarks) {
    const sources = RELAY_LEG_SOURCES[base(relayEvent)]
    if (!sources || !athleteMarks) return null
    for (const [ev, factor] of sources) {
        const raw = athleteMarks[ev]
        if (!raw) continue
        const p = parseMark(raw)
        if (p.valid && p.isTime && p.value > 0) return p.value * factor
    }
    return null
}

/** Estimate a 4-leg relay mark from its runners' season-best individual marks.
 * `marksByAthlete` maps athlete_name -> { [baseEvent]: markString }.
 * Returns `{ mark, seconds }` when all 4 runners have an estimable time, else null. */
export function estimateRelayTime(relayEvent, runners, marksByAthlete) {
    if (!runners || runners.length < 4) return null
    let total = 0
    for (let i = 0; i < 4; i++) {
        const leg = estimateLegSeconds(relayEvent, marksByAthlete[runners[i]])
        if (leg == null) return null
        total += leg
    }
    return { seconds: total, mark: formatTime(total) }
}

/** Pick the fastest 4-runner lineup for `relayEvent`, preferring athletes who still have
 * room under `eventLimit` before falling back to the fastest remaining runners. */
export function suggestRelayLineup(relayEvent, rosterNames, marksByAthlete, eventCounts = {}, eventLimit = 4) {
    const scored = [...new Set(rosterNames)]
        .map(name => ({ name, sec: estimateLegSeconds(relayEvent, marksByAthlete[name]), count: eventCounts[name] || 0 }))
        .filter(x => x.sec != null)
        .sort((a, b) => (a.count >= eventLimit) - (b.count >= eventLimit) || a.sec - b.sec || a.name.localeCompare(b.name))
    const picked = scored.slice(0, 4)
    if (picked.length < 4) return { runners: picked.map(x => x.name), mark: '' }
    const total = picked.reduce((s, x) => s + x.sec, 0)
    return { runners: picked.map(x => x.name), mark: formatTime(total), seconds: total }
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
