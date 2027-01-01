
/**
 * Parses a track & field mark string into a numerical value for comparison.
 * Distances (19' 9.5") are converted to total inches (higher is better).
 * Times (7.24, 6:34.9) are converted to total seconds (lower is better).
 * Returns { value: number, isTime: boolean }
 */

/**
 * Parses a track & field mark string into a numerical value for comparison.
 * Distances (19' 9.5") are converted to total inches (higher is better).
 * Times (7.24, 6:34.9) are converted to total seconds (lower is better).
 * Invalid marks (DNF, DQ, NH, etc.) are flagged as invalid.
 * Returns { value: number, isTime: boolean, valid: boolean }
 */
export function parseMark(mark, forceDistance = false) {
    if (!mark) return { value: 0, isTime: true, valid: false };

    const s = mark.toUpperCase().trim();
    const BAD_MARKS = ['DNF', 'DNS', 'DQ', 'NH', 'ND', 'SCR', 'FOUL', 'X'];
    // Check if it is one of the bad marks (exact match or contained if typical format)
    // We'll be slightly aggressive: if it contains DNF/DNS/DQ/NH/ND, it's bad.
    if (BAD_MARKS.some(b => s === b || s.startsWith(b))) {
        return { value: 0, isTime: true, valid: false };
    }

    // Check for distance (contains ', ", or -) 
    // OR if forceDistance is true
    if (forceDistance || ((s.includes("'") || s.includes('"') || s.includes('-')) && /\d/.test(s))) {
        // Feet: digits followed by ' or -
        const feetMatch = s.match(/^(\d+)['\-]/) || s.match(/(\d+)'/);
        // Inches: digits after ' or - or space, possibly followed by "
        const inchesMatch = s.match(/['\-\s](\d+(\.\d+)?)/) || s.match(/(\d+(\.\d+)?)?"/);

        let totalInches = 0;
        if (feetMatch) totalInches += parseInt(feetMatch[1]) * 12;
        if (inchesMatch && inchesMatch[1]) totalInches += parseFloat(inchesMatch[1]);
        
        // Handle pure decimal/integer marks as feet if forceDistance is true
        if (!feetMatch && !inchesMatch && forceDistance) {
            const val = parseFloat(s);
            if (!isNaN(val)) totalInches = val * 12; // Assume feet
        }

        if (isNaN(totalInches)) return { value: 0, isTime: false, valid: false };

        return { value: totalInches, isTime: false, valid: true };
    }

    // Assume time
    // Clean up any non-time chars (like 'h' or 'c' suffixes sometimes seen?)
    // But be careful not to strip valid chars. 
    // Basic fallback:
    const parts = s.split(':').reverse();
    let totalSeconds = 0;

    // Check for obvious non-numeric
    if (s.match(/[A-Z]/)) {
        // If it still has letters and wasn't caught by BAD_MARKS, likely bad data or weird formatted time like "12.3h"
        // Let's try parsing digits.
    }

    // parts[0] is seconds, parts[1] is minutes, parts[2] is hours
    try {
        if (parts[0]) totalSeconds += parseFloat(parts[0]);
        if (parts[1]) totalSeconds += parseFloat(parts[1]) * 60;
        if (parts[2]) totalSeconds += parseFloat(parts[2]) * 3600;
    } catch (e) {
        return { value: 0, isTime: true, valid: false };
    }

    if (isNaN(totalSeconds) || totalSeconds === 0) return { value: 0, isTime: true, valid: false }; // 0.00 is unlikely valid except maybe start?

    return { value: totalSeconds, isTime: true, valid: true };
}

/**
 * Compares two marks. Returns true if a is better than b.
 */
export function isBetter(a, b, event = null) {
    const isDistance = event && isDistanceEvent(event);
    const pA = parseMark(a, isDistance);
    const pB = parseMark(b, isDistance);

    // If both invalid, neither is better
    if (!pA.valid && !pB.valid) return false;

    // If one is valid and other invalid, valid is better
    if (pA.valid && !pB.valid) return true;
    if (!pA.valid && pB.valid) return false;

    // Both valid: Compare values
    // Both valid: Must be same type to compare
    if (pA.isTime !== pB.isTime) return false;

    if (pA.isTime) {
        // Lower is better for time
        return pA.value < pB.value;
    } else {
        // Higher is better for distance
        return pA.value > pB.value;
    }
}

export function formatTime(seconds) {
    if (isNaN(seconds) || seconds === 0) return '';
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    if (mins === 0) return secs.toFixed(2);
    const secStr = secs < 10 ? '0' + secs.toFixed(2) : secs.toFixed(2);
    return `${mins}:${secStr}`;
}

export function formatDistance(inches) {
    if (isNaN(inches) || inches === 0) return '';
    const ft = Math.floor(inches / 12);
    const ins = inches % 12;
    return `${ft}-${ins.toFixed(2)}`;
}

export const EVENT_MAP = {
    // IMPORTANT: More-specific entries must come BEFORE less-specific ones.
    // Race Walk MUST be before plain Run entries, otherwise "1600 Meter Race Walk"
    // would be incorrectly matched as "1600m Run".
    "1600m Race Walk": ["1600m Race Walk", "1600 Meter Race Walk", "1600m RW"],
    "800m Race Walk": ["800m Race Walk", "800 Meter Race Walk", "800m RW"],
    // Relays must come before bare distance entries (e.g. 4x800 before 800)
    "4x100m Relay": ["4x100m Relay", "4 x 100m Relay", "4x100m", "4x100 Meter", "4x100", "4 x 100", "4 x 100m"],
    "4x200m Relay": ["4x200m Relay", "4 x 200m Relay", "4x200m", "4x200 Meter", "4x200", "4 x 200", "4 x 200m"],
    "4x400m Relay": ["4x400m Relay", "4 x 400m Relay", "4x400m", "4x400 Meter", "4x400", "4 x 400", "4 x 400m"],
    "4x800m Relay": ["4x800m Relay", "4 x 800m Relay", "4x800m", "4x800 Meter", "4x800", "4 x 800", "4 x 800m"],
    // Hurdles before the dashes: "55 Meter" would match inside "55 Meter Hurdles"
    "55m Hurdles": ["55m Hurdles", "55 Meter Hurdles", "55m High Hurdle", "55m Hurdle", "55 Meter Hurdle", "55m H. Hurdle"],
    "100m Hurdles": ["100m Hurdles", "100 Meter Hurdles", "100m H. Hurdle", "100m Hurdle", "100 Meter Hurdle"],
    "110m Hurdles": ["110m Hurdles", "110 Meter Hurdles", "110m H. Hurdle", "110m Hurdle", "110 Meter Hurdle"],
    "300m Hurdles": ["300m Hurdles", "300 Meter Hurdles", "300m Low Hurdle", "300m Int. Hurdle", "300m Hurdle", "300 Meter Hurdle"],
    // Individual running events
    "55m Dash": ["55m Dash", "55 Meter Dash", "55 Dash", "55m", "55 Meter"],
    "100m Dash": ["100m Dash", "100 Meter Dash", "100 Dash"],
    "200m Dash": ["200m Dash", "200 Meter Dash", "200 Dash", "200 Meter Run"],
    "400m Dash": ["400m Dash", "400 Meter Dash", "400 Dash", "400 Meter Run"],
    "800m Run": ["800m Run", "800 Meter Run", "800 Run"],
    // The mile and 2 mile (indoor) are their own races, never the 1600/3200.
    // 2 Mile before 1 Mile: "Mile Run" would match inside "2 Mile Run".
    "1 Mile Race Walk": ["1 Mile Race Walk", "Mile Race Walk"],
    "2 Mile Run": ["2 Mile Run", "2 Mile", "Two Mile", "2-Mile Run", "2-Mile"],
    "1 Mile Run": ["1 Mile Run", "1 Mile", "One Mile", "Mile Run"],
    // NOTE: No bare "3200 Meter" alias — too broad.
    "3200m Run": ["3200m Run", "3200 Meter Run"],
    // NOTE: No bare "1600 Meter" alias — too broad, would match "1600 Meter Race Walk".
    "1600m Run": ["1600m Run", "1600 Meter Run"],
    // Field events
    "High Jump": ["High Jump"],
    "Pole Vault": ["Pole Vault"],
    "Long Jump": ["Long Jump"],
    "Triple Jump": ["Triple Jump"],
    "Shot Put": ["Shot Put"],
    "Discus": ["Discus", "Discus Throw"],
    "Javelin": ["Javelin", "Javelin Throw"],
};

// Both are pure and called several times per row on every filter change
// (~20 µs each, mostly building regexes), over a few hundred distinct event
// names: cache the answers.
const normalizedCache = new Map()
export function normalizeEvent(event, season = '') {
    if (!event) return "Unknown";
    const key = `${event}\u0000${season}`;
    let hit = normalizedCache.get(key);
    if (hit === undefined) normalizedCache.set(key, hit = normalizeEventUncached(event, season));
    return hit;
}

function normalizeEventUncached(event, season) {
    
    // 1. Gender Swap
    let normalized = event.replace(/\bMen\b/gi, 'Boys').replace(/\bWomen\b/gi, 'Girls');

    // Cross country is one event per gender. The distance in the label
    // ("5K", "2.9 Mile") varies by course and is often a guess; the backend
    // keeps it for the course model, but the site shows only the gender.
    if (/cross\s*country/i.test(normalized) || /\bxc\b/i.test(normalized) || /^xc$/i.test(season)) {
        const g = /\bGirls\b/i.test(normalized) ? 'Girls ' : /\bBoys\b/i.test(normalized) ? 'Boys ' : '';
        return `${g}Cross Country`;
    }
    
    const isOutdoor = season && season.toLowerCase().includes('outdoor');

    // 2. Event Canonicalization using word boundaries
    for (let [standard, aliases] of Object.entries(EVENT_MAP)) {
        for (const alias of aliases) {
            const escaped = alias.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const regex = new RegExp(`\\b${escaped}\\b`, 'i');
            
            if (regex.test(normalized)) {
                const isGirl = /\bGirls\b/i.test(normalized);
                const isBoy = /\bBoys\b/i.test(normalized);
                const prefix = isGirl ? "Girls " : (isBoy ? "Boys " : "");

                // HS gender correction: boys run 110m hurdles, girls run 100m hurdles.
                // Some meets label the boys event as "100m Hurdles" — normalize it.
                let canonicalStandard = standard;
                if (isBoy && standard === '100m Hurdles') canonicalStandard = '110m Hurdles';
                if (isGirl && standard === '110m Hurdles') canonicalStandard = '100m Hurdles';

                return `${prefix}${canonicalStandard}`;
            }
        }
    }
    return normalized;
}

const distanceCache = new Map()
export function isDistanceEvent(event) {
    if (!event) return false;
    let hit = distanceCache.get(event);
    if (hit === undefined) distanceCache.set(event, hit = isDistanceEventUncached(event));
    return hit;
}

function isDistanceEventUncached(event) {
    // a combined event's standings ("Indoor Pentathlon") are points, higher
    // is better; its legs ("Indoor Pentathlon: High Jump") read as the leg
    const multi = /triathlon|pentathlon|heptathlon|decathlon/i;
    if (multi.test(event)) {
        if (!event.includes(':')) return true;
        event = event.slice(event.indexOf(':') + 1).trim();
    }
    const normalized = normalizeEvent(event);
    return ["High Jump", "Pole Vault", "Long Jump", "Triple Jump", "Shot Put", "Discus", "Javelin"].includes(normalized);
}


// A school grade as shown on the site: FR/SO/JR/SR for high school and an
// ordinal ("7th") below it, so a grade is never read as an age (summer
// track lists ages).
const CLASS_WORDS = { 9: 'FR', 10: 'SO', 11: 'JR', 12: 'SR' }
export function gradeLabel(grade) {
    const g = String(grade ?? '').trim().toUpperCase()
    if (!g) return ''
    if (/^\d{1,2}$/.test(g)) {
        const n = parseInt(g, 10)
        if (CLASS_WORDS[n]) return CLASS_WORDS[n]
        if (n >= 1 && n <= 8) return n + (n === 1 ? 'st' : n === 2 ? 'nd' : n === 3 ? 'rd' : 'th')
    }
    return g
}


// Site files (public/) relative to the deploy base: "/" on gsaxctf.com,
// "/gsaxctf/" on the GitHub Pages project URL. Vite sets BASE_URL from the
// `base` option (vite.config.js).
export const asset = (path) => import.meta.env.BASE_URL + String(path).replace(/^\//, '')

// Fetch a gzipped JSON file from public/. Decompresses in the browser unless
// the server already decoded it.
export const fetchGz = async (url) => {
  const res = await fetch(url)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const buf = await res.arrayBuffer()
  const bytes = new Uint8Array(buf)
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
    const stream = new Response(buf).body.pipeThrough(new DecompressionStream('gzip'))
    return JSON.parse(await new Response(stream).text())
  }
  return JSON.parse(new TextDecoder().decode(buf))
}

// A store row's athlete id (backend/json_store.py store_athlete_id): the
// slug of name and team; a surname-only or initial name ("Bonsey",
// "J Smith") gets one id per season and sex. A name two people had years
// apart (manifest.namesakes: id -> school years the next person starts) gets
// '--from-<year>' for the later one.
const slugifyAthlete = (name, team) => {
  const raw = `${name.toLowerCase()}--${team.toLowerCase()}`
  return raw.replace(/[^a-zA-Z0-9_]/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '')
}
// ("St. Pierre" alone is a surname; json_store.py LONE_SURNAME)
const LONE_SURNAME = /^(?:st(?:\.\s*|[\s-]+)[a-z'-]+|van[\s-]+(?:baars|bars|boars|clief|dam|dessel|dette|dintel|dyke|eeuwen|etten|hoars|hoogenstyn|loenen|rotz|vliet))$/i
const INITIAL_SURNAME = /^[a-z]\.?\s+(?:st(?:\.\s*|\s+)|van\s+)[a-z'-]+$/i
export function storeAthleteId(name, team, year, season, event, namesakes) {
  const id = slugifyAthlete(name, team)
  const schoolYear = Number(year) + (season === 'XC' ? 1 : 0)
  const cuts = (namesakes?.[id] || []).filter(c => c <= schoolYear)
  if (cuts.length) return `${id}--from-${Math.max(...cuts)}`
  const toks = (name || '').replace(/'/g, '').match(/[A-Za-z]+(?:-[A-Za-z]+)*/g) || []
  const short = LONE_SURNAME.test((name || '').trim()) || INITIAL_SURNAME.test((name || '').trim()) || (toks.length === 1 ? toks[0].length >= 2
    : toks.length === 2 && ((toks[0].length === 1) !== (toks[1].length === 1)))
  if (!short || /relay/i.test(event || '')) return id
  const g = (event || '').split(' ')[0]
  return `${id}--${year}-${String(season).toLowerCase()}` + (g === 'Boys' || g === 'Girls' ? `-${g[0].toLowerCase()}` : '')
}
