// Shared Maine track championship event lists and school groups used by both
// the Postseason Simulator (PerformanceList.jsx) and Performance List (SeasonPerformanceList.jsx).
import schoolClasses from './data/school_classes.json' with { type: 'json' }

export const INDOOR_SCORING_EVENTS = [
    '4x800m Relay', '55m Hurdles', '55m Dash', '1 Mile Run',
    '400m Dash', '800m Run', '200m Dash', '2 Mile Run', '4x200m Relay',
    'Shot Put', 'Long Jump', 'Triple Jump', 'High Jump', 'Pole Vault',
]

export const OUTDOOR_SCORING_EVENTS = [
    '4x800m Relay', '100m/110m Hurdles', '100m Dash', '1600m Race Walk',
    '1600m Run', '4x100m Relay', '400m Dash', '300m Hurdles',
    '800m Run', '200m Dash', '3200m Run', '4x400m Relay',
    'High Jump', 'Long Jump', 'Triple Jump', 'Javelin', 'Discus', 'Shot Put', 'Pole Vault',
]

export function scoringEventsFor(season) {
    return season === 'Outdoor' ? OUTDOOR_SCORING_EVENTS : INDOOR_SCORING_EVENTS
}

export const squash = (s) => (s || '').toLowerCase().replace(/[^a-z0-9]/g, '')

// A store team belongs to a listed school when its name contains the
// school's short key ("Central/Dexter (indoor track)" is Central and
// Dexter's co-op) or equals the full name; middle schools never do.
export function schoolOf(teamName, schools) {
    const t = squash(teamName)
    if (/middle|junior|elementary|grades/i.test(teamName || '')) return null
    for (const [key, val] of Object.entries(schools || {})) {
        if (key === 'Central' && t.includes('maine')) continue
        if (t.includes(squash(key)) || (typeof val === 'string' && t === squash(val))) {
            return val === true ? teamName : val
        }
    }
    return null
}

// Look up a school's indoor state class ('A' or 'B') in school_classes.json.
export function indoorClassOf(teamName) {
    if (!teamName) return null
    const t = squash(teamName)
    if (/middle|junior|elementary|grades/i.test(teamName)) return null
    if (schoolClasses[teamName]) return schoolClasses[teamName]
    if (t.includes('mountdesert')) return schoolClasses['Mt. Desert'] || 'B'
    const keys = Object.keys(schoolClasses).sort((a, b) => b.length - a.length)
    for (const key of keys) {
        if (key === 'Central' && t.includes('maine')) continue
        if (t.includes(squash(key))) return schoolClasses[key]
    }
    return null
}

// Map of short key -> true (keep manifest team name) for all schools in the given indoor class.
export function indoorClassSchools(cls = 'B') {
    const out = {}
    for (const [key, val] of Object.entries(schoolClasses)) {
        if (val !== cls) continue
        out[key] = true
        if (key === 'Mt. Desert') out['Mount Desert'] = true
    }
    return out
}

export function getStateSchools(year, season, followTeam = 'George Stevens Academy') {
    const isOutdoor = season && season.toLowerCase().includes('outdoor')
    if (isOutdoor) {
        return {
            'Wells': 'Wells High School', 'Winslow': 'Winslow High School', 'Houlton': 'Houlton High School',
            'Washington A': 'Washington Academy', 'Spruce Mountai': 'Spruce Mountain High School',
            'Mountain Valle': 'Mountain Valley High School', 'Maranacook': 'Maranacook Community High School',
            'Bucksport': 'Bucksport High School', 'Mt. View': 'Mount View High School',
            'Maine Central': 'Maine Central Institute', 'Orono': 'Orono High School',
            'Lisbon': 'Lisbon/Oak Hill', 'George Stevens': 'George Stevens Academy',
            'Sacopee Valle': 'Sacopee Valley High School', 'Mattanawcook': 'Mattanawcook Academy',
            'Central': 'Central High School', 'Hall-Dale': 'Hall-Dale High School',
            'Dexter': 'Dexter Regional High School', 'Traip': 'Traip Academy',
            'Fort Kent': 'Fort Kent Community High School', 'Calais': 'Calais High School',
            'Sumner': 'Sumner Memorial High School', 'Winthrop': 'Winthrop High School',
            'Kents Hill': 'Kents Hill School', 'Gould': 'Gould Academy',
            'Dirigo': 'Dirigo High School', 'Mt. Abram': 'Mt. Abram High School',
            'Madison': 'Madison High School', 'Old Orchard': 'Old Orchard Beach High School',
            'North Yarmouth': 'North Yarmouth Academy', 'Maine Coast': 'Maine Coast Waldorf School',
            'Monmouth': 'Monmouth Academy', 'Narraguagus': 'Narraguagus High School',
            'Carrabec': 'Carrabec High School', 'Piscataquis': 'Piscataquis Community High School',
            'Telstar': 'Telstar Regional High School', 'Penquis': 'Penquis Valley High School',
            'Wiscasset': 'Wiscasset/Boothbay', 'Boothbay': 'Wiscasset/Boothbay',
            'Buckfield': 'Buckfield High School', 'Madawaska': 'Madawaska High School',
            'Penobscot Vall': 'Penobscot Valley High School', 'Fort Fairfiel': 'Fort Fairfield High School',
            'Searsport': 'Searsport District High School', 'Richmond': 'Richmond High School',
            'Lee': 'Lee Academy', 'Deer Isle': 'Deer Isle-Stonington High School',
            'MSSM': 'Maine School of Science and Mathematics', 'Washburn': 'Washburn District High School',
            'Bangor Chris': 'Bangor Christian Schools', 'Easton': 'Easton High School',
            'Greenville': 'Greenville High School', 'Blue Hill Harb': 'Blue Hill Harbor School',
            'Vinalhaven': 'Vinalhaven School', 'Greater Portl': 'Greater Portland Christian School',
            'Seacoast': 'Seacoast Christian School', 'Chop Point': 'Chop Point School',
            'North Haven': 'North Haven Community School',
        }
    }
    const cls = indoorClassOf(followTeam) || 'B'
    return {
        ...indoorClassSchools(cls),
        ...(cls === 'B' ? {
            'George Stevens': 'George Stevens Academy',
            'Orono': 'Orono High School',
            'Bucksport': 'Bucksport High School',
        } : {}),
    }
}

export function getPVCSchools(year, season) {
    const isIndoor = season && season.toLowerCase().includes('indoor')
    if (isIndoor) {
        return {
            'Bangor Chris': 'Bangor Christian Schools', 'Bucksport': 'Bucksport High School',
            'Central': 'Central High School', 'Dexter': 'Dexter Regional High School',
            'George Stevens': 'George Stevens Academy',
            'Mattanawcook': 'Mattanawcook Academy', 'Orono': 'Orono High School',
            'PCHS': 'Piscataquis Community High School', 'Penquis': 'Penquis Valley High School',
            'Searsport': 'Searsport District High School', 'Sumner': 'Sumner/Narragaugus',
        }
    }
    return {
        'Bangor Chris': 'Bangor Christian Schools', 'Bucksport': 'Bucksport High School',
        'Central': 'Central High School', 'Dexter': 'Dexter Regional High School',
        'George Stevens': 'George Stevens Academy',
        'Houlton': 'Houlton High School', 'Jonesport': 'Jonesport-Beals High School',
        'Mattanawcook': 'Mattanawcook Academy', 'Narraguagus': 'Narraguagus High School',
        'Orono': 'Orono High School', 'Penquis': 'Penquis Valley High School',
        'Sumner': 'Sumner Memorial High School', 'Washington A': 'Washington Academy',
    }
}
