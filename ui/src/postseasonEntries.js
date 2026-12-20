// Which entries the Postseason Simulator gives each athlete (PerformanceList.jsx).
import { isDistanceEvent } from './utils.js'

const base = (event) => event.replace(/^(Boys|Girls) /, '')

/** An event's place in the meet order `events` ('Boys 110m Hurdles' is the hurdles slot);
 * 99 when the meet has no such event. */
export function eventSlot(events, event) {
    const b = base(event)
    const i = events.indexOf(/^1[01]0m Hurdles$/.test(b) ? '100m/110m Hurdles' : b)
    return i < 0 ? 99 : i
}

const SHORT_HURDLES = /^(55|100|110)m Hurdles$/, SHORT_DASH = /^(55|100)m Dash$/

/** Whether two individual events are run back to back: both running events with no other
 * individual running event between them in the meet order `events` (a relay between the two
 * gives no rest: the outdoor 1600 and 400 have only the 4x100 between them). Athletes rarely
 * double that way. Of those at a championship (2006-2026) whose season bests would score in
 * both, few ran both: mile into the 400 0%, 1600 into the 400 4%, 400 into the 300 hurdles
 * 10%, 400 into the 800 12%, 800 into the 200 16%; sprint doubles further apart run 62-78%.
 * The short hurdles into the dash are doubled as usual (48%), and so is the race walk into
 * the 1600 (few cases). */
export function backToBack(events, a, b) {
    const [x, y] = [base(a), base(b)]
    if ([x, y].some(e => isDistanceEvent(e) || /Race Walk/.test(e))) return false
    const order = events.filter(e => !/Relay/.test(e))
    if (Math.abs(eventSlot(order, a) - eventSlot(order, b)) !== 1) return false
    return !((SHORT_HURDLES.test(x) && SHORT_DASH.test(y)) || (SHORT_HURDLES.test(y) && SHORT_DASH.test(x)))
}

/** The best of one athlete's possible entries: the most points, then the most entries, then
 * the best ranks, with `limit` entries at most and every pair passing `fits`. */
function bestSet(cands, limit, fits) {
    cands.sort((a, b) => b.pts - a.pts || a.rank - b.rank)
    let top = { pts: -1 }
    const cur = []
    const go = (from, pts, rank) => {
        if (pts > top.pts || (pts === top.pts && (cur.length > top.set.length || (cur.length === top.set.length && rank < top.rank))))
            top = { pts, rank, set: cur.slice() }
        if (cur.length === limit) return
        for (let j = from; j < cands.length; j++) {
            if (!cur.every(c => fits(c, cands[j]))) continue
            cur.push(cands[j])
            go(j + 1, pts + cands[j].pts, rank + cands[j].rank)
            cur.pop()
        }
    }
    go(0, 0, 0)
    return top.set
}

// the runners a relay's season best names ('A, B, C, D'; a bare team name is no runner)
const runners = (relay) => [...new Set((relay.athlete_name || '').split(',').map(n => n.trim())
    .filter(n => n && !/school|relay/i.test(n)))]

/** The entries that run: each athlete's best set of at most `limit` events, relay legs
 * included, with no two individual events that `clash(eventA, eventB)`; a relay runs when
 * every runner of its season-best lineup keeps the leg. Entries carry pvcTeam, athlete_name,
 * event, and potentialPts / tempRank (points and rank with everyone entered everywhere).
 * Relay legs never clash: a leg next to an individual event is run as often as any other
 * (4x100 leg and the 400: 55% both, 4x100 leg and the 100: 70%). */
export function chooseEntries(individual, relays, limit, clash) {
    const legs = new Map(relays.map(r => [r, runners(r)]))
    const cands = new Map()   // 'team|name' -> the athlete's possible entries
    const add = (team, name, c) => {
        const k = `${team}|${name}`
        if (!cands.has(k)) cands.set(k, [])
        cands.get(k).push(c)
    }
    individual.forEach(e => add(e.pvcTeam, e.athlete_name, { entry: e, pts: e.potentialPts, rank: e.tempRank || 999 }))
    relays.forEach(r => legs.get(r).forEach(n => add(r.pvcTeam, n, { entry: r, leg: true, pts: r.potentialPts, rank: r.tempRank || 999 })))
    const clashes = new Map()   // by event pair: asked for every pair of every set tried
    const fits = (a, b) => {
        if (a.leg || b.leg) return true
        const k = `${a.entry.event}|${b.entry.event}`
        if (!clashes.has(k)) clashes.set(k, clash(a.entry.event, b.entry.event))
        return !clashes.get(k)
    }

    const out = new Set()     // relays that cannot run
    const pick = new Map()
    const solve = (k) => pick.set(k, bestSet(cands.get(k).filter(c => !out.has(c.entry)), limit, fits))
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
    return [...[...pick.values()].flat().filter(c => !c.leg).map(c => c.entry), ...relays.filter(r => !out.has(r))]
}
