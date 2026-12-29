// Pure season-best performance list builder for Indoor, Outdoor, and Summer seasons.
// Unlike the Postseason Simulator (PerformanceList.jsx), no athletes are dropped for
// event limits, back-to-back fatigue, or championship date cutoffs: every athlete (and
// every school's best relay) appears in order of their season best.
import { normalizeEvent, isDistanceEvent } from './utils.js'
import { markValue, isRelay, isTeamEntry } from './records.js'
import { scoringEventsFor, schoolOf } from './trackCompetitions.js'

const EPS = 1e-6

const dateKey = (p) => (p.date && p.date !== 'Unknown' ? String(p.date).slice(0, 10) : '')

function isBetterSeasonMark(candidate, current, isField, isRelayEv) {
    if (!current) return true
    const diff = isField ? candidate.value - current.value : current.value - candidate.value
    if (diff > EPS) return true
    if (diff < -EPS) return false
    // Exact tie for the same athlete/school:
    if (isRelayEv) {
        const candLegs = (candidate.athlete_name || '').includes(',') ? 1 : 0
        const curLegs = (current.athlete_name || '').includes(',') ? 1 : 0
        if (candLegs !== curLegs) return candLegs > curLegs
    }
    const cDate = dateKey(candidate)
    const curDate = dateKey(current)
    if (cDate && curDate && cDate !== curDate) return cDate < curDate
    if (!current.grade && candidate.grade) return true
    return false
}

/**
 * Assign 1-based ranks with standard track ties (1, 1, 3) on an already-sorted list
 * of entries with numeric `.value`.
 */
export function assignTieRanks(entries) {
    let rank = 1
    return entries.map((entry, i) => {
        if (i > 0 && Math.abs(entry.value - entries[i - 1].value) > EPS) {
            rank = i + 1
        }
        return { ...entry, rank }
    })
}

/**
 * Build ranked season-best lists by event for a single Indoor or Outdoor season.
 * Returns an array of event groups in Maine championship meet order:
 *   [{ event, baseName, isRelay, isField, orderIdx, entries }]
 * where each entry has:
 *   { rank, name, athlete_id, runner, team, rawTeam, mark, value, date, year, season,
 *     meet, grade, grade_est, isRelay }
 */
export function buildTrackPerformanceList(performances, {
    year,
    season,
    gender,
    activeSchools = null,
    teamLevel = null,
    runnerId = (p) => p.athlete_id,
    nameOf = () => null,
} = {}) {
    if (!performances || !performances.length || !year || !season) return []

    const scoringEvents = scoringEventsFor(season)
    const yearStr = String(year)
    const byEvent = new Map()

    for (const p of performances) {
        let rowYear = p.year
        let rowSeason = p.season
        if (rowSeason && /^\d{4}\s+/.test(rowSeason)) {
            const m = rowSeason.match(/^(\d{4})\s+(.*)$/)
            rowYear = rowYear || m[1]
            rowSeason = m[2]
        }
        if (String(rowYear) !== yearStr || rowSeason !== season) continue

        let school
        if (activeSchools) {
            school = schoolOf(p.team, activeSchools)
            if (!school) continue
        } else {
            if (teamLevel && teamLevel[p.team] === 'ms') continue
            school = p.team
        }

        const normFull = normalizeEvent(p.event, season)
        if (gender && !normFull.startsWith(`${gender} `)) continue

        const baseName = normFull.replace(/^(Girls|Boys)\s+/, '')
        const scoringKey = (baseName === '100m Hurdles' || baseName === '110m Hurdles')
            ? '100m/110m Hurdles'
            : baseName
        const orderIdx = scoringEvents.indexOf(scoringKey)
        if (orderIdx < 0) continue

        const relay = isRelay(normFull) || /4x/i.test(normFull)
        if (!relay && isTeamEntry(p.athlete_name, p.team)) continue

        const value = markValue(p.mark, normFull)
        if (value == null) continue

        const field = isDistanceEvent(normFull) || /jump|vault|put|discus|javelin/i.test(normFull)
        const rid = relay ? null : runnerId(p)
        const whoKey = relay ? `rel|${school}` : `ind|${rid}|${school}`

        let bucket = byEvent.get(normFull)
        if (!bucket) {
            bucket = {
                event: normFull,
                baseName,
                isRelay: relay,
                isField: field,
                orderIdx,
                bestByWho: new Map(),
            }
            byEvent.set(normFull, bucket)
        }

        const candidate = {
            ...p,
            value,
            school,
            rid,
        }
        const cur = bucket.bestByWho.get(whoKey)
        if (isBetterSeasonMark(candidate, cur, field, relay)) {
            bucket.bestByWho.set(whoKey, candidate)
        }
    }

    const groups = [...byEvent.values()].sort((a, b) =>
        a.orderIdx - b.orderIdx || a.event.localeCompare(b.event)
    )

    return groups.map(g => {
        const rawEntries = [...g.bestByWho.values()].map(p => ({
            name: (!g.isRelay && nameOf(p.rid)) || p.athlete_name,
            athlete_id: p.athlete_id,
            runner: p.rid,
            team: p.school,
            rawTeam: p.team,
            mark: p.mark,
            value: p.value,
            date: dateKey(p),
            year: yearStr,
            season,
            meet: p.meet_name || '',
            grade: p.grade || '',
            grade_est: p.grade_est || '',
            isRelay: g.isRelay,
        }))

        rawEntries.sort((a, b) => {
            const diff = g.isField ? b.value - a.value : a.value - b.value
            if (Math.abs(diff) > EPS) return diff
            if (a.date && b.date && a.date !== b.date) return a.date.localeCompare(b.date)
            return (a.name || '').localeCompare(b.name || '')
        })

        return {
            event: g.event,
            baseName: g.baseName,
            isRelay: g.isRelay,
            isField: g.isField,
            orderIdx: g.orderIdx,
            entries: assignTieRanks(rawEntries),
        }
    })
}

