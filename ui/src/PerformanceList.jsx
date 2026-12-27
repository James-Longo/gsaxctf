import { Fragment, useState, useMemo, useEffect, useCallback } from 'react'
import { parseMark, formatTime, normalizeEvent, isDistanceEvent, asset, fetchGz } from './utils'
import './App.css'
import Tip from './Tip'
import { eventSlot, slowAfter, chooseEntries, placePoints, entryKey, relayRunners, applyEntryOverrides, estimateLegDetail, estimateLegSeconds, estimateRelayTime, autoAssignRelays, mergeCustomRelays } from './postseasonEntries'

// Typical championship mark vs the mean of an athlete's two best marks that season, as a
// log-scale spread by event family: robust SD of the misses over 164 PVC/EMITL and state
// championships 2003-2026, x1.25 (the scale with the best top-3 Brier score in that backtest).
const CHAMP_SPREAD = {
    sprint: 1.25 * 0.0164, hurdles: 1.25 * 0.0249, distance: 1.25 * 0.0247, relay: 1.25 * 0.0235,
    jumps: 1.25 * 0.0416, throws: 1.25 * 0.0647, walk: 1.25 * 0.0383,
}
const SIMS = 2000

function eventFamily(event) {
    const e = (event || '').toLowerCase()
    if (e.includes('relay')) return 'relay'
    if (e.includes('hurdle')) return 'hurdles'
    if (e.includes('jump') || e.includes('vault')) return 'jumps'
    if (e.includes('shot') || e.includes('discus') || e.includes('javelin')) return 'throws'
    if (e.includes('walk')) return 'walk'
    if (/\b(55|100|200|400)m dash/.test(e)) return 'sprint'
    return 'distance'
}

// A mark on a log scale where lower is better (times as they are, distances negated).
function logMark(mark, event) {
    const p = parseMark(mark, isDistanceEvent(event))
    if (!p.valid || !(p.value > 0)) return null
    return p.isTime ? Math.log(p.value) : -Math.log(p.value)
}

// Chances as the XC page shows them.
// NFHS Rule 2-1-2 (2027 rules book): places scored by the number of teams in the meet,
// individual and relay; 7 or more teams score 6, 7 or 8 places (the meet's choice) in both.
/** A column label for an event: '55H', 'Mile', '4x800', 'HJ'. */
const FIELD_ABBR = { 'High Jump': 'HJ', 'Pole Vault': 'PV', 'Long Jump': 'LJ', 'Triple Jump': 'TJ', 'Shot Put': 'SP', 'Discus': 'DT', 'Javelin': 'JT' }
function shortEvent(key) {
    const e = key.replace(/^(Boys|Girls) /, '')
    if (FIELD_ABBR[e]) return FIELD_ABBR[e]
    if (/Race Walk/.test(e)) return 'Walk'
    return e.replace(/m Relay$/, '').replace(/m Hurdles$/, 'H').replace(/^(\d) Mile Run$/, (_, n) => n === '1' ? 'Mile' : `${n} Mile`)
        .replace(/m (Dash|Run)$/, '')
}

const NFHS_SMALL = {
    2: [[5, 3, 1], [5]],
    3: [[5, 3, 2, 1], [5, 3]],
    4: [[6, 4, 3, 2, 1], [6, 4, 2]],
    5: [[8, 6, 4, 2, 1], [8, 6, 4, 2]],
    6: [[10, 8, 6, 4, 2, 1], [10, 8, 6, 4, 2]],
}
function nfhsTables(teams, big) {
    const small = NFHS_SMALL[Math.max(2, teams)]
    return small ? { ind: small[0], rel: small[1] } : { ind: big, rel: big }
}

// one event's points by place from the per-gender tables
const rulesFor = (tables, event, isRelay) => tables[(event || '').startsWith('Girls') ? 'girls' : 'boys'][isRelay ? 'rel' : 'ind']

const PLACES = ['1st', '2nd', '3rd', '4th+']
const pct = (x) => x == null ? '' : x >= 0.995 ? '>99%' : x > 0 && x < 0.005 ? '<1%' : `${Math.round(x * 100)}%`
const pctCls = (x) => x == null ? '' : x >= 0.5 ? 'xs-hi' : x < 0.02 ? 'xs-lo' : ''

// Small seeded generator, so the same page shows the same chances.
function mulberry32(a) {
    return () => {
        a |= 0; a = (a + 0x6D2B79F5) | 0
        let t = Math.imul(a ^ (a >>> 15), 1 | a)
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296
    }
}

