import React, { useState, useMemo, useEffect, useRef } from 'react'
import { asset, fetchGz, gradeLabel } from './utils'
import Tip from './Tip'
import { relayRunners } from './postseasonEntries'
import { getPVCSchools, getStateSchools, schoolOf, scoringEventsFor } from './trackCompetitions'
import { buildTrackPerformanceList } from './seasonPerfList'
import './App.css'

const COLLAPSED_ROWS = 25
const LOAD_CONCURRENCY = 6

let champIndexPromise = null
const getChampIndex = () => (champIndexPromise ||= fetch(asset('/data/track_champs/index.json'))
    .then(r => (r.ok ? r.json() : []))
    .then(list => new Set(Array.isArray(list) ? list : []))
    .catch(() => new Set()))

function AthleteLinks({ name, athleteId, team, isRelay, onOpenProfile }) {
    if (!name) return null
    if (!onOpenProfile) return <span>{name}</span>
    if (isRelay) {
        const legs = relayRunners({ athlete_name: name })
        if (!legs.length) return <span>{name}</span>
        return (
            <>
                {legs.map((runner, idx) => (
                    <span key={`${runner}-${idx}`} className="ps-relay-leg-link">
                        <button type="button" className="text-btn ps-athlete-link"
                            onClick={(e) => { e.stopPropagation(); onOpenProfile({ name: runner, team }) }}>{runner}</button>
                        {idx < legs.length - 1 ? ', ' : ''}
                    </span>
                ))}
            </>
        )
    }
    return (
        <button type="button" className="text-btn ps-athlete-link"
            onClick={(e) => { e.stopPropagation(); onOpenProfile({ athleteId, name, team }) }}>{name}</button>
    )
}

function EntryGrade({ entry }) {
    if (entry.isRelay) return null
    if (entry.grade) return <span className="xs-gr"> {gradeLabel(entry.grade)}</span>
    if (entry.grade_est) {
        return <span className="xs-gr"> <Tip tip="Estimated from other years">{gradeLabel(entry.grade_est)}</Tip></span>
    }
    return null
}

/**
 * Unfiltered season-best performance list for Indoor and Outdoor track.
 * Ranks every athlete (and each school's fastest relay) strictly by season best
 * without the Postseason Simulator's event-limit, fatigue, or championship-date drops.
 */