const SUMMER_FIELD = /jump|vault|put|shot|discus|javelin|throw|turbo|softball|hammer/i
const summerHigher = (ev) => SUMMER_FIELD.test(ev) || /^(tri|pent|hept|dec)athlon$/i.test(ev)
const summerEvRank = (e) => {
    const m = e.match(/^(\d+)/)
    if (SUMMER_FIELD.test(e)) return 10000 + e.charCodeAt(0)
    if (/relay/i.test(e)) return 9000 + (m ? +m[1] : 0)
    return (m ? +m[1] : 5000) + (/hurdle/i.test(e) ? 0.5 : 0) + (/walk/i.test(e) ? 0.7 : 0)
}

/**
 * Build ranked season-best lists for a single Summer Track season year,
 * grouped by (age_group, event).
 */
export function buildSummerPerformanceList(rows, {
    year,
    gender = 'Boys',
    club = 'All',
    ageGroup = 'All',
    event = 'All',
    ageRank = () => 99,
} = {}) {
    if (!rows || !rows.length || !year) return []
    const yearStr = String(year)
    const byKey = new Map()

    for (const r of rows) {
        if (String(r.year) !== yearStr) continue
        if (gender && r.gender !== gender) continue
        if (club !== 'All' && r.club !== club) continue
        if (ageGroup !== 'All' && r.age_group !== ageGroup) continue
        if (event !== 'All' && r.event !== event) continue
        if (r.value == null || !(r.value > 0)) continue

        const key = `${r.age_group || ''}|${r.event}`
        const isHigher = summerHigher(r.event)
        const who = r.legs ? `rel|${r.club}|${r.legs}` : `ind|${r.rid || `${r.name}|${r.club}`}`

        let bucket = byKey.get(key)
        if (!bucket) {
            bucket = {
                key,
                ageGroup: r.age_group || '',
                event: r.event,
                isHigher,
                bestByWho: new Map(),
            }
            byKey.set(key, bucket)
        }

        const cur = bucket.bestByWho.get(who)
        const better = !cur
            || (isHigher ? r.value > cur.value + EPS : r.value < cur.value - EPS)
            || (Math.abs(r.value - cur.value) <= EPS && r.date && cur.date && r.date < cur.date)
        if (better) bucket.bestByWho.set(who, r)
    }

    const groups = [...byKey.values()].sort((a, b) =>
        ageRank(a.ageGroup) - ageRank(b.ageGroup)
        || summerEvRank(a.event) - summerEvRank(b.event)
        || a.event.localeCompare(b.event)
    )

    return groups.map(g => {
        const rawEntries = [...g.bestByWho.values()].map(r => ({
            name: r.legs || r.name || `${r.club} relay`,
            club: r.club || '',
            mark: r.mark,
            value: r.value,
            date: r.date || '',
            meet: r.meetName || '',
            url: r.url || '',
            age: r.age || '',
            ageGroup: r.age_group || '',
            isRelay: !!r.legs,
        }))

        rawEntries.sort((a, b) => {
            const diff = g.isHigher ? b.value - a.value : a.value - b.value
            if (Math.abs(diff) > EPS) return diff
            if (a.date && b.date && a.date !== b.date) return a.date.localeCompare(b.date)
            return (a.name || '').localeCompare(b.name || '')
        })

        return {
            key: g.key,
            ageGroup: g.ageGroup,
            event: g.event,
            isHigher: g.isHigher,
            entries: assignTieRanks(rawEntries),
        }
    })
}