function PostseasonSimulator({ performances, isBetter, manifest, loadTeamData, season, followTeam = 'George Stevens Academy', onOpenProfile }) {
    // Derive the current season and year from today's date.
    const getDefaultSeason = () => {
        const now = new Date();
        const month = now.getMonth() + 1; // 1-indexed
        const year = now.getFullYear();
        if (month >= 4 && month <= 10) {
            return { season: 'Outdoor', year: String(year) };
        } else if (month >= 11) {
            return { season: 'Indoor', year: String(year + 1) };
        } else {
            return { season: 'Indoor', year: String(year) };
        }
    };

    const { season: defaultSeason, year: defaultYear } = getDefaultSeason();

    const [filterYear, setFilterYear] = useState(defaultYear)
    // `season` (from the site's sport switch) pins Indoor or Outdoor
    const [filterSeason, setFilterSeason] = useState(season || defaultSeason)
    useEffect(() => { if (season) setFilterSeason(season) }, [season])
    const [filterEvent] = useState('All')
    const [expandedTeams, setExpandedTeams] = useState({})
    const [gender, setGender] = useState('Boys')
    const g = gender.toLowerCase()
    const ofGender = (event) => (event || '').startsWith(gender)
    const [competitionType, setCompetitionType] = useState('PVC');
    const [view, setView] = useState('entries')
    const [entryOverrides, setEntryOverrides] = useState({})
    const [customRelays, setCustomRelays] = useState({})
    const [entriesTeam, setEntriesTeam] = useState(null)
    const [outcomesEvent, setOutcomesEvent] = useState('All')
    useEffect(() => { setEntryOverrides({}); setCustomRelays({}) }, [filterYear, filterSeason, competitionType])
    useEffect(() => { setOutcomesEvent('All') }, [filterYear, filterSeason, gender, competitionType])
    const squash = (s) => (s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
    // A store team belongs to a listed school when its name contains the
    // school's short key ("Central/Dexter (indoor track)" is Central and
    // Dexter's co-op) or equals the full name; middle schools never do.
    const schoolOf = (teamName, schools) => {
        const t = squash(teamName);
        if (/middle|junior|elementary|grades/i.test(teamName || '')) return null;
        for (const [key, val] of Object.entries(schools || {})) {
            if (key === "Central" && t.includes("maine")) continue;
            if (t.includes(squash(key)) || t === squash(val)) return val;
        }
        return null;
    };

    const getStateSchools = (year, season) => {
        const isOutdoor = (season && season.toLowerCase().includes('outdoor'));
        if (isOutdoor) {
            return {
                "Wells": "Wells High School", "Winslow": "Winslow High School", "Houlton": "Houlton High School",
                "Washington A": "Washington Academy", "Spruce Mountai": "Spruce Mountain High School",
                "Mountain Valle": "Mountain Valley High School", "Maranacook": "Maranacook Community High School",
                "Bucksport": "Bucksport High School", "Mt. View": "Mount View High School",
                "Maine Central": "Maine Central Institute", "Orono": "Orono High School",
                "Lisbon": "Lisbon/Oak Hill", "George Stevens": "George Stevens Academy",
                "Sacopee Valle": "Sacopee Valley High School", "Mattanawcook": "Mattanawcook Academy",
                "Central": "Central High School", "Hall-Dale": "Hall-Dale High School",
                "Dexter": "Dexter Regional High School", "Traip": "Traip Academy",
                "Fort Kent": "Fort Kent Community High School", "Calais": "Calais High School",
                "Sumner": "Sumner Memorial High School", "Winthrop": "Winthrop High School",
                "Kents Hill": "Kents Hill School", "Gould": "Gould Academy",
                "Dirigo": "Dirigo High School", "Mt. Abram": "Mt. Abram High School",
                "Madison": "Madison High School", "Old Orchard": "Old Orchard Beach High School",
                "North Yarmouth": "North Yarmouth Academy", "Maine Coast": "Maine Coast Waldorf School",
                "Monmouth": "Monmouth Academy", "Narraguagus": "Narraguagus High School",
                "Carrabec": "Carrabec High School", "Piscataquis": "Piscataquis Community High School",
                "Telstar": "Telstar Regional High School", "Penquis": "Penquis Valley High School",
                "Wiscasset": "Wiscasset/Boothbay", "Boothbay": "Wiscasset/Boothbay",
                "Buckfield": "Buckfield High School", "Madawaska": "Madawaska High School",
                "Penobscot Vall": "Penobscot Valley High School", "Fort Fairfiel": "Fort Fairfield High School",
                "Searsport": "Searsport District High School", "Richmond": "Richmond High School",
                "Lee": "Lee Academy", "Deer Isle": "Deer Isle-Stonington High School",
                "MSSM": "Maine School of Science and Mathematics", "Washburn": "Washburn District High School",
                "Bangor Chris": "Bangor Christian Schools", "Easton": "Easton High School",
                "Greenville": "Greenville High School", "Blue Hill Harb": "Blue Hill Harbor School",
                "Vinalhaven": "Vinalhaven School", "Greater Portl": "Greater Portland Christian School",
                "Seacoast": "Seacoast Christian School", "Chop Point": "Chop Point School",
                "North Haven": "North Haven Community School"
            };
        }
        return { "George Stevens": "George Stevens Academy", "Orono": "Orono High School", "Bucksport": "Bucksport High School" };
    };

    const getPVCSchools = (year, season) => {
        const isIndoor = (season && season.toLowerCase().includes('indoor'));
        if (isIndoor) {
            return {
                "Bangor Chris": "Bangor Christian Schools", "Bucksport": "Bucksport High School",
                "Central": "Central High School", "Dexter": "Dexter Regional High School",
                "George Stevens": "George Stevens Academy",
                "Mattanawcook": "Mattanawcook Academy", "Orono": "Orono High School",
                "PCHS": "Piscataquis Community High School", "Penquis": "Penquis Valley High School",
                "Searsport": "Searsport District High School", "Sumner": "Sumner/Narragaugus"
            };
        }
        return {
            "Bangor Chris": "Bangor Christian Schools", "Bucksport": "Bucksport High School",
            "Central": "Central High School", "Dexter": "Dexter Regional High School",
            "George Stevens": "George Stevens Academy",
            "Houlton": "Houlton High School", "Jonesport": "Jonesport-Beals High School",
            "Mattanawcook": "Mattanawcook Academy", "Narraguagus": "Narraguagus High School",
            "Orono": "Orono High School", "Penquis": "Penquis Valley High School",
            "Sumner": "Sumner Memorial High School", "Washington A": "Washington Academy"
        };
    };

    // The championship as it happened (backend/track_champ_results.py), one file per season.
    const [champFile, setChampFile] = useState(null)
    useEffect(() => {
        setChampFile(null)
        if (filterYear === 'All' || !['Indoor', 'Outdoor'].includes(filterSeason)) return
        let live = true
        fetchGz(asset(`/data/track_champs/${filterYear}_${filterSeason}.json.gz`))
            .then(d => { if (live) setChampFile(d) })
            .catch(() => {})
        return () => { live = false }
    }, [filterYear, filterSeason])


    const baseSchools = useMemo(() => competitionType === 'Everyone' ? null
        : competitionType === 'PVC' ? getPVCSchools(filterYear, filterSeason) : getStateSchools(filterYear, filterSeason),
        [competitionType, filterYear, filterSeason])

    // This competition's championship per gender: the PVC (indoor: EMITL) small-school
    // meet, or the state meet of the followed team (else the class most listed schools ran in).
    const refTeam = followTeam && followTeam !== 'All' ? followTeam : 'George Stevens Academy'
    const champIds = useMemo(() => {
        const src = champFile
        if (!src || !baseSchools) return ''
        const refSchool = schoolOf(refTeam, baseSchools)
        const ids = []
        for (const g of ['Boys', 'Girls']) {
            const cs = src.champs.filter(c => c.gender === g && (competitionType === 'PVC'
                ? c.kind === 'conf' && /small|all/i.test(c.division || '')
                : c.kind === 'state'))
            const count = c => c.teams.filter(t => schoolOf(t.team, baseSchools)).length
            const ranIn = c => refSchool ? c.teams.some(t => schoolOf(t.team, baseSchools) === refSchool) : false
            cs.sort((a, b) => (ranIn(b) - ranIn(a)) || (count(b) - count(a)))
            if (cs.length) ids.push(cs[0].id)
        }
        return ids.join(',')
    }, [champFile, baseSchools, competitionType, refTeam])
    // (keyed by id, so picking another team in the same class recomputes nothing)
    const champs = useMemo(() => {
        if (!champIds || !champFile) return null
        const ids = champIds.split(',')
        return Object.fromEntries(champFile.champs.filter(c => ids.includes(c.id)).map(c => [c.gender, c]))
    }, [champFile, champIds])

    // The schools in the competition: the listed ones plus anyone else who scored at the meet.
    const activeSchools = useMemo(() => {
        if (!baseSchools) return null
        const out = { ...baseSchools }
        Object.values(champs || {}).forEach(c => c.teams.forEach(t => {
            if (!schoolOf(t.team, out)) out[t.team] = t.team
        }))
        return out
    }, [baseSchools, champs])

    const targetTeam = useMemo(() => {
        if (!followTeam || followTeam === 'All') return null
        return activeSchools ? schoolOf(followTeam, activeSchools) : followTeam
    }, [followTeam, activeSchools])


    // A championship is predicted from results before it, never after.
    const champCutoff = useMemo(() => {
        const cs = Object.values(champs || {})
        if (!cs.length) return null
        const first = cs.reduce((a, b) => (a.date <= b.date ? a : b))
        return { date: first.date, meet: first.file }
    }, [champs])

    const loadingState = useMemo(() => {
        if (!manifest || !manifest.teams || filterYear === 'All' || filterSeason === 'All') {
            return { isLoading: false, expectedCount: 0, loadedCount: 0, loadingTeams: [], percent: 100 };
        }

        const seasonKey = `${filterYear}_${filterSeason}`.replace(' ', '_');

        // Find which teams in manifest belong to the competition AND participate in this season
        const expectedTeams = (manifest.teams || []).filter(t => {
            const participates = t.seasons && t.seasons.includes(seasonKey);
            if (!participates) return false;
            if (!activeSchools) return true;
            return schoolOf(t.name, activeSchools) !== null;
        });

        // Teams with this season's results in hand
        const loadedNames = new Set();
        (performances || []).forEach(p => {
            if (String(p.year) === String(filterYear) && p.season === filterSeason) loadedNames.add(p.team);
        });

        const loadingTeams = expectedTeams.filter(t => !loadedNames.has(t.name));
        const expectedCount = expectedTeams.length;
        const loadedCount = expectedCount - loadingTeams.length;
        const percent = expectedCount > 0 ? Math.round((loadedCount / expectedCount) * 100) : 100;

        return {
            isLoading: loadingTeams.length > 0,
            expectedCount,
            loadedCount,
            loadingTeams,
            percent
        };
    }, [manifest, performances, filterYear, filterSeason, activeSchools]);

    useEffect(() => {
        if (!loadTeamData) return;
        
        // only the season being simulated, not each team's whole history
        const key = `${filterYear}_${filterSeason}`
        loadingState.loadingTeams.forEach(t => loadTeamData(t.slug, [key]));
    }, [loadingState.loadingTeams, loadTeamData, filterYear, filterSeason]);

    const { filteredData, seasons } = useMemo(() => {
        if (!performances) return { filteredData: [], years: [], seasons: [], events: [] };

        // 1. Calculate available Years and Seasons first (from raw data)
        const rawYears = new Set();
        const rawSeasons = new Set();
        performances.forEach(p => {
            if (p.year) rawYears.add(p.year);
            if (p.season) {
                const m = p.season.match(/^(\d{4})\s+(.*)$/);
                if (m) rawSeasons.add(m[2]);
                else rawSeasons.add(p.season);
            }
        });

        // 2. If filters are not set, return empty data but populated options
        if (filterYear === 'All' || filterSeason === 'All') {
            return {
                filteredData: [],
                years: Array.from(rawYears).sort((a, b) => b - a),
                seasons: Array.from(rawSeasons).sort(),
                events: []
            }
        }

        const processed = performances.map(p => {
            let year = p.year;
            let type = p.season;
            if (p.season && p.season.match(/^\d{4}/)) {
                const m = p.season.match(/^(\d{4})\s+(.*)$/);
                year = m[1];
                type = m[2];
            }
            return {
                ...p,
                derivedYear: year,
                derivedType: type,
                pvcTeam: activeSchools ? schoolOf(p.team, activeSchools) : p.team,
                isRelay: p.event.toLowerCase().includes('relay') || p.event.toLowerCase().includes('4x')
            };
        }).filter(p => p.pvcTeam); // Only include valid schools for THIS season

        const matches = (p, filters) => {
            const { year, season, event } = filters;
            return (year === 'All' || p.derivedYear === year) &&
                (season === 'All' || p.derivedType === season) &&
                (event === 'All' || p.event === event);
        };

        const avYears = Array.from(new Set(processed.filter(p => p.derivedType === filterSeason).map(p => p.derivedYear))).sort((a, b) => b - a);
        const avSeasons = Array.from(new Set(processed.map(p => p.derivedType))).sort();
        const avEvents = Array.from(new Set(processed.map(p => p.event))).sort();

        // results from the championship's day on are left out
        const filtered = processed.filter(p => matches(p, { year: filterYear, season: filterSeason, event: filterEvent })
            && !(champCutoff && (p.date || '').slice(0, 10) >= champCutoff.date));

        return {
            filteredData: filtered,
            years: avYears,
            seasons: avSeasons,
            events: avEvents
        };
    }, [performances, filterYear, filterSeason, filterEvent, activeSchools, champCutoff]);

    // the years with this season's results on file
    const yearOptions = useMemo(() => [...new Set((manifest?.teams || []).flatMap(t => t.seasons || [])
        .filter(k => k.endsWith(`_${filterSeason}`)).map(k => k.split('_')[0]))].sort((a, b) => b - a),
        [manifest, filterSeason])
    // the latest of those when the chosen one has none (a season not started yet)
    useEffect(() => {
        if (yearOptions.length && !yearOptions.includes(filterYear)) setFilterYear(yearOptions[0])
    }, [yearOptions, filterYear])

    // Points by place per gender, individual and relay (NFHS Rule 2-1-2, by the number of
    // teams in the meet): 7 or more teams score the championship's own places (its table;
    // else PVC/EMITL six, the MPA state meets eight), fewer teams the rule's smaller tables.
    const SCORING_TABLES = useMemo(() => {
        const out = {}
        for (const G of ['Boys', 'Girls']) {
            const n = new Set(filteredData.filter(p => (p.event || '').startsWith(G)).map(p => p.pvcTeam)).size
            const own = champs?.[G]?.table || Object.values(champs || {})[0]?.table
                || (competitionType === 'States' ? [10, 8, 6, 5, 4, 3, 2, 1] : [10, 8, 6, 4, 2, 1])
            out[G.toLowerCase()] = nfhsTables(n, own)
        }
        return out
    }, [filteredData, champs, competitionType]);

    // Treat Indoor/Outdoor differently: 4 event limit for Outdoor, 3 for Indoor.
    const EVENT_LIMIT = (filterSeason && filterSeason.toLowerCase().includes('indoor')) ? 3 : 4;

    const scrollToEvent = (groupTitle) => {
        const targetId = `event-${groupTitle.replace(/[^a-z0-9]/gi, '-')}`;
        const element = document.getElementById(targetId);
        if (element) {
            const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            element.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'start' });
        }
    };

    // The events in Maine championship meet order: running events as scheduled, then the
    // field events in the order the meets' schedule-order results print them.

    const SCORING_EVENTS = useMemo(() => {
        const indoor = [
            "4x800m Relay", "55m Hurdles", "55m Dash", "1 Mile Run", 
            "400m Dash", "800m Run", "200m Dash", "2 Mile Run", "4x200m Relay",
            "Shot Put", "Long Jump", "Triple Jump", "High Jump", "Pole Vault"
        ];

        const outdoor = [
            "4x800m Relay", "100m/110m Hurdles", "100m Dash", "1600m Race Walk",
            "1600m Run", "4x100m Relay", "400m Dash", "300m Hurdles", 
            "800m Run", "200m Dash", "3200m Run", "4x400m Relay",
            "High Jump", "Long Jump", "Triple Jump", "Javelin", "Discus", "Shot Put", "Pole Vault"
        ];

        if (filterSeason === 'Outdoor') return outdoor;
        return indoor;
    }, [filterSeason]);

    const eventOrder = key => eventSlot(SCORING_EVENTS, key)

    const groupedData = useMemo(() => {
        const groups = {};

        // First group all performances by groupKey -> athleteKey
        const rawGrouped = {};

        const sourceData = filteredData;
        const activeSeason = filterSeason;

        sourceData.forEach(curr => {
            const markUpper = (curr.mark || "").toUpperCase();
            if (['DQ', 'DNF', 'NH', 'DNS', 'NM', 'FOUL', 'SCR', 'ND', 'NT', 'X', 'NWI'].includes(markUpper)) return;

            const normalizedFull = normalizeEvent(curr.event, activeSeason);
            const gender = normalizedFull.startsWith('Girls') ? 'Girls' : (normalizedFull.startsWith('Boys') ? 'Boys' : '');
            const baseName = normalizedFull.replace(/^(Girls|Boys)\s+/, '');
            const originalCanonical = baseName;

            const scoringKey = (baseName === '100m Hurdles' || baseName === '110m Hurdles')
                ? '100m/110m Hurdles'
                : baseName;

            if (!SCORING_EVENTS.includes(scoringKey)) return;

            const canonicalName = baseName;
            const groupKey = `${gender} ${canonicalName} (${curr.derivedType} ${curr.derivedYear})`.trim();

            if (!rawGrouped[groupKey]) {
                rawGrouped[groupKey] = {
                    athletes: {},
                    canonicalName: canonicalName,
                    gender: gender,
                    originalCanonical: originalCanonical,
                    orderIdx: SCORING_EVENTS.indexOf(scoringKey)
                };
            }

            const athleteKey = curr.isRelay ? curr.pvcTeam : `${curr.athlete_id}|${curr.pvcTeam}`;
            if (!rawGrouped[groupKey].athletes[athleteKey]) {
                rawGrouped[groupKey].athletes[athleteKey] = [];
            }
            rawGrouped[groupKey].athletes[athleteKey].push(curr);
        });

        // Now resolve each groupKey -> athleteKey to a single performance record
        Object.entries(rawGrouped).forEach(([groupKey, meta]) => {
            groups[groupKey] = {
                items: {},
                canonicalName: meta.canonicalName,
                gender: meta.gender,
                orderIdx: meta.orderIdx
            };

            Object.entries(meta.athletes).forEach(([athleteKey, perfs]) => {
                if (perfs.length === 0) return;

                let selectedPerf = null;
                perfs.forEach(p => {
                    if (!selectedPerf || isBetter(p.mark, selectedPerf.mark, meta.canonicalName)) {
                        selectedPerf = p;
                    }
                });

                if (selectedPerf) {
                    groups[groupKey].items[athleteKey] = {
                        ...selectedPerf,
                        event: `${meta.gender} ${meta.canonicalName}`.trim(),
                        originalCanonical: meta.originalCanonical
                    };
                }
            });
        });

        const finalGroups = {};
        
        // Sort keys by canonical order, then gender (Girls then Boys)
        const sortedKeys = Object.keys(groups).sort((a, b) => {
            const gA = groups[a];
            const gB = groups[b];
            
            if (gA.orderIdx !== gB.orderIdx) return gA.orderIdx - gB.orderIdx;
            
            if (gA.gender === 'Girls' && gB.gender === 'Boys') return -1;
            if (gA.gender === 'Boys' && gB.gender === 'Girls') return 1;
            return 0;
        });

        sortedKeys.forEach(groupKey => {
            const results = Object.values(groups[groupKey].items);

            results.sort((a, b) => {
                if (isBetter(a.mark, b.mark, groups[groupKey].canonicalName)) return -1;
                if (isBetter(b.mark, a.mark, groups[groupKey].canonicalName)) return 1;
                return 0;
            });

            let currentRank = 1;
            for (let i = 0; i < results.length; i++) {
                if (i > 0 && parseMark(results[i].mark).value !== parseMark(results[i - 1].mark).value) {
                    currentRank = i + 1;
                }
                results[i].calculatedRank = currentRank;
            }

            finalGroups[groupKey] = results;
        });

        return finalGroups;
    }, [filteredData, isBetter, SCORING_EVENTS, filterSeason]);

    const scoreGroups = useCallback((entries) => {
        const rawGroups = {};
        Object.keys(groupedData).forEach(k => { rawGroups[k] = [] });
        entries.forEach(e => {
            if (!rawGroups[e.groupTitle]) rawGroups[e.groupTitle] = [];
            rawGroups[e.groupTitle].push({ ...e });
        });

        const keys = Object.keys(rawGroups).filter(k => rawGroups[k].length > 0).sort((a, b) => {
            const evA = rawGroups[a][0]?.event || '';
            const evB = rawGroups[b][0]?.event || '';
            const oa = eventSlot(SCORING_EVENTS, evA);
            const ob = eventSlot(SCORING_EVENTS, evB);
            if (oa !== ob) return oa - ob;
            const gA = evA.startsWith('Girls') ? 0 : 1;
            const gB = evB.startsWith('Girls') ? 0 : 1;
            return gA - gB;
        });

        const finalGroups = {};
        keys.forEach(k => {
            const results = rawGroups[k];
            const run = r => r.simMark || r.mark;   // a back-to-back second race at its slower time
            results.sort((a, b) => isBetter(run(a), run(b)) ? -1 : isBetter(run(b), run(a)) ? 1 : 0);
            const scoringRules = results.length ? rulesFor(SCORING_TABLES, results[0].event, results[0].isRelay) : []

            placePoints(results, run, scoringRules)
                .forEach(({ rank, pts }, i) => { results[i].calculatedRank = rank; results[i].optimizedPts = pts });
            finalGroups[k] = results;
        });

        return finalGroups;
    }, [groupedData, isBetter, SCORING_TABLES, SCORING_EVENTS]);

    const baselinePlan = useMemo(() => {
        if (filterYear === 'All' || filterSeason === 'All' || Object.keys(groupedData).length === 0) {
            return { individualEntries: [], recordedRelays: [], relayEntries: [], baselineEntries: [], baselineKeys: new Set(), after: null, table: null };
        }

        // 1. Extract all entries
        const individualEntries = [];
        const recordedRelays = [];

        Object.entries(groupedData).forEach(([groupTitle, results]) => {
            results.forEach(res => {
                const entry = { ...res, groupTitle };
                if (res.isRelay) recordedRelays.push(entry);
                else individualEntries.push(entry);
            });
        });

        // 2. Initial Potential Score Pass
        const groups = {};
        [...individualEntries, ...recordedRelays].forEach(e => {
            if (!groups[e.groupTitle]) groups[e.groupTitle] = [];
            groups[e.groupTitle].push(e);
        });

        Object.values(groups).forEach(results => {
            results.sort((a, b) => isBetter(a.mark, b.mark) ? -1 : isBetter(b.mark, a.mark) ? 1 : 0);
            const scoringRules = rulesFor(SCORING_TABLES, results[0].event, results[0].isRelay);

            placePoints(results, r => r.mark, scoringRules)
                .forEach(({ rank, pts }, i) => { results[i].tempRank = rank; results[i].potentialPts = pts });
        });

        // 3. Each athlete's entries: EVENT_LIMIT at most, relay legs included; the second of two
        // back-to-back races is run slower (simMark) and entered only if it still adds points
        const after = slowAfter(SCORING_EVENTS, filteredData, p => normalizeEvent(p.event, filterSeason));
        const table = e => rulesFor(SCORING_TABLES, e.event, e.isRelay);
        const chosen = chooseEntries(individualEntries, recordedRelays, EVENT_LIMIT, { after, table });

        // 4. Every team with 4+ eligible runners is expected to run each scoring relay, even if
        // they haven't run it during the regular season (open slots or 1/4 relay pts > lowest event)
        const seasonRelayBases = SCORING_EVENTS.filter(ev => /Relay/i.test(ev));
        const { baselineEntries, autoRelays } = autoAssignRelays(individualEntries, recordedRelays, chosen, EVENT_LIMIT, {
            seasonRelays: seasonRelayBases,
            season: filterSeason,
            year: filterYear,
            after,
            table,
        });
        const autoByKey = new Map(autoRelays.map(r => [entryKey(r), r]));
        const relayEntries = [
            ...recordedRelays.filter(r => !autoByKey.has(entryKey(r))),
            ...autoRelays,
        ];
        const baselineKeys = new Set(baselineEntries.map(entryKey));

        return { individualEntries, recordedRelays, relayEntries, baselineEntries, baselineKeys, after, table };
    }, [groupedData, filteredData, filterYear, filterSeason, isBetter, EVENT_LIMIT, SCORING_TABLES, SCORING_EVENTS]);

    const baselineTeamPts = useMemo(() => {
        const out = { boys: {}, girls: {} };
        if (!baselinePlan.baselineEntries.length) return out;
        const baseGroups = scoreGroups(baselinePlan.baselineEntries);
        Object.values(baseGroups).forEach(results => {
            if (!results.length) return;
            const eg = (results[0].event || '').toLowerCase().includes('girls') ? 'girls' : 'boys';
            results.forEach(res => {
                if (res.optimizedPts > 0) out[eg][res.pvcTeam] = (out[eg][res.pvcTeam] || 0) + res.optimizedPts;
            });
        });
        return out;
    }, [baselinePlan.baselineEntries, scoreGroups]);

    const mergedState = useMemo(() => mergeCustomRelays(
        baselinePlan.relayEntries, customRelays, entryOverrides, { season: filterSeason, year: filterYear }
    ), [baselinePlan.relayEntries, customRelays, entryOverrides, filterSeason, filterYear]);

    const optimizedData = useMemo(() => {
        if (filterYear === 'All' || filterSeason === 'All' || Object.keys(groupedData).length === 0) {
            return groupedData;
        }
        const { individualEntries, baselineEntries, after, table } = baselinePlan;
        const finalEntries = applyEntryOverrides(individualEntries, mergedState.relays, baselineEntries, mergedState.overrides, { after, table });
        return scoreGroups(finalEntries);
    }, [groupedData, filterYear, filterSeason, baselinePlan, mergedState, scoreGroups]);

    const overrideSummary = useMemo(() => {
        const keysByTeam = {};
        const allKeys = [];
        const customKeysByTeam = {};
        const allCustomKeys = [];
        const changesByTeam = {};
        let totalChanges = 0;

        const candidates = [...baselinePlan.individualEntries, ...baselinePlan.relayEntries];
        candidates.forEach(e => {
            if (!(e.event || '').startsWith(gender)) return;
            const k = entryKey(e);
            if (!Object.prototype.hasOwnProperty.call(entryOverrides, k)) return;
            if (Object.prototype.hasOwnProperty.call(customRelays, k)) return;
            totalChanges++;
            allKeys.push(k);
            changesByTeam[e.pvcTeam] = (changesByTeam[e.pvcTeam] || 0) + 1;
            if (!keysByTeam[e.pvcTeam]) keysByTeam[e.pvcTeam] = [];
            keysByTeam[e.pvcTeam].push(k);
        });

        Object.entries(customRelays).forEach(([k, c]) => {
            if (!c || !(c.event || '').startsWith(gender)) return;
            totalChanges++;
            allCustomKeys.push(k);
            changesByTeam[c.team] = (changesByTeam[c.team] || 0) + 1;
            if (!customKeysByTeam[c.team]) customKeysByTeam[c.team] = [];
            customKeysByTeam[c.team].push(k);
        });

        const countsByTeam = {};
        Object.values(optimizedData).forEach(results => {
            if (!results.length || !(results[0].event || '').startsWith(gender)) return;
            results.forEach(r => {
                const t = r.pvcTeam;
                if (!countsByTeam[t]) countsByTeam[t] = {};
                if (r.isRelay) {
                    relayRunners(r).forEach(n => { countsByTeam[t][n] = (countsByTeam[t][n] || 0) + 1 });
                } else {
                    countsByTeam[t][r.athlete_name] = (countsByTeam[t][r.athlete_name] || 0) + 1;
                }
            });
        });

        const overLimitByTeam = {};
        let totalOverLimit = 0;
        Object.entries(countsByTeam).forEach(([team, map]) => {
            const over = Object.entries(map)
                .filter(([, count]) => count > EVENT_LIMIT)
                .map(([name, count]) => ({ name, count }))
                .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
            if (over.length) {
                overLimitByTeam[team] = over;
                totalOverLimit += over.length;
            }
        });

        const modifiedTeams = Object.keys(changesByTeam).sort((a, b) => changesByTeam[b] - changesByTeam[a] || a.localeCompare(b));
        return { totalChanges, changesByTeam, keysByTeam, allKeys, customKeysByTeam, allCustomKeys, modifiedTeams, overLimitByTeam, totalOverLimit };
    }, [baselinePlan.individualEntries, baselinePlan.relayEntries, entryOverrides, customRelays, optimizedData, gender, EVENT_LIMIT]);

    const toggleEntry = useCallback((entry) => {
        const k = entryKey(entry);
        if (entry.isRelay && Object.prototype.hasOwnProperty.call(customRelays, k)) {
            setCustomRelays(prev => {
                const c = prev[k];
                if (!c) return prev;
                return { ...prev, [k]: { ...c, active: !c.active } };
            });
            return;
        }
        const inBase = baselinePlan.baselineKeys.has(k);
        setEntryOverrides(prev => {
            const cur = Object.prototype.hasOwnProperty.call(prev, k) ? prev[k] : inBase;
            const nextVal = !cur;
            if (nextVal === inBase) {
                if (!Object.prototype.hasOwnProperty.call(prev, k)) return prev;
                const copy = { ...prev };
                delete copy[k];
                return copy;
            }
            return { ...prev, [k]: nextVal };
        });
    }, [baselinePlan.baselineKeys, customRelays]);

    const saveCustomRelay = useCallback((team, event, payload) => {
        const k = `rel|${team}|${event}`;
        setCustomRelays(prev => {
            if (!payload) {
                if (!Object.prototype.hasOwnProperty.call(prev, k)) return prev;
                const copy = { ...prev };
                delete copy[k];
                return copy;
            }
            return { ...prev, [k]: { team, event, ...payload } };
        });
        // Clear any plain toggle override for the same relay so customRelays owns its state
        setEntryOverrides(prev => {
            if (!Object.prototype.hasOwnProperty.call(prev, k)) return prev;
            const copy = { ...prev };
            delete copy[k];
            return copy;
        });
    }, []);

    const resetTeamEntries = useCallback((team) => {
        const keys = overrideSummary.keysByTeam[team];
        const cKeys = overrideSummary.customKeysByTeam[team];
        if (keys && keys.length) {
            setEntryOverrides(prev => {
                const copy = { ...prev };
                keys.forEach(k => delete copy[k]);
                return copy;
            });
        }
        if (cKeys && cKeys.length) {
            setCustomRelays(prev => {
                const copy = { ...prev };
                cKeys.forEach(k => delete copy[k]);
                return copy;
            });
        }
    }, [overrideSummary.keysByTeam, overrideSummary.customKeysByTeam]);

    const resetAllEntries = useCallback(() => {
        const keys = overrideSummary.allKeys;
        const cKeys = overrideSummary.allCustomKeys;
        if (keys.length) {
            setEntryOverrides(prev => {
                const copy = { ...prev };
                keys.forEach(k => delete copy[k]);
                return copy;
            });
        }
        if (cKeys.length) {
            setCustomRelays(prev => {
                const copy = { ...prev };
                cKeys.forEach(k => delete copy[k]);
                return copy;
            });
        }
    }, [overrideSummary.allKeys, overrideSummary.allCustomKeys]);

    const optimizedTeamScores = useMemo(() => {
        if (filterYear === 'All' || filterSeason === 'All') return { incomplete: true };

        const scores = { boys: {}, girls: {} };

        Object.entries(optimizedData).forEach(([groupTitle, results]) => {
            if (results.length === 0) return;
            // Derive gender from event name if not present
            const eventName = results[0].event || "";
            const gender = eventName.toLowerCase().includes('girls') ? 'girls' : 'boys';

            results.forEach(res => {
                if (res.optimizedPts > 0) {
                    const team = res.pvcTeam;
                    if (!scores[gender][team]) scores[gender][team] = { total: 0, breakdown: [] };
                    scores[gender][team].total += res.optimizedPts;
                    scores[gender][team].breakdown.push({
                        event: res.event,
                        athlete: res.athlete_name || "Unknown",
                        athlete_id: res.athlete_id,
                        isRelay: !!res.isRelay,
                        team,
                        mark: res.mark,
                        pts: res.optimizedPts,
                        groupTitle: groupTitle
                    });
                }
            });
        });

        const formatScores = (scoreMap) => Object.entries(scoreMap)
            .sort((a, b) => b[1].total - a[1].total)
            .map(([team, data]) => ({
                team,
                pts: data.total,
                breakdown: data.breakdown.sort((a, b) => b.pts - a.pts)
            }));

        return {
            boys: formatScores(scores.boys),
            girls: formatScores(scores.girls)
        };
    }, [optimizedData, filterYear, filterSeason]);

    // Each athlete's marks this season, on a log scale where lower is better.
    const seasonMarks = useMemo(() => {
        const out = {}
        filteredData.forEach(p => {
            const v = logMark(p.mark, p.event)
            if (v == null) return
            const k = `${normalizeEvent(p.event, filterSeason)}|${p.isRelay ? p.pvcTeam : `${p.athlete_id}|${p.pvcTeam}`}`;
            (out[k] = out[k] || []).push(v)
        })
        return out
    }, [filteredData, filterSeason])

    // Each team's chance of finishing 1st, 2nd, 3rd and 4th or lower: the predicted entries'
    // meet run SIMS times, each mark drawn around the mean of the athlete's two best marks
    // (a back-to-back second race that much slower) with the event family's championship-day
    // spread (CHAMP_SPREAD).
    const placeOdds = useMemo(() => {
        const out = { boys: {}, girls: {}, exp: {} }   // exp: team -> event -> mean points
        if (loadingState.isLoading) return out   // once, when every team's results are in
        const rand = mulberry32(1)
        const gauss = () => Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(2 * Math.PI * rand())
        const events = []
        Object.values(optimizedData).forEach(results => {
            if (!results.length) return
            const eg = (results[0].event || '').startsWith('Girls') ? 'girls' : 'boys'
            if (eg !== g) return
            const sd = CHAMP_SPREAD[eventFamily(results[0].event)]
            const rows = results.map(r => {
                const own = (r.isCustomRelay || r.isAutoRelay) ? [] : (seasonMarks[`${r.event}|${r.isRelay ? r.pvcTeam : `${r.athlete_id}|${r.pvcTeam}`}`] || []).slice().sort((a, b) => a - b)
                const best = own.length ? own.slice(0, 2) : [logMark(r.mark, r.event)]
                return best[0] == null ? null : { team: r.pvcTeam, mu: (best[0] + (best[1] ?? best[0])) / 2 + Math.log(1 + (r.slow || 0)) }
            }).filter(Boolean)
            if (rows.length) events.push({ key: results[0].event, sd, rows, tab: rulesFor(SCORING_TABLES, results[0].event, results[0].isRelay) })
        })
        const K = Math.max(1, ...events.map(e => e.tab.length))
        {
            const teams = [...new Set(events.flatMap(e => e.rows.map(r => r.team)))]
            const ti = new Map(teams.map((t, i) => [t, i]))
            const evs = events.map(e => ({ key: e.key, got: new Float64Array(teams.length), tab: e.tab, sd: e.sd, mu: Float64Array.from(e.rows, r => r.mu), team: Int32Array.from(e.rows, r => ti.get(r.team)) }))
            const counts = teams.map(() => [0, 0, 0, 0])
            const pts = new Float64Array(teams.length)
            const topV = new Float64Array(K), topT = new Int32Array(K)
            for (let s = 0; s < SIMS; s++) {
                pts.fill(0)
                for (const { tab, sd, mu, team, got } of evs) {
                    // the K best draws, kept sorted by insertion
                    let n = 0
                    for (let i = 0; i < mu.length; i++) {
                        const v = mu[i] + sd * gauss()
                        if (n === K && v >= topV[K - 1]) continue
                        let j = n < K ? n++ : K - 1
                        while (j > 0 && topV[j - 1] > v) { topV[j] = topV[j - 1]; topT[j] = topT[j - 1]; j-- }
                        topV[j] = v; topT[j] = team[i]
                    }
                    for (let p = 0; p < n && p < tab.length; p++) { pts[topT[p]] += tab[p]; got[topT[p]] += tab[p] }
                }
                // top three teams this sim
                let a = -1, b = -1, c = -1
                for (let t = 0; t < teams.length; t++) {
                    if (a < 0 || pts[t] > pts[a]) { c = b; b = a; a = t }
                    else if (b < 0 || pts[t] > pts[b]) { c = b; b = t }
                    else if (c < 0 || pts[t] > pts[c]) c = t
                }
                for (let t = 0; t < teams.length; t++) counts[t][t === a ? 0 : t === b ? 1 : t === c ? 2 : 3]++
            }
            teams.forEach((t, i) => { out[g][t] = counts[i].map(n => n / SIMS) })
            teams.forEach((t, i) => { out.exp[t] = Object.fromEntries(evs.map(e => [e.key, e.got[i] / SIMS])) })
        }
        return out
    }, [optimizedData, seasonMarks, SCORING_TABLES, loadingState.isLoading, g])

    // What happened at the championship, in the simulator's names: per gender the
    // team order and each event's places, keyed like the event sections ('Girls 55m Hurdles').
    const actual = useMemo(() => {
        if (!champs) return null
        const teamOf = t => (activeSchools && schoolOf(t, activeSchools)) || t
        const out = {}
        Object.entries(champs).forEach(([g, c]) => {
            const totals = {}
            c.teams.forEach(t => { const k = teamOf(t.team); totals[k] = (totals[k] || 0) + (t.official ?? t.score) })
            const scores = Object.values(totals)
            const teams = Object.entries(totals).sort((a, b) => b[1] - a[1])
                .map(([team, score]) => ({ team, score, place: 1 + scores.filter(x => x > score).length }))
            const events = {}
            Object.entries(c.events).forEach(([ev, rows]) => {
                events[normalizeEvent(`${g} ${ev}`, filterSeason)] = rows.map(r => ({ ...r, team: teamOf(r.t) }))
            })
            out[g.toLowerCase()] = { champ: c, teams, events }
        })
        return out
    }, [champs, activeSchools, filterSeason])

    const rowKey = (name, team, isRelay) => isRelay ? `relay|${team}` : `${squash(name)}|${team}`

    // One event: the predicted entries beside their result, then scorers the prediction left out.
    const eventRows = (results) => {
        const g = (results[0].event || '').startsWith('Girls') ? 'girls' : 'boys'
        const act = actual?.[g]?.events[results[0].event]
        if (!act) return { rows: results.map(r => ({ pred: r })), act: null }
        const isRelay = !!results[0].isRelay
        const byKey = new Map(act.map(a => [rowKey(a.n, a.team, isRelay), a]))
        const used = new Set()
        const rows = results.map(r => {
            const k = rowKey(r.athlete_name, r.pvcTeam, isRelay)
            const a = byKey.get(k)
            if (a) used.add(k)
            return { pred: r, act: a }
        })
        act.forEach(a => {
            const k = rowKey(a.n, a.team, isRelay)
            if (a.pts && !used.has(k)) rows.push({ act: a })
        })
        return { rows, act }
    }

    return (
        <div className="analyzer-container">
            <div className="analyzer-header">
                <h2>Postseason Simulator</h2>
            </div>

            {loadingState.isLoading && (
                <div className="simulation-loading-banner" style={{
                    backgroundColor: 'rgba(128, 0, 0, 0.04)',
                    border: '1px solid rgba(128, 0, 0, 0.12)',
                    color: '#600000',
                    padding: '16px',
                    borderRadius: '10px',
                    marginBottom: '10px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '10px',
                    fontSize: '0.9rem',
                    fontWeight: '600',
                    boxShadow: '0 2px 8px rgba(0, 0, 0, 0.02)'
                }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                            <span className="spinner ps-spinner" style={{
                                width: '14px',
                                height: '14px',
                                border: '2px solid rgba(128, 0, 0, 0.2)',
                                borderTop: '2px solid #800000',
                                borderRadius: '50%',
                                display: 'inline-block'
                            }} />
                            <span>Loading postseason team results...</span>
                        </div>
                        <span style={{ fontSize: '0.85rem', color: '#718096' }}>
                            {loadingState.loadedCount} / {loadingState.expectedCount} Teams ({loadingState.percent}%)
                        </span>
                    </div>
                    <div style={{
                        width: '100%',
                        height: '6px',
                        backgroundColor: 'rgba(0, 0, 0, 0.05)',
                        borderRadius: '3px',
                        overflow: 'hidden'
                    }}>
                        <div style={{
                            width: `${loadingState.percent}%`,
                            height: '100%',
                            backgroundColor: '#800000',
                            borderRadius: '3px',
                            transition: 'width 0.4s cubic-bezier(0.4, 0, 0.2, 1)'
                        }} />
                    </div>
                    <div style={{ fontSize: '0.75rem', fontWeight: 'normal', color: '#718096', display: 'flex', flexWrap: 'wrap', gap: '6px', alignItems: 'center' }}>
                        <span>Remaining:</span>
                        {loadingState.loadingTeams.slice(0, 5).map(t => (
                            <span key={t.slug} style={{ background: 'rgba(0,0,0,0.04)', padding: '2px 6px', borderRadius: '4px', fontSize: '0.7rem' }}>
                                {t.name}
                            </span>
                        ))}
                        {loadingState.loadingTeams.length > 5 && (
                            <span style={{ fontSize: '0.7rem', fontStyle: 'italic' }}>
                                + {loadingState.loadingTeams.length - 5} more
                            </span>
                        )}
                    </div>
                </div>
            )}

            <div className="xs-bar ps-tabs">
                <div className="xs-seg" role="group" aria-label="View">
                    <Tip styled className={view === 'entries' ? 'active' : ''} onClick={() => setView('entries')}
                        tip={`Every team optimizes its own entries from this season's marks, relay legs included (${EVENT_LIMIT} events at most; a race right after another is slowed, and entered only if it still adds points). Click cells to adjust any team's entries.`}>
                        Entries{overrideSummary.totalChanges > 0 ? ` (${overrideSummary.totalChanges})` : ''}
                    </Tip>
                    <Tip styled className={view === 'outcomes' ? 'active' : ''} onClick={() => setView('outcomes')}
                        tip="Team and event results simulated from the active entries">Outcomes</Tip>
                </div>
                <div className="xs-seg" role="group" aria-label="Gender">
                    {['Boys', 'Girls'].map(x => (
                        <button key={x} className={x === gender ? 'active' : ''} onClick={() => setGender(x)}>{x}</button>
                    ))}
                </div>
            </div>

            <div className="analyzer-controls">
                <div className="filter-bar analyzer-filters">
                    <div className="filter-group">
                        <label>Year</label>
                        <select value={filterYear} onChange={e => setFilterYear(e.target.value)}>
                            {yearOptions.map(y => <option key={y} value={y}>{y}</option>)}
                        </select>
                    </div>
                    {!season && (
                    <div className="filter-group">
                        <label>Season</label>
                        <select value={filterSeason} onChange={e => setFilterSeason(e.target.value)}>
                            <option value="All">All Seasons</option>
                            {seasons.map(s => <option key={s} value={s}>{s}</option>)}
                        </select>
                    </div>
                    )}
                    <div className="filter-group">
                        <label><Tip tip="Every team optimizes its own entries. State meet uses the followed team's state class.">Competition</Tip></label>
                        <select value={competitionType} onChange={e => setCompetitionType(e.target.value)}>
                            <option value="PVC">PVC Small Schools</option>
                            <option value="States">State meet</option>
                            <option value="Everyone">Everyone</option>
                        </select>
                    </div>
                    <div className="record-count">{`${filteredData.length} Results`}</div>
                </div>
            </div>

            {view === 'entries' && <SeasonEntries
                allIndividual={baselinePlan.individualEntries}
                recordedRelays={baselinePlan.recordedRelays}
                baselineRelays={baselinePlan.relayEntries}
                baselineKeys={baselinePlan.baselineKeys}
                allRelays={mergedState.relays}
                seasonRelays={SCORING_EVENTS.filter(ev => /Relay/i.test(ev)).map(ev => `${gender} ${ev}`)}
                season={filterSeason}
                customRelays={customRelays}
                activeData={optimizedData}
                overrides={mergedState.overrides}
                onToggle={toggleEntry}
                onSaveCustomRelay={saveCustomRelay}
                onResetTeam={resetTeamEntries}
                onResetAll={resetAllEntries}
                overrideSummary={overrideSummary}
                eventLimit={EVENT_LIMIT}
                ofGender={ofGender}
                standings={optimizedTeamScores[g] || []}
                baselinePts={baselineTeamPts[g] || {}}
                odds={placeOdds[g] || {}}
                selectedTeam={entriesTeam}
                onSelectTeam={setEntriesTeam}
                targetTeam={targetTeam}
                order={eventOrder}
                actual={actual?.[g]}
                squash={squash}
                meet={champCutoff?.meet}
                onOpenProfile={onOpenProfile} />}

            {view === 'outcomes' && <>
            {overrideSummary.totalChanges > 0 && (
                <div className="ps-custom-bar">
                    <div className="ps-custom-info">
                        <strong>Custom entries</strong>
                        <span>
                            {overrideSummary.totalChanges} {overrideSummary.totalChanges === 1 ? 'change' : 'changes'} across{' '}
                            {overrideSummary.modifiedTeams.map((t, idx) => (
                                <Fragment key={t}>
                                    {idx > 0 ? ', ' : ''}
                                    <button type="button" className="text-btn ps-link-btn"
                                        onClick={() => { setEntriesTeam(t); setView('entries') }}>{t}</button>
                                </Fragment>
                            ))}
                        </span>
                        {overrideSummary.totalOverLimit > 0 && (
                            <span className="ps-limit-pill">
                                {overrideSummary.totalOverLimit} {overrideSummary.totalOverLimit === 1 ? 'athlete' : 'athletes'} over {EVENT_LIMIT}-event limit
                            </span>
                        )}
                    </div>
                    <div className="ps-custom-actions">
                        <button type="button" className="ps-action-btn" onClick={() => setView('entries')}>Edit entries</button>
                        <button type="button" className="ps-action-btn ps-action-reset" onClick={resetAllEntries}>Reset to auto</button>
                    </div>
                </div>
            )}

            {optimizedTeamScores && !optimizedTeamScores.incomplete && (() => {
                const pts = Object.fromEntries(optimizedTeamScores[g].map(t => [t.team, t]))
                const odds = placeOdds[g]
                const basePts = baselineTeamPts[g] || {}
                // season-best points order; teams with entries but no points after them
                const teams = [...optimizedTeamScores[g].map(t => t.team),
                    ...Object.keys(odds).filter(t => !pts[t]).sort((a, b) => (odds[a][3] - odds[b][3]))]
                const scoringKey = n => /^1[01]0m Hurdles$/.test(n) ? '100m/110m Hurdles' : n
                const have = new Set(Object.values(optimizedData).filter(rs => rs.length && ofGender(rs[0].event)).map(rs => scoringKey(rs[0].originalCanonical)))
                const missing = SCORING_EVENTS.filter(ev => !have.has(ev))
                return (
                    <div className="ps-standings">
                        {missing.length > 0 && <p className="xs-note ps-missing">No results for: {missing.join(', ')}</p>}
                        <div className="table-container">
                            <table className="performance-table xs-table ps-standings-table">
                                <thead>
                                    <tr>
                                        <th className="num">#</th><th>Team</th>
                                        {PLACES.map((p, idx) => (
                                            <th key={p} className={`num ${idx === 3 ? 'ps-col-hide-m' : ''}`}>
                                                <Tip tip={`Share of ${SIMS} simulated meets, marks varying as at past championships`}>{p}</Tip>
                                            </th>
                                        ))}
                                        <th className="num"><Tip tip="Points with each team's active entries at their season bests">Pts</Tip></th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {teams.length === 0 && <tr><td colSpan={7} className="xs-empty">No results.</td></tr>}
                                    {teams.map((team, i) => {
                                        const key = `${team}-${g}`
                                        const o = odds[team]
                                        const curPts = pts[team]?.pts ?? 0
                                        const delta = overrideSummary.totalChanges > 0 ? curPts - (basePts[team] ?? 0) : 0
                                        return (
                                            <Fragment key={team}>
                                                <tr className={`xs-team ${team === targetTeam ? 'xs-follow' : ''} ${expandedTeams[key] ? 'xs-sel' : ''}`}
                                                    onClick={() => setExpandedTeams(prev => ({ ...prev, [key]: !prev[key] }))}>
                                                    <td className="num">{i + 1}</td>
                                                    <td>
                                                        <button type="button" className="text-btn" aria-expanded={!!expandedTeams[key]}
                                                            onClick={(e) => { e.stopPropagation(); setExpandedTeams(prev => ({ ...prev, [key]: !prev[key] })) }}>{team}</button>
                                                        {overrideSummary.changesByTeam[team] > 0 && (
                                                            <span className="xs-chip ps-edited-chip">edited</span>
                                                        )}
                                                    </td>
                                                    {[0, 1, 2, 3].map(k => (
                                                        <td key={k} className={`num ${k < 3 ? pctCls(o?.[k]) : 'xs-plain ps-col-hide-m'}`}>{o ? pct(o[k]) : ''}</td>
                                                    ))}
                                                    <td className="num">
                                                        {curPts.toFixed(1)}
                                                        {Math.abs(delta) >= 0.05 && (
                                                            <span className={`ps-delta ${delta > 0 ? 'ps-delta-up' : 'ps-delta-dn'}`}>
                                                                {delta > 0 ? '+' : '−'}{Math.abs(delta).toFixed(1)}
                                                            </span>
                                                        )}
                                                    </td>
                                                </tr>
                                                {expandedTeams[key] && pts[team] && (
                                                    <tr className="ps-breakdown"><td colSpan={7}>
                                                        {pts[team].breakdown.map((item, j) => (
                                                            <div key={j} className="breakdown-row">
                                                                <button type="button" className="text-btn b-event clickable-event" onClick={(e) => { e.stopPropagation(); setOutcomesEvent('All'); scrollToEvent(item.groupTitle) }}>{item.event.replace(/^(Boys|Girls) /, '')}</button>
                                                                <span className="b-athlete">
                                                                    <AthleteLinks name={item.athlete} athleteId={item.athlete_id} team={item.team} isRelay={item.isRelay} onOpenProfile={onOpenProfile} />
                                                                </span>
                                                                <span className="b-pts">+{item.pts.toFixed(1)}</span>
                                                            </div>
                                                        ))}
                                                    </td></tr>
                                                )}
                                            </Fragment>
                                        )
                                    })}
                                </tbody>
                            </table>
                        </div>
                    </div>
                )
            })()}

            {optimizedTeamScores && !optimizedTeamScores.incomplete && (() => {
                const exp = placeOdds.exp
                const teams = [...optimizedTeamScores[g].map(t => t.team), ...Object.keys(placeOdds[g]).filter(t => !optimizedTeamScores[g].some(x => x.team === t))]
                    .filter(t => exp[t])
                const events = [...new Set(teams.flatMap(t => Object.keys(exp[t])))].sort((a, b) => eventOrder(a) - eventOrder(b))
                if (!teams.length || !events.length) return null
                const total = t => events.reduce((s, ev) => s + (exp[t][ev] || 0), 0)
                const cell = v => v >= 0.05 ? v.toFixed(1) : ''
                return (
                    <>
                        <div className="table-container ps-exp ps-desktop-only">
                            <table className="performance-table xs-table ps-entry-grid">
                                <thead>
                                    <tr>
                                        <th><Tip tip={`Expected points: mean of ${SIMS} simulated meets`}>Team</Tip></th>
                                        {events.map(ev => <th key={ev} className="num"><Tip tip={ev.replace(/^(Boys|Girls) /, '')}>{shortEvent(ev)}</Tip></th>)}
                                        <th className="num">Total</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {teams.map(t => (
                                        <tr key={t} className={t === targetTeam ? 'xs-follow' : ''}>
                                            <td>{t}</td>
                                            {events.map(ev => <td key={ev} className="num">{cell(exp[t][ev] || 0)}</td>)}
                                            <td className="num ps-exp-total">{total(t).toFixed(1)}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>

                        <div className="ps-exp-cards ps-mobile-only" aria-label="Expected points by event">
                            <h3 className="ps-section-h">Expected points by event</h3>
                            {teams.map(t => {
                                const tot = total(t)
                                if (tot < 0.05) return null
                                const scoringEvs = events
                                    .map(ev => ({ ev, v: exp[t][ev] || 0 }))
                                    .filter(x => x.v >= 0.05)
                                    .sort((a, b) => b.v - a.v)
                                return (
                                    <div key={t} className={`ps-exp-card ${t === targetTeam ? 'ps-exp-follow' : ''}`}>
                                        <div className="ps-exp-card-head">
                                            <span className="ps-exp-card-team">{t}</span>
                                            <span className="ps-exp-card-tot">{tot.toFixed(1)}</span>
                                        </div>
                                        <div className="ps-exp-pills">
                                            {scoringEvs.map(({ ev, v }) => (
                                                <span key={ev} className="ps-exp-pill">
                                                    <span className="ps-exp-pill-ev">{shortEvent(ev)}</span>
                                                    <span className="ps-exp-pill-v">{v.toFixed(1)}</span>
                                                </span>
                                            ))}
                                        </div>
                                    </div>
                                )
                            })}
                        </div>
                    </>
                )
            })()}

            {actual && optimizedTeamScores && !optimizedTeamScores.incomplete && (
                <TrackResultPanel actual={actual} predicted={optimizedTeamScores} odds={placeOdds} gender={g} targetTeam={targetTeam} meet={champCutoff?.meet} />
            )}

            {(() => {
                const genderEvents = Object.entries(optimizedData).filter(([, results]) => ofGender(results[0]?.event))
                const visibleEvents = outcomesEvent === 'All'
                    ? genderEvents
                    : genderEvents.filter(([, results]) => results[0]?.event === outcomesEvent)
                return (
                <div className="analyzer-results">
                    {genderEvents.length > 1 && (
                        <div className="ps-event-filter">
                            <label htmlFor="ps-outcomes-event">Event</label>
                            <select id="ps-outcomes-event" value={outcomesEvent} onChange={e => setOutcomesEvent(e.target.value)}>
                                <option value="All">All events ({genderEvents.length})</option>
                                {genderEvents.map(([, results]) => (
                                    <option key={results[0].event} value={results[0].event}>
                                        {results[0].event.replace(/^(Boys|Girls) /, '')}
                                    </option>
                                ))}
                            </select>
                        </div>
                    )}
                    {visibleEvents.length > 0 ? (
                        visibleEvents.map(([groupTitle, results]) => {
                            const { rows, act } = eventRows(results)
                            const isRelayEv = !!results[0]?.isRelay
                            return (
                            <div key={groupTitle} id={`event-${groupTitle.replace(/[^a-z0-9]/gi, '-')}`} className="event-section">
                                <h3 className="event-title">
                                    {results[0].event}
                                    <span className="event-meta">{results[0].derivedType} {results[0].derivedYear}</span>
                                </h3>
                                <div className="table-container">
                                <table className={`performance-table ps-event-table ${act ? 'ps-has-act' : ''}`}>
                                    <thead>
                                        <tr>
                                            <th className="num ps-col-rank"><Tip tip="Rank by the scoring basis">{act ? 'Pred.' : '#'}</Tip></th>
                                            <th>Name</th>
                                            <th className="ps-col-team">Team</th>
                                            <th className="num">Mark</th>
                                            <th className="num ps-col-pts"><Tip tip="Predicted points">Points</Tip></th>
                                            {act && <th className="num ps-act"><Tip tip={`Place at ${champCutoff?.meet || 'the championship'}`}>Place</Tip></th>}
                                            {act && <th className="num ps-col-act-res"><Tip tip="Mark at the championship">Result</Tip></th>}
                                            {act && <th className="num ps-col-act-pts"><Tip tip="Points scored">Pts</Tip></th>}
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {rows.map(({ pred: res, act: a }, idx) => {
                                            const teamName = res ? res.pvcTeam : a.team
                                            const athName = res ? res.athlete_name : a.n
                                            return (
                                            <tr key={idx} className={`${res ? '' : 'ps-unpredicted'} ${teamName === targetTeam ? 'xs-follow' : ''}`}>
                                                <td className="num ps-col-rank">{res ? res.calculatedRank : '–'}</td>
                                                <td className="athlete-name-cell">
                                                    <div className="ps-name-wrap">
                                                        <AthleteLinks name={athName} athleteId={res?.athlete_id} team={teamName} isRelay={isRelayEv} onOpenProfile={onOpenProfile} />
                                                        {!res && <Tip glue className="xs-chip" tip="Scored, but not among the predicted entries">not predicted</Tip>}
                                                    </div>
                                                    <div className="ps-sub-team">{teamName}</div>
                                                </td>
                                                <td className="ps-col-team">{teamName}</td>
                                                <td className="num mark-cell">
                                                    <div>{res ? res.mark : '–'}{res && <SlowChip r={res} />}</div>
                                                    {res && res.optimizedPts > 0 && (
                                                        <div className="ps-m-pts">+{res.optimizedPts.toFixed(1)}</div>
                                                    )}
                                                </td>
                                                <td className="num points-cell ps-col-pts">
                                                    {res && res.optimizedPts > 0 ? `+${res.optimizedPts.toFixed(1)}` : '-'}
                                                </td>
                                                {act && (
                                                    <td className="num ps-act">
                                                        <div><Tip tip={a ? '' : 'Did not compete in this event at the championship'}>{a ? a.pl : '–'}</Tip></div>
                                                        {a && <div className="ps-m-act-detail">{a.m}{a.pts ? <span className="ps-m-pts"> +{a.pts}</span> : ''}</div>}
                                                    </td>
                                                )}
                                                {act && <td className="num mark-cell ps-col-act-res">{a ? a.m : ''}</td>}
                                                {act && <td className="num points-cell ps-col-act-pts">{a?.pts ? `+${a.pts}` : ''}</td>}
                                            </tr>
                                        )})}
                                    </tbody>
                                </table>
                                </div>
                            </div>
                        )})
                    ) : (
                        <div className="empty-state">
                            <p>No results match your filters.</p>
                        </div>
                    )}
                </div>
                )
            })()}
            </>}
        </div>
    );
}

/** Clickable athlete name(s) that open the athlete's profile. For relay entries, each named
 * leg links to that runner's profile; bare school names remain plain text. */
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

/** The slowdown of an entry run right after the athlete's race before ('+3%'). */
function SlowChip({ r }) {
    if (r.slow == null) return null
    const before = r.after.replace(/^(Boys|Girls) /, '')
    return <Tip glue className="xs-chip" tip={r.slow > 0 ? `Right after the ${before}: ${r.simMark}` : `Season best run right after the ${before}`}>
        +{+(100 * r.slow).toFixed(1)}%</Tip>
}

/** One team's entries from this season's marks: every athlete's individual events plus all
 * possible season relays as toggleable legs (estimated via actual leg results or Owen's
 * Predictor); renders a matrix on desktop and tappable Athlete Cards on mobile. */
function SeasonEntries({
    allIndividual, recordedRelays, baselineRelays, baselineKeys, allRelays, seasonRelays, season, customRelays,
    activeData, overrides, onToggle, onSaveCustomRelay, onResetTeam, onResetAll,
    overrideSummary, eventLimit, ofGender, standings, baselinePts, odds,
    selectedTeam, onSelectTeam, targetTeam, order, actual, squash, meet, onOpenProfile
}) {
    const genderInd = allIndividual.filter(e => ofGender(e.event))
    const genderRecRel = recordedRelays.filter(e => ofGender(e.event))
    const genderBaseRel = baselineRelays.filter(e => ofGender(e.event))
    const genderAllRel = allRelays.filter(e => ofGender(e.event))
    const standingMap = Object.fromEntries(standings.map((t, idx) => [t.team, { ...t, rank: idx + 1 }]))
    const scoringTeams = standings.map(t => t.team)
    const otherTeams = [...new Set([...genderInd.map(e => e.pvcTeam), ...genderAllRel.map(e => e.pvcTeam)])]
        .filter(t => !standingMap[t])
        .sort((a, b) => a.localeCompare(b))
    const all = [...scoringTeams, ...otherTeams]
    const team = selectedTeam && all.includes(selectedTeam)
        ? selectedTeam
        : (targetTeam && all.includes(targetTeam) ? targetTeam : all[0])

    const short = ev => ev.replace(/^(Boys|Girls) /, '')
    const check = v => v == null ? '' : v ? ' ✓' : ''
    const ran = (ev, name) => {
        const act = actual?.events[ev]
        if (!act) return null
        return act.some(a => a.team === team && (name == null || squash(a.n) === squash(name)))
    }

    // Active entries for the selected team, indexed by entryKey
    const activeMap = new Map()
    Object.values(activeData).forEach(rs => {
        if (!rs.length || !ofGender(rs[0].event)) return
        rs.forEach(r => { if (r.pvcTeam === team) activeMap.set(entryKey(r), r) })
    })

    // Recorded regular-season relays & baseline (recorded or auto-assigned) relays for this team
    const recRelayMap = {}
    genderRecRel.forEach(r => { if (r.pvcTeam === team) recRelayMap[r.event] = r })
    const baseRelayMap = {}
    genderBaseRel.forEach(r => { if (r.pvcTeam === team) baseRelayMap[r.event] = r })

    // Candidate individual entries, marks map for Owen's Predictor, and roster names
    const candInd = {}, marksByAthlete = {}, athleteIds = {}, rosterSet = new Set()
    genderAllRel.forEach(r => {
        if (r.pvcTeam !== team) return
        relayRunners(r).forEach(n => rosterSet.add(n))
    })
    genderInd.forEach(r => {
        if (r.pvcTeam !== team) return
        rosterSet.add(r.athlete_name)
        if (!candInd[r.athlete_name]) candInd[r.athlete_name] = {}
        candInd[r.athlete_name][r.event] = r
        if (!marksByAthlete[r.athlete_name]) marksByAthlete[r.athlete_name] = {}
        marksByAthlete[r.athlete_name][short(r.event)] = r.mark
        if (r.athlete_id) athleteIds[r.athlete_name] = r.athlete_id
    })

    // Current relay state for every scoring relay of this season
    const relayState = {}
    seasonRelays.forEach(ev => {
        const k = `rel|${team}|${ev}`
        const custom = customRelays[k]
        const baseRel = baseRelayMap[ev]
        const recRel = recRelayMap[ev]
        const actEntry = activeMap.get(k)
        const runners = custom ? (custom.runners || []).filter(Boolean) : (baseRel ? relayRunners(baseRel) : [])
        const mark = custom ? custom.mark : (baseRel ? baseRel.mark : '')
        const isEntered = !!actEntry
        const isMod = !!custom || Object.prototype.hasOwnProperty.call(overrides, k)
        const isEst = !!(actEntry?.isAutoRelay || custom?.isEst || (!recRel && actEntry))
        relayState[ev] = { k, custom, baseRel, recRel, actEntry, runners, mark, isEntered, isMod, isEst }
    })

    // All columns for desktop matrix: every season relay + every individual event the team has marks in
    const events = [...new Set([...seasonRelays, ...Object.values(candInd).flatMap(Object.keys)])]
        .sort((a, b) => order(a) - order(b))

    // Sort athlete rows by baseline potential points so rows never jump around while clicking
    const basePotential = (name) => Object.values(candInd[name] || {}).reduce((t, e) => t + (e.potentialPts || 0), 0)
    const names = [...rosterSet].sort((a, b) =>
        basePotential(b) - basePotential(a)
        || Object.keys(candInd[b] || {}).length - Object.keys(candInd[a] || {}).length
        || a.localeCompare(b))

    const athleteCounts = {}
    names.forEach(n => {
        const indCount = Object.values(candInd[n] || {}).reduce((acc, e) => acc + (activeMap.has(entryKey(e)) ? 1 : 0), 0)
        const relCount = seasonRelays.reduce((acc, ev) => acc + (relayState[ev].isEntered && relayState[ev].runners.includes(n) ? 1 : 0), 0)
        athleteCounts[n] = indCount + relCount
    })

    const teamChanges = overrideSummary.changesByTeam[team] || 0
    const teamOver = overrideSummary.overLimitByTeam[team] || []
    const otherOverTeams = Object.keys(overrideSummary.overLimitByTeam).filter(t => t !== team)

    // Live standings strip: top 5 teams, plus the selected team if outside the top 5
    const rankedTeams = [...scoringTeams, ...otherTeams.filter(t => odds[t]).sort((a, b) => (odds[a][3] - odds[b][3]))]
    const topStrip = rankedTeams.slice(0, 5)
    const extraSelected = team && !topStrip.includes(team) ? team : null

    const renderStripTeam = (t) => {
        const idx = rankedTeams.indexOf(t)
        const rank = idx >= 0 ? idx + 1 : null
        const curPts = standingMap[t]?.pts ?? 0
        const delta = overrideSummary.totalChanges > 0 ? curPts - (baselinePts[t] ?? 0) : 0
        const winPct = odds[t] ? pct(odds[t][0]) : ''
        const edited = (overrideSummary.changesByTeam[t] || 0) > 0
        return (
            <button key={t} type="button"
                className={`ps-live-team ${t === team ? 'active' : ''} ${edited ? 'ps-live-edited' : ''}`}
                onClick={() => onSelectTeam(t)}>
                {rank != null && <span className="ps-live-rank">{rank}.</span>}
                <span className="ps-live-name">{t}</span>
                <span className="ps-live-pts">{curPts.toFixed(1)}</span>
                {Math.abs(delta) >= 0.05 && (
                    <span className={`ps-delta ${delta > 0 ? 'ps-delta-up' : 'ps-delta-dn'}`}>
                        {delta > 0 ? '+' : '−'}{Math.abs(delta).toFixed(1)}
                    </span>
                )}
                {winPct && <span className="ps-live-win">{winPct}</span>}
            </button>
        )
    }

    const sameSet = (a, b) => a.length === b.length && [...a].sort().join('|') === [...b].sort().join('|')

    // Toggle a single athlete on or off a relay directly from their card/row
    const toggleAthleteRelayLeg = (ev, athleteName) => {
        const st = relayState[ev]
        if (!st) return
        const cur = [...st.runners]
        let nextRunners
        if (cur.includes(athleteName)) {
            nextRunners = cur.filter(r => r !== athleteName)
        } else if (cur.length < 4) {
            nextRunners = [...cur, athleteName]
        } else {
            // Already 4 legs: replace the slowest current leg by season result / Owen's Predictor
            let slowIdx = cur.length - 1
            let slowSec = -1
            cur.forEach((r, idx) => {
                const sec = estimateLegSeconds(ev, marksByAthlete[r], { season }) ?? Infinity
                if (sec >= slowSec) { slowSec = sec; slowIdx = idx }
            })
            nextRunners = cur.map((r, idx) => idx === slowIdx ? athleteName : r)
        }

        if (nextRunners.length === 4) {
            const matchesBase = st.baseRel && baselineKeys.has(st.k) && sameSet(nextRunners, relayRunners(st.baseRel))
            if (matchesBase) {
                onSaveCustomRelay(team, ev, null)
                return
            }
            const matchesRec = st.recRel && sameSet(nextRunners, relayRunners(st.recRel))
            const est = estimateRelayTime(ev, nextRunners, marksByAthlete, { season })
            const nextMark = matchesRec ? st.recRel.mark : (est?.mark || st.mark || '')
            const valid = !!(nextMark && parseMark(nextMark).valid)
            onSaveCustomRelay(team, ev, {
                runners: nextRunners,
                mark: nextMark,
                active: valid,
                isEst: !matchesRec,
            })
        } else {
            onSaveCustomRelay(team, ev, {
                runners: nextRunners,
                mark: '',
                active: false,
                isEst: true,
            })
        }
    }

    // Toggle an entire relay on/off from the desktop Relay team row or mobile bottom relay strip
    const toggleWholeRelay = (ev) => {
        const st = relayState[ev]
        if (!st) return
        if (st.isEntered) {
            if (st.custom) onSaveCustomRelay(team, ev, { ...st.custom, active: false })
            else if (st.baseRel) onToggle(st.baseRel)
            return
        }
        if (st.custom) {
            if (st.custom.runners.length === 4 && st.custom.mark && parseMark(st.custom.mark).valid) {
                const matchesBase = st.baseRel && baselineKeys.has(st.k) && sameSet(st.custom.runners, relayRunners(st.baseRel))
                if (matchesBase) onSaveCustomRelay(team, ev, null)
                else onSaveCustomRelay(team, ev, { ...st.custom, active: true })
            }
            return
        }
        if (st.baseRel) onToggle(st.baseRel)
    }

    const fmtLegHint = (det) => {
        if (!det) return ''
        const t = formatTime(det.seconds)
        return det.source === 'result' ? t : `~${t}`
    }

    return (
        <div className="ps-entries">
            {topStrip.length > 0 && (
                <div className="ps-live-standings" aria-label="Projected standings">
                    <span className="ps-live-label">Projected</span>
                    <div className="ps-live-list">
                        {topStrip.map(renderStripTeam)}
                        {extraSelected && <span className="ps-live-sep" aria-hidden="true">|</span>}
                        {extraSelected && renderStripTeam(extraSelected)}
                    </div>
                </div>
            )}

            <div className="filter-bar analyzer-filters ps-entries-bar">
                <div className="filter-group">
                    <label>Team</label>
                    <select value={team || ''} onChange={e => onSelectTeam(e.target.value)}>
                        {all.map(t => {
                            const c = overrideSummary.changesByTeam[t] || 0
                            return <option key={t} value={t}>{c > 0 ? `${t} (${c} edited)` : t}</option>
                        })}
                    </select>
                </div>
                {teamChanges > 0 && (
                    <button type="button" className="ps-action-btn" onClick={() => onResetTeam(team)}>Reset team</button>
                )}
                {overrideSummary.totalChanges > 0 && (
                    <button type="button" className="ps-action-btn ps-action-reset" onClick={onResetAll}>
                        Reset all ({overrideSummary.totalChanges})
                    </button>
                )}
                <span className="ps-entries-hint">
                    Tap any mark or relay leg to edit (limit: {eventLimit} events)
                </span>
            </div>

            {(teamOver.length > 0 || otherOverTeams.length > 0) && (
                <div className="ps-limit-warn">
                    {teamOver.length > 0 && (
                        <span>
                            Over {eventLimit}-event limit: {teamOver.map(a => `${a.name} (${a.count}/${eventLimit})`).join(', ')}
                        </span>
                    )}
                    {otherOverTeams.length > 0 && (
                        <span>
                            {teamOver.length > 0 ? ' · Also over limit: ' : `Over ${eventLimit}-event limit on: `}
                            {otherOverTeams.map((t, idx) => (
                                <Fragment key={t}>
                                    {idx > 0 ? ', ' : ''}
                                    <button type="button" className="text-btn ps-link-btn" onClick={() => onSelectTeam(t)}>{t}</button>
                                </Fragment>
                            ))}
                        </span>
                    )}
                </div>
            )}

            {names.length === 0 ? (
                <div className="empty-state"><p>No entries.</p></div>
            ) : (
                <>
                    {/* Desktop: full Team x Event matrix (includes all season relays) */}
                    <div className="table-container ps-desktop-only">
                        <table className="performance-table xs-table ps-entry-grid">
                            <thead>
                                <tr>
                                    <th>Athlete</th>
                                    {events.map(ev => <th key={ev} className="num"><Tip tip={short(ev)}>{shortEvent(ev)}</Tip></th>)}
                                </tr>
                            </thead>
                            <tbody>
                                {seasonRelays.length > 0 && (
                                    <tr className="ps-relay-row">
                                        <td>Relay team</td>
                                        {events.map(ev => {
                                            const st = relayState[ev]
                                            if (!st) return <td key={ev} className="num"></td>
                                            const v = st.recRel ? ran(ev) : null
                                            const tipText = [
                                                st.isEntered && st.actEntry.optimizedPts > 0 ? `+${st.actEntry.optimizedPts.toFixed(1)} pts` : '',
                                                st.isEst && st.mark ? 'Estimated from leg marks / Owen\'s Predictor' : '',
                                                st.runners.length ? `Lineup (${st.runners.length}/4): ${st.runners.join(', ')}` : 'No legs selected',
                                                v == null ? '' : v ? `Entered at ${meet || 'the championship'}` : 'Did not enter',
                                                st.isEntered ? 'Click to scratch relay' : (st.runners.length === 4 ? 'Click to enter relay' : 'Select 4 legs below')
                                            ].filter(Boolean).join(' · ')
                                            const btnCls = `ps-cell-btn ${st.isEntered ? 'ps-entered' : 'ps-avail'} ${st.isMod ? (st.isEntered ? 'ps-mod-in' : 'ps-mod-out') : ''}`
                                            return (
                                                <td key={ev} className={`num ${st.isEntered && v ? 'ps-in' : ''}`}>
                                                    <Tip styled className={btnCls} aria-pressed={st.isEntered} onClick={() => toggleWholeRelay(ev)} tip={tipText}>
                                                        <span>{st.mark ? `${st.isEst ? '~' : ''}${st.mark}` : `${st.runners.length}/4`}{check(v)}</span>
                                                        {st.isEntered && st.actEntry.optimizedPts > 0 && (
                                                            <span className="ps-cell-pts">+{+st.actEntry.optimizedPts.toFixed(1)}</span>
                                                        )}
                                                    </Tip>
                                                </td>
                                            )
                                        })}
                                    </tr>
                                )}
                                {names.map(n => {
                                    const indEvs = candInd[n] || {}
                                    const count = athleteCounts[n] || 0
                                    return (
                                        <tr key={n}>
                                            <td className="athlete-name-cell">
                                                <div className="ps-ath-cell">
                                                    <AthleteLinks name={n} athleteId={athleteIds[n]} team={team} isRelay={false} onOpenProfile={onOpenProfile} />
                                                    <span className={`ps-ev-count ${count > eventLimit ? 'ps-over' : count === eventLimit ? 'ps-full' : ''}`}>
                                                        {count}/{eventLimit}
                                                    </span>
                                                </div>
                                            </td>
                                            {events.map(ev => {
                                                const st = relayState[ev]
                                                if (st) {
                                                    const inLineup = st.runners.includes(n)
                                                    const isActiveLeg = inLineup && st.isEntered
                                                    const isDraftLeg = inLineup && !st.isEntered
                                                    const legDet = estimateLegDetail(ev, marksByAthlete[n], { season })
                                                    const legHint = fmtLegHint(legDet)
                                                    const legPts = isActiveLeg && st.actEntry?.optimizedPts > 0 ? st.actEntry.optimizedPts / 4 : 0
                                                    const wasBaseLeg = !!(st.baseRel && baselineKeys.has(st.k) && relayRunners(st.baseRel).includes(n))
                                                    const isModLeg = isActiveLeg !== wasBaseLeg
                                                    const legSourceText = legDet
                                                        ? (legDet.source === 'result' ? `Season best ${formatTime(legDet.seconds)}` : `Predicted ${formatTime(legDet.seconds)} (from ${legDet.fromEvent})`)
                                                        : 'No leg time estimate'
                                                    const tipText = [
                                                        short(ev),
                                                        legPts > 0 ? `+${+legPts.toFixed(2)} pts (1/4 of +${+st.actEntry.optimizedPts.toFixed(1)})` : '',
                                                        legSourceText,
                                                        isActiveLeg ? 'On relay · Click to remove leg'
                                                            : isDraftLeg ? `Selected (${st.runners.length}/4 legs) · Click to remove`
                                                            : st.runners.length >= 4 ? 'Click to swap onto relay (replaces slowest leg)' : `Click to add leg (${st.runners.length}/4)`
                                                    ].filter(Boolean).join(' · ')
                                                    const btnCls = `ps-cell-btn ps-leg-btn ${isActiveLeg ? 'ps-entered' : isDraftLeg ? 'ps-draft-leg' : 'ps-avail'} ${isModLeg ? (isActiveLeg ? 'ps-mod-in' : 'ps-mod-out') : ''}`
                                                    return (
                                                        <td key={ev} className="num">
                                                            <Tip styled className={btnCls} aria-pressed={inLineup} onClick={() => toggleAthleteRelayLeg(ev, n)} tip={tipText}>
                                                                <span>{legHint || 'leg'}</span>
                                                                {legPts > 0 ? (
                                                                    <span className="ps-cell-pts">+{+legPts.toFixed(2)}</span>
                                                                ) : isDraftLeg ? (
                                                                    <span className="ps-leg-sub">{st.runners.length}/4</span>
                                                                ) : null}
                                                            </Tip>
                                                        </td>
                                                    )
                                                }
                                                const entry = indEvs[ev]
                                                if (!entry) return <td key={ev} className="num"></td>
                                                const k = entryKey(entry)
                                                const actEntry = activeMap.get(k)
                                                const isEntered = !!actEntry
                                                const isMod = Object.prototype.hasOwnProperty.call(overrides, k)
                                                const v = ran(ev, n)
                                                const tipText = isEntered
                                                    ? [
                                                        actEntry.optimizedPts > 0 ? `+${actEntry.optimizedPts.toFixed(1)} pts` : '0 pts',
                                                        v == null ? '' : v ? `Entered at ${meet || 'the championship'}` : 'Did not enter',
                                                        isMod ? 'Added' : '',
                                                        'Click to scratch'
                                                    ].filter(Boolean).join(' · ')
                                                    : [
                                                        isMod ? 'Scratched' : 'Not entered',
                                                        `Season best ${entry.mark}`,
                                                        v == null ? '' : v ? `Entered at ${meet || 'the championship'}` : '',
                                                        count >= eventLimit ? `Click to enter (exceeds ${eventLimit}-event limit)` : 'Click to enter'
                                                    ].filter(Boolean).join(' · ')
                                                const btnCls = `ps-cell-btn ${isEntered ? 'ps-entered' : 'ps-avail'} ${isMod ? (isEntered ? 'ps-mod-in' : 'ps-mod-out') : ''}`
                                                return (
                                                    <td key={ev} className={`num ${isEntered && v ? 'ps-in' : ''}`}>
                                                        <Tip styled className={btnCls} aria-pressed={isEntered}
                                                            onClick={() => onToggle(entry)} tip={tipText}>
                                                            <span>{entry.mark}{check(v)}</span>
                                                            {isEntered && actEntry.optimizedPts > 0 && (
                                                                <span className="ps-cell-pts">+{+actEntry.optimizedPts.toFixed(1)}</span>
                                                            )}
                                                        </Tip>
                                                        {isEntered && <SlowChip r={actEntry} />}
                                                    </td>
                                                )
                                            })}
                                        </tr>
                                    )
                                })}
                            </tbody>
                        </table>
                    </div>

                    {/* Mobile: tappable Athlete Cards with individual events + all possible relays */}
                    <div className="ps-ath-cards ps-mobile-only" aria-label="Athlete entries">
                        {names.map(n => {
                            const indEvs = candInd[n] || {}
                            const count = athleteCounts[n] || 0
                            const athEvents = [...new Set([...seasonRelays, ...Object.keys(indEvs)])].sort((a, b) => order(a) - order(b))
                            const indPts = Object.values(indEvs).reduce((sum, entry) => {
                                const act = activeMap.get(entryKey(entry))
                                return sum + (act?.optimizedPts || 0)
                            }, 0)
                            const relPts = seasonRelays.reduce((sum, ev) => {
                                const st = relayState[ev]
                                return sum + (st.isEntered && st.runners.includes(n) && st.actEntry?.optimizedPts > 0 ? st.actEntry.optimizedPts / 4 : 0)
                            }, 0)
                            const athPts = indPts + relPts
                            return (
                                <div key={n} className="ps-ath-card">
                                    <div className="ps-ath-card-head">
                                        <AthleteLinks name={n} athleteId={athleteIds[n]} team={team} isRelay={false} onOpenProfile={onOpenProfile} />
                                        <div className="ps-ath-card-meta">
                                            {athPts > 0 && <span className="ps-ath-card-pts">+{+athPts.toFixed(2)}</span>}
                                            <span className={`ps-ev-count ${count > eventLimit ? 'ps-over' : count === eventLimit ? 'ps-full' : ''}`}>
                                                {count}/{eventLimit}
                                            </span>
                                        </div>
                                    </div>
                                    <div className="ps-m-chips">
                                        {athEvents.map(ev => {
                                            const st = relayState[ev]
                                            if (st) {
                                                const inLineup = st.runners.includes(n)
                                                const isActiveLeg = inLineup && st.isEntered
                                                const isDraftLeg = inLineup && !st.isEntered
                                                const legDet = estimateLegDetail(ev, marksByAthlete[n], { season })
                                                const legHint = fmtLegHint(legDet)
                                                const legPts = isActiveLeg && st.actEntry?.optimizedPts > 0 ? st.actEntry.optimizedPts / 4 : 0
                                                const wasBaseLeg = !!(st.baseRel && baselineKeys.has(st.k) && relayRunners(st.baseRel).includes(n))
                                                const isModLeg = isActiveLeg !== wasBaseLeg
                                                const cls = `ps-m-chip ps-m-relay-chip ${isActiveLeg ? 'ps-entered' : isDraftLeg ? 'ps-draft-leg' : 'ps-avail'} ${isModLeg ? (isActiveLeg ? 'ps-mod-in' : 'ps-mod-out') : ''}`
                                                return (
                                                    <button key={ev} type="button" className={cls} aria-pressed={inLineup}
                                                        onClick={() => toggleAthleteRelayLeg(ev, n)}>
                                                        <span className="ps-m-chip-ev">{shortEvent(ev)}</span>
                                                        <span className="ps-m-chip-mark">
                                                            {isActiveLeg ? (legHint || 'leg') : isDraftLeg ? `${st.runners.length}/4` : (legHint || 'leg')}
                                                        </span>
                                                        {legPts > 0 && (
                                                            <span className="ps-cell-pts">+{+legPts.toFixed(2)}</span>
                                                        )}
                                                    </button>
                                                )
                                            }
                                            const entry = indEvs[ev]
                                            const k = entryKey(entry)
                                            const actEntry = activeMap.get(k)
                                            const isEntered = !!actEntry
                                            const isMod = Object.prototype.hasOwnProperty.call(overrides, k)
                                            const v = ran(ev, n)
                                            const cls = `ps-m-chip ${isEntered ? 'ps-entered' : 'ps-avail'} ${isMod ? (isEntered ? 'ps-mod-in' : 'ps-mod-out') : ''} ${isEntered && v ? 'ps-in' : ''}`
                                            return (
                                                <button key={ev} type="button" className={cls} aria-pressed={isEntered}
                                                    onClick={() => onToggle(entry)}>
                                                    <span className="ps-m-chip-ev">{shortEvent(ev)}</span>
                                                    <span className="ps-m-chip-mark">{entry.mark}{check(v)}</span>
                                                    {isEntered && actEntry.optimizedPts > 0 && (
                                                        <span className="ps-cell-pts">+{+actEntry.optimizedPts.toFixed(1)}</span>
                                                    )}
                                                    {isEntered && actEntry.slow != null && (
                                                        <span className="ps-m-slow">+{+(100 * actEntry.slow).toFixed(1)}%</span>
                                                    )}
                                                </button>
                                            )
                                        })}
                                    </div>
                                </div>
                            )
                        })}
                        {seasonRelays.length > 0 && (
                            <div className="ps-m-relay-bar" aria-label="Team relays summary">
                                <span className="ps-live-label">Relays</span>
                                <div className="ps-m-relay-pills">
                                    {seasonRelays.map(ev => {
                                        const st = relayState[ev]
                                        const v = st.recRel ? ran(ev) : null
                                        return (
                                            <button key={ev} type="button"
                                                className={`ps-m-relay-pill ${st.isEntered ? 'active' : ''} ${st.isMod ? 'ps-live-edited' : ''}`}
                                                aria-pressed={st.isEntered}
                                                onClick={() => toggleWholeRelay(ev)}>
                                                <span className="ps-m-chip-ev">{shortEvent(ev)}</span>
                                                <span className="ps-m-chip-mark">
                                                    {st.mark ? `${st.isEst ? '~' : ''}${st.mark}` : `${st.runners.length}/4`}{check(v)}
                                                </span>
                                                {st.isEntered && st.actEntry.optimizedPts > 0 && (
                                                    <span className="ps-cell-pts">+{+st.actEntry.optimizedPts.toFixed(1)}</span>
                                                )}
                                            </button>
                                        )
                                    })}
                                </div>
                            </div>
                        )}
                    </div>
                </>
            )}
        </div>
    )
}

/** The simulated standings against the championship's real team scores. */
const top3 = (o) => o ? o[0] + o[1] + o[2] : null

function TrackResultPanel({ actual, predicted, odds, gender, targetTeam, meet }) {
    return (
        <div className="xs-result ps-result">
            <h3 className="xs-h"><Tip tip={meet}>Predicted vs result</Tip></h3>
            <div className="ps-result-grid">
                {[gender].map(g => {
                    const a = actual[g]
                    if (!a) return null
                    const pred = (predicted?.[g] || []).map(t => t.team)
                    const pPts = Object.fromEntries((predicted?.[g] || []).map(t => [t.team, t.pts]))
                    const winner = pred.length > 0 && a.teams[0] && pred[0] === a.teams[0].team
                    const podium = a.teams.slice(0, 3).filter(t => pred.slice(0, 3).includes(t.team)).length
                    const exact = a.teams.slice(0, 3).filter((t, i) => pred[i] === t.team).length
                    return (
                        <div key={g} className="xs-panel">
                            <div className="xs-sum-row ps-sum">
                                <span><b>{winner ? '✓' : '✗'}</b> winner {winner ? 'called' : 'missed'}</span>
                                <span><b>{podium} of 3</b> podium teams picked{exact ? `, ${exact} in the exact place` : ''}</span>
                            </div>
                            <div className="table-container">
                                <table className="performance-table xs-table ps-result-table">
                                    <thead>
                                        <tr>
                                            <th className="num">Place</th><th>Team</th><th className="num">Score</th>
                                            <th className="num"><Tip tip="Place in the simulated standings">Pred.<br />place</Tip></th>
                                            <th className="num ps-col-hide-m"><Tip tip="Predicted score">Pred.<br />score</Tip></th>
                                            <th className="num"><Tip tip="Share of simulated meets in which the team finished top 3">Top 3</Tip></th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {a.teams.map(t => {
                                            const pp = pred.indexOf(t.team) + 1 || null
                                            const off = pp ? pp - t.place : 0
                                            return (
                                                <tr key={t.team} className={t.team === targetTeam ? 'xs-follow' : ''}>
                                                    <td className="num">{t.place}</td>
                                                    <td>{t.team}</td>
                                                    <td className="num">{+t.score.toFixed(2)}</td>
                                                    <td className="num">
                                                        <div>{pp ?? '–'}{off ? <span className="xs-dim"> ({off > 0 ? '+' : '−'}{Math.abs(off)})</span> : null}</div>
                                                        {pPts[t.team] != null && <div className="ps-m-pred-score">{+pPts[t.team].toFixed(1)} pts</div>}
                                                    </td>
                                                    <td className="num ps-col-hide-m">{pPts[t.team] != null ? +pPts[t.team].toFixed(1) : '–'}</td>
                                                    <td className={`num ${pctCls(top3(odds[g][t.team]))}`}>{odds[g][t.team] ? pct(top3(odds[g][t.team])) : '–'}</td>
                                                </tr>
                                            )
                                        })}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    )
                })}
            </div>
        </div>
    )
}

export default PostseasonSimulator;