function SeasonPerformanceList({
    performances,
    manifest,
    loadTeamData,
    season,
    followTeam = 'George Stevens Academy',
    runnerId,
    athletes,
    meetLinks,
    onOpenProfile,
}) {
    const yearOptions = useMemo(() => [...new Set(
        (manifest?.teams || []).flatMap(t => t.seasons || [])
            .filter(k => k.endsWith(`_${season}`))
            .map(k => k.split('_')[0])
    )].sort((a, b) => b - a), [manifest, season])

    const [filterYear, setFilterYear] = useState('')
    const [gender, setGender] = useState('Boys')
    const [competitionType, setCompetitionType] = useState('PVC')
    const [selectedEvent, setSelectedEvent] = useState('All')
    const [teamFilter, setTeamFilter] = useState(null)
    const [query, setQuery] = useState('')
    const [expandedEvents, setExpandedEvents] = useState({})

    const activeYear = yearOptions.length
        ? (yearOptions.includes(filterYear) ? filterYear : yearOptions[0])
        : (filterYear || String(new Date().getFullYear()))

    const resetScopedFilters = () => {
        setSelectedEvent('All')
        setTeamFilter(null)
        setExpandedEvents({})
    }

    // Load championship metadata (when available for completed seasons) so the
    // State meet / PVC school roster matches the Postseason Simulator.
    const champKey = activeYear && ['Indoor', 'Outdoor'].includes(season) ? `${activeYear}_${season}` : ''
    const [champState, setChampState] = useState({ key: '', data: null })
    useEffect(() => {
        if (!champKey) return
        let live = true
        getChampIndex().then(ix => {
            if (!live) return
            if (!ix.has(champKey)) {
                setChampState({ key: champKey, data: null })
                return
            }
            fetchGz(asset(`/data/track_champs/${champKey}.json.gz`))
                .then(d => { if (live) setChampState({ key: champKey, data: d }) })
                .catch(() => { if (live) setChampState({ key: champKey, data: null }) })
        })
        return () => { live = false }
    }, [champKey])
    const champFile = champState.key === champKey ? champState.data : null

    const refTeam = followTeam && followTeam !== 'All' ? followTeam : 'George Stevens Academy'

    const baseSchools = useMemo(() => competitionType === 'Everyone' ? null
        : competitionType === 'PVC' ? getPVCSchools(activeYear, season)
        : getStateSchools(activeYear, season, refTeam),
        [competitionType, activeYear, season, refTeam])

    const champIds = useMemo(() => {
        if (!champFile || !baseSchools) return ''
        const refSchool = schoolOf(refTeam, baseSchools)
        const ids = []
        for (const g of ['Boys', 'Girls']) {
            const cs = champFile.champs.filter(c => c.gender === g && (competitionType === 'PVC'
                ? c.kind === 'conf' && /small|all/i.test(c.division || '')
                : c.kind === 'state'))
            const count = c => c.teams.filter(t => schoolOf(t.team, baseSchools)).length
            const ranIn = c => refSchool ? c.teams.some(t => schoolOf(t.team, baseSchools) === refSchool) : false
            cs.sort((a, b) => (ranIn(b) - ranIn(a)) || (count(b) - count(a)))
            if (cs.length) ids.push(cs[0].id)
        }
        return ids.join(',')
    }, [champFile, baseSchools, competitionType, refTeam])

    const champs = useMemo(() => {
        if (!champIds || !champFile) return null
        const ids = champIds.split(',')
        return Object.fromEntries(champFile.champs.filter(c => ids.includes(c.id)).map(c => [c.gender, c]))
    }, [champFile, champIds])

    const activeSchools = useMemo(() => {
        if (!baseSchools) return null
        const out = { ...baseSchools }
        Object.values(champs || {}).forEach(c => c.teams.forEach(t => {
            if (!schoolOf(t.team, out)) out[t.team] = t.team
        }))
        return out
    }, [baseSchools, champs])

    const teamLevel = useMemo(
        () => Object.fromEntries((manifest?.teams || []).map(t => [t.name, t.level])),
        [manifest]
    )

    const targetTeam = useMemo(() => {
        if (!followTeam || followTeam === 'All') return null
        return activeSchools ? schoolOf(followTeam, activeSchools) : followTeam
    }, [followTeam, activeSchools])

    const expectedTeams = useMemo(() => {
        if (!manifest?.teams || !activeYear) return []
        const seasonKey = `${activeYear}_${season}`
        return manifest.teams.filter(t => {
            if (!t.seasons?.includes(seasonKey)) return false
            if (!activeSchools) return t.level !== 'ms'
            return schoolOf(t.name, activeSchools) !== null
        })
    }, [manifest, activeYear, season, activeSchools])

    const loadingState = useMemo(() => {
        if (!expectedTeams.length) {
            return { isLoading: false, expectedCount: 0, loadedCount: 0, loadingTeams: [], percent: 100 }
        }
        const loadedNames = new Set()
        ;(performances || []).forEach(p => {
            if (String(p.year) === String(activeYear) && p.season === season) loadedNames.add(p.team)
        })

        const loadingTeams = expectedTeams.filter(t => !loadedNames.has(t.name))
        const expectedCount = expectedTeams.length
        const loadedCount = expectedCount - loadingTeams.length
        const percent = expectedCount > 0 ? Math.round((loadedCount / expectedCount) * 100) : 100

        return { isLoading: loadingTeams.length > 0, expectedCount, loadedCount, loadingTeams, percent }
    }, [expectedTeams, performances, activeYear, season])

    const loadTeamDataRef = useRef(loadTeamData)
    useEffect(() => { loadTeamDataRef.current = loadTeamData }, [loadTeamData])

    useEffect(() => {
        if (!loadTeamDataRef.current || !activeYear || !expectedTeams.length) return
        const key = `${activeYear}_${season}`
        let cancelled = false
        let nextIdx = 0
        const worker = async () => {
            while (!cancelled && nextIdx < expectedTeams.length) {
                const t = expectedTeams[nextIdx++]
                const loader = loadTeamDataRef.current
                if (loader) await loader(t.slug, [key], t.seasons, t.name)
            }
        }
        const n = Math.min(LOAD_CONCURRENCY, expectedTeams.length)
        for (let i = 0; i < n; i++) worker()
        return () => { cancelled = true }
    }, [expectedTeams, activeYear, season])

    const nameOf = useMemo(() => {
        const m = new Map((athletes || []).map(a => [a.id, a.name]))
        return (id) => m.get(id)
    }, [athletes])

    const eventLists = useMemo(() => buildTrackPerformanceList(performances, {
        year: activeYear,
        season,
        gender,
        activeSchools,
        teamLevel,
        runnerId,
        nameOf,
    }), [performances, activeYear, season, gender, activeSchools, teamLevel, runnerId, nameOf])

    const activeEvent = selectedEvent === 'All' || eventLists.some(g => g.event === selectedEvent)
        ? selectedEvent
        : 'All'

    const scoringEvents = useMemo(() => scoringEventsFor(season), [season])
    const missingEvents = useMemo(() => {
        const scoringKey = n => /^1[01]0m Hurdles$/.test(n) ? '100m/110m Hurdles' : n
        const have = new Set(eventLists.map(g => scoringKey(g.baseName)))
        return scoringEvents.filter(ev => !have.has(ev))
    }, [eventLists, scoringEvents])

    const visibleGroups = useMemo(() => {
        const q = query.trim().toLowerCase()
        const base = activeEvent === 'All'
            ? eventLists
            : eventLists.filter(g => g.event === activeEvent)
        if (!teamFilter && !q) return base
        return base.map(g => ({
            ...g,
            entries: g.entries.filter(e => {
                if (teamFilter && e.team !== teamFilter) return false
                if (q && !`${e.name} ${e.team} ${e.meet}`.toLowerCase().includes(q)) return false
                return true
            }),
        })).filter(g => g.entries.length > 0)
    }, [eventLists, activeEvent, teamFilter, query])

    const totalEntries = useMemo(
        () => visibleGroups.reduce((sum, g) => sum + g.entries.length, 0),
        [visibleGroups]
    )

    const hasNarrowFilter = activeEvent !== 'All' || !!teamFilter || query.trim().length > 0

    return (
        <div className="analyzer-container">
            <div className="analyzer-header">
                <h2>Performance List</h2>
                <p className="subtitle">
                    Season bests in rank order across every event, with no simulator entry limits or scratches.
                </p>
            </div>

            {loadingState.isLoading && (
                <div className="simulation-loading-banner pl-loading-banner">
                    <div className="pl-loading-top">
                        <div className="pl-loading-title">
                            <span className="spinner ps-spinner pl-spinner" />
                            <span>Loading season results...</span>
                        </div>
                        <span className="pl-loading-pct">
                            {loadingState.loadedCount} / {loadingState.expectedCount} Teams ({loadingState.percent}%)
                        </span>
                    </div>
                    <div className="pl-loading-track">
                        <div className="pl-loading-fill" style={{ width: `${loadingState.percent}%` }} />
                    </div>
                    <div className="pl-loading-rem">
                        <span>Remaining:</span>
                        {loadingState.loadingTeams.slice(0, 5).map(t => (
                            <span key={t.slug} className="pl-loading-chip">{t.name}</span>
                        ))}
                        {loadingState.loadingTeams.length > 5 && (
                            <span className="pl-loading-more">+ {loadingState.loadingTeams.length - 5} more</span>
                        )}
                    </div>
                </div>
            )}

            <div className="xs-bar ps-tabs">
                <div className="xs-seg" role="group" aria-label="Gender">
                    {['Boys', 'Girls'].map(x => (
                        <button key={x} type="button" className={x === gender ? 'active' : ''}
                            onClick={() => { setGender(x); resetScopedFilters() }}>{x}</button>
                    ))}
                </div>
            </div>

            <div className="analyzer-controls">
                <div className="filter-bar pl-filters">
                    <div className="filter-group">
                        <label htmlFor="pl-year">Year</label>
                        <select id="pl-year" value={activeYear} onChange={e => { setFilterYear(e.target.value); resetScopedFilters() }}>
                            {yearOptions.map(y => <option key={y} value={y}>{y}</option>)}
                        </select>
                    </div>
                    <div className="filter-group">
                        <label htmlFor="pl-comp">
                            <Tip tip="Filter to PVC Small Schools, the followed team's state meet class, or all high school teams this season">Competition</Tip>
                        </label>
                        <select id="pl-comp" value={competitionType} onChange={e => { setCompetitionType(e.target.value); resetScopedFilters() }}>
                            <option value="PVC">PVC Small Schools</option>
                            <option value="States">State meet</option>
                            <option value="Everyone">Everyone</option>
                        </select>
                    </div>
                    <div className="filter-group">
                        <label htmlFor="pl-event">Event</label>
                        <select id="pl-event" value={activeEvent} onChange={e => setSelectedEvent(e.target.value)}>
                            <option value="All">All events ({eventLists.length})</option>
                            {eventLists.map(g => (
                                <option key={g.event} value={g.event}>
                                    {g.baseName} ({g.entries.length})
                                </option>
                            ))}
                        </select>
                    </div>
                    <div className="record-count">
                        {visibleGroups.length} {visibleGroups.length === 1 ? 'event' : 'events'} · {totalEntries.toLocaleString()} {totalEntries === 1 ? 'entry' : 'entries'}
                    </div>
                </div>
            </div>

            <div className="xs-runner-bar pl-search-bar">
                <input
                    className="xs-search"
                    aria-label="Filter athletes or teams"
                    placeholder="Filter athletes, teams, or meets"
                    value={query}
                    onChange={e => setQuery(e.target.value)}
                />
                {teamFilter && (
                    <button type="button" className="xs-clear" onClick={() => setTeamFilter(null)}>
                        {teamFilter} x
                    </button>
                )}
                {!teamFilter && targetTeam && (
                    <button type="button" className="xs-clear ghost" onClick={() => setTeamFilter(targetTeam)}>
                        {targetTeam}
                    </button>
                )}
            </div>

            {activeEvent === 'All' && !teamFilter && !query.trim() && missingEvents.length > 0 && !loadingState.isLoading && (
                <p className="xs-note ps-missing">No results for: {missingEvents.join(', ')}</p>
            )}

            <div className="analyzer-results">
                {visibleGroups.length > 0 ? (
                    visibleGroups.map(group => {
                        const isExpanded = hasNarrowFilter || !!expandedEvents[group.event]
                        const shown = isExpanded ? group.entries : group.entries.slice(0, COLLAPSED_ROWS)
                        const remaining = group.entries.length - shown.length
                        return (
                            <div key={group.event} className="event-section pl-event-section">
                                <h3 className="event-title">
                                    {group.event}
                                    <span className="event-meta">{season} {activeYear}</span>
                                    <span className="pl-event-count">{group.entries.length}</span>
                                </h3>
                                <div className="table-container">
                                    <table className="performance-table pl-event-table">
                                        <thead>
                                            <tr>
                                                <th className="num pl-col-rank">#</th>
                                                <th>{group.isRelay ? 'Relay' : 'Athlete'}</th>
                                                <th className="pl-col-team">Team</th>
                                                <th className="num">Season Best</th>
                                                <th className="pl-col-date">Date</th>
                                                <th className="pl-col-meet">Meet</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {shown.map((entry, idx) => {
                                                const meetUrl = meetLinks?.[`${entry.year}_${entry.season}`]?.[entry.meet]
                                                return (
                                                    <tr key={`${entry.runner || entry.team}-${idx}`} className={entry.team === targetTeam ? 'xs-follow' : ''}>
                                                        <td className="num pl-col-rank">{entry.rank}</td>
                                                        <td className="athlete-name-cell">
                                                            <div className="ps-name-wrap">
                                                                <AthleteLinks
                                                                    name={entry.name}
                                                                    athleteId={entry.athlete_id}
                                                                    team={entry.rawTeam || entry.team}
                                                                    isRelay={entry.isRelay}
                                                                    onOpenProfile={onOpenProfile}
                                                                />
                                                                <EntryGrade entry={entry} />
                                                            </div>
                                                            <div className="pl-sub-team">{entry.team}</div>
                                                        </td>
                                                        <td className="pl-col-team">
                                                            <button
                                                                type="button"
                                                                className="text-btn pl-team-btn"
                                                                onClick={() => setTeamFilter(prev => prev === entry.team ? null : entry.team)}
                                                            >
                                                                {entry.team}
                                                            </button>
                                                        </td>
                                                        <td className="num mark-cell">
                                                            <div>{entry.mark}</div>
                                                            {entry.date && <div className="pl-m-date">{entry.date}</div>}
                                                        </td>
                                                        <td className="pl-col-date record-date">{entry.date}</td>
                                                        <td className="pl-col-meet">
                                                            {meetUrl
                                                                ? <a className="meet-link" href={meetUrl} target="_blank" rel="noopener noreferrer">{entry.meet}</a>
                                                                : entry.meet}
                                                        </td>
                                                    </tr>
                                                )
                                            })}
                                        </tbody>
                                    </table>
                                </div>
                                {remaining > 0 && (
                                    <button
                                        type="button"
                                        className="xs-more"
                                        onClick={() => setExpandedEvents(prev => ({ ...prev, [group.event]: true }))}
                                    >
                                        Show all {group.entries.length} {group.isRelay ? 'relays' : 'athletes'}
                                    </button>
                                )}
                            </div>
                        )
                    })
                ) : (
                    <div className="empty-state">
                        <p>{loadingState.isLoading ? 'Loading season results...' : 'No results match your filters.'}</p>
                    </div>
                )}
            </div>
        </div>
    )
}

export default SeasonPerformanceList
