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
 * gives no rest: the outdoor 1600 and 400 have only the 4x100 between them). Two doubles do
 * not count, being run as usual: the short hurdles into the dash (48% of athletes who would
 * score in both ran both) and the race walk into the 1600 (few cases). */
export function backToBack(events, a, b) {
    const [x, y] = [base(a), base(b)]
    if ([x, y].some(e => isDistanceEvent(e) || /Race Walk/.test(e))) return false
    if ((SHORT_HURDLES.test(x) && SHORT_DASH.test(y)) || (SHORT_HURDLES.test(y) && SHORT_DASH.test(x))) return false
    const order = events.filter(e => !/Relay/.test(e))
    return Math.abs(eventSlot(order, a) - eventSlot(order, b)) === 1
}

/** At how many meets this season an athlete ran both of two events: returns
 * (entryA, entryB) => meets. `rows` are the season's results (athlete_id, pvcTeam, date) and
 * `eventOf(row)` names a row's event as the entries do.
 *
 * That count says who doubles back to back at a championship. Athletes at the meet
 * (2006-2026) whose season bests would score in both events ran both, by meets doubled:
 *                                never   1 meet   2 meets   3 or more
 *   400 and 800, 400 and 300H,
 *   800 and 200, 300H and 800      5%     16%      47%       70%
 *   mile or 1600, then the 400     0%      7%       -         -
 * against 62-78% for sprint doubles further apart. It is the best athletes who double back
 * to back, not the slow ones (indoor 400 and 800: 14% of those top 3 in both, 1% of those
 * nowhere near scoring). The simulator enters a back-to-back pair for an athlete who ran it
 * at two or more meets: the scoring entries that adds were really entered 71% of the time
 * (20 of 28), and asking for three meets drops entries that were real 65%. The short hurdles
 * and dash rise the same way (15% / 26% / 38% / 80%) but stay free of the rule: holding them
 * to it ties at the championship and costs a little early in a season, before any athlete
 * can have doubled twice (two meets in: winner called -1.3 +/- 0.6 points). */
export function meetDoubles(rows, eventOf) {
    const days = new Map()    // athlete and day -> events run
    rows.forEach(r => {
        const day = (r.date || '').slice(0, 10)
        if (r.isRelay || !/^\d{4}-\d\d-\d\d$/.test(day)) return
        const k = `${r.athlete_id}|${r.pvcTeam}|${day}`
        if (!days.has(k)) days.set(k, new Set())
        days.get(k).add(eventOf(r))
    })
    const meets = new Map()
    days.forEach((evs, k) => {
        const who = k.slice(0, -11)
        evs.forEach(x => evs.forEach(y => { if (x < y) meets.set(`${who}|${x}|${y}`, (meets.get(`${who}|${x}|${y}`) || 0) + 1) }))
    })
    return (a, b) => {
        const [x, y] = a.event < b.event ? [a.event, b.event] : [b.event, a.event]
        return meets.get(`${a.athlete_id}|${a.pvcTeam}|${x}|${y}`) || 0
    }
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
 * included, with no two individual entries that `clash(entryA, entryB)`; a relay runs when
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
    const fits = (a, b) => a.leg || b.leg || !clash(a.entry, b.entry)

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
