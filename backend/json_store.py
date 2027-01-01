"""
json_store.py - JSON-based data store replacing SQLite.

Data lives in ui/public/data/teams/{TeamSlug}.json.
Each team file is a flat list of performance records.
PR flags (was_pr, is_pr, is_sb) are pre-computed and stored with each record.
"""

import gzip
import json
import os
from collections import defaultdict
from datetime import date
import re
import hashlib
import functools
import tempfile
import shutil

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, 'ui', 'public', 'data')
TEAMS_DIR = os.path.join(DATA_DIR, 'teams')
ATHLETES_PATH = os.path.join(DATA_DIR, 'athletes.json.gz')
MANIFEST_PATH = os.path.join(DATA_DIR, 'manifest.json')
SCRAPE_STATE_PATH = os.path.join(BASE_DIR, 'backend', 'data', 'scrape_state.json')
NAMESAKES_PATH = os.path.join(BASE_DIR, 'backend', 'data', 'namesakes.json')

# ---------------------------------------------------------------------------
# Slugify helpers
# ---------------------------------------------------------------------------


def _memo(fn):
    """Cache a pure string helper: the catalog and the store call these
    millions of times on the same few hundred thousand marks, names and
    events. (Bounded, so a whole-store pass cannot exhaust memory; an
    unhashable argument falls through to the plain call.)"""
    cached = functools.lru_cache(maxsize=1 << 19)(fn)

    @functools.wraps(fn)
    def call(*a, **k):
        try:
            return cached(*a, **k)
        except TypeError:
            return fn(*a, **k)
    call.cache_clear = cached.cache_clear
    return call


def slugify_team(name: str) -> str:
    """'George Stevens Academy' -> 'George_Stevens_Academy'"""
    name = re.sub(r'[^\w\s]', '', name)
    return re.sub(r'\s+', '_', name.strip())


@_memo
def slugify_athlete(name: str, team: str) -> str:
    """Stable athlete ID: 'James Longo' + 'GSA' -> 'james-longo--george-stevens-academy'"""
    raw = f"{name.lower()}--{team.lower()}"
    raw = re.sub(r'[^\w]', '-', raw)
    return re.sub(r'-+', '-', raw).strip('-')


# a two-word surname printed with no first name. "Van" is a first name too (Van Connor), so its surnames are listed.
# ui/src/utils.js storeAthleteId holds the same rule.
LONE_SURNAME = re.compile(r"st(?:\.\s*|[\s-]+)[a-z'-]+|van[\s-]+(?:baars|bars|boars|clief|dam|dessel|dette|dintel|dyke|eeuwen|etten|hoars|"
                          r"hoogenstyn|loenen|rotz|vliet)", re.I)
# "K St Charles", "D Van Clief": an initial and a surname, as "K StCharles" is
INITIAL_SURNAME = re.compile(r"[a-z]\.?\s+(?:st(?:\.\s*|\s+)|van\s+)[a-z'-]+", re.I)


@_memo
def is_short_name(name: str) -> bool:
    """A printed name of one surname ("Inhorn", "St. Pierre") or an initial and a
    surname ("J Smith", "Smith, J.")."""
    if LONE_SURNAME.fullmatch((name or '').strip()) or INITIAL_SURNAME.fullmatch((name or '').strip()):
        return True
    # (a hyphenated surname is one word: "Blackwell-Orr" alone is a surname-only name)
    toks = re.findall(r"[A-Za-z]+(?:-[A-Za-z]+)*", (name or '').replace("'", ''))
    if len(toks) == 1:
        return len(toks[0]) >= 2
    return len(toks) == 2 and (len(toks[0]) == 1) != (len(toks[1]) == 1)


_namesakes = None


def namesakes() -> dict:
    """{store id: [school year another person of that name starts, ...]}: one
    name at one school years apart is two people (Bobby Vigue of Madison, 2003
    and 2024). The athlete catalog works the table out on every build; the
    site reads it from the manifest."""
    global _namesakes
    if _namesakes is None:
        try:
            with open(NAMESAKES_PATH, encoding='utf-8') as f:
                _namesakes = json.load(f)
        except (OSError, ValueError):
            _namesakes = {}
    return _namesakes


def set_namesakes(table: dict, save: bool = True):
    global _namesakes
    _namesakes = table
    if save:
        tmp = NAMESAKES_PATH + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(table, f, indent=0, sort_keys=True)
        os.replace(tmp, NAMESAKES_PATH)


def split_id(aid: str, school_year) -> str:
    """The first person of a name keeps the plain id, a later one gets
    '--from-<first school year>'."""
    cuts = [c for c in namesakes().get(aid, ()) if school_year and c <= school_year]
    return f'{aid}--from-{max(cuts)}' if cuts else aid


def school_year(year, season):
    """The school year by its spring (fall 2025 XC is 2026), None if unknown."""
    return int(year) + (season == 'XC') if str(year).isdigit() else None


def store_athlete_id(name: str, team: str, year, season: str, event: str = '', is_relay: bool = False) -> str:
    """The store id of a row: its name and team, and which person of that name."""
    return split_id(_name_id(name, team, year, season, event, is_relay), school_year(year, season))


def row_athlete_id(p: dict, team: str, year, season: str) -> str:
    """The store id of a row as read from its chunk file (which leaves the id out)."""
    ev = p.get('event') or ''
    return p.get('athlete_id') or store_athlete_id(p.get('athlete_name') or '', team, year, season, ev,
                                                   'relay' in ev.lower())


@_memo
def _name_id(name: str, team: str, year, season: str, event: str = '', is_relay: bool = False) -> str:
    """The store id of a row. A surname-only or initial name can be several
    runners (siblings, a boy and a girl of one family): one id per season and
    sex, so the athlete catalog attaches each to the runner it belongs to
    ('Bonsey' in the boys' race is Sam, in the girls' Kourtney). The site
    (ui/src/App.jsx storeAthleteId) computes the same id."""
    aid = slugify_athlete(name, team)
    if not is_relay and is_short_name(name):
        aid = f'{aid}--{year}-{str(season).lower()}'
        g = (event or '').split(' ', 1)[0]
        if g in ('Boys', 'Girls'):
            aid += '-' + g[0].lower()
    return aid


def make_perf_id(athlete_id: str, event: str, mark: str, date: str, meet: str) -> str:
    key = f"{athlete_id}|{event}|{mark}|{date}|{meet}"
    return hashlib.md5(key.encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Mark parsing (mirrors utils.js parseMark)
# ---------------------------------------------------------------------------

BAD_MARKS = {'DQ', 'DNS', 'DNF', 'NH', 'NM', 'FOUL', 'SCR', 'ND', 'NT', 'X', 'NWI'}

DISTANCE_KEYWORDS = ['jump', 'put', 'weight throw', 'hammer', 'vault', 'discus', 'javelin']   # (not 'throw': 'Throwers Relay' is a race)


@_memo
def is_multi_total(event_name: str) -> bool:
    """A combined event's standings ("Indoor Pentathlon"): the mark is a
    points total, higher is better. Its legs ("Indoor Pentathlon: 800 Meter
    Run") are ordinary races and field events."""
    return bool(event_name) and ':' not in event_name and bool(
        re.search(r'triathlon|pentathlon|heptathlon|decathlon', event_name, re.I))


@_memo
def is_distance_event(event_name: str) -> bool:
    if not event_name:
        return False
    if is_multi_total(event_name):
        return True    # (points: higher is better)
    return any(k in event_name.lower() for k in DISTANCE_KEYWORDS)


@_memo
def parse_mark_value(mark: str, event_name: str = "") -> tuple:
    """
    Returns (numeric_value, is_distance) or (None, None) if unparseable/invalid.
    Times -> total seconds (lower is better).
    Distances -> total inches (higher is better).
    """
    if not mark:
        return None, None
    m = str(mark).strip().upper()
    if m in BAD_MARKS or any(m.startswith(b) for b in BAD_MARKS):
        return None, None

    if is_multi_total(event_name):
        return (float(m), True) if re.fullmatch(r'\d{1,5}', m) and int(m) > 0 else (None, None)
    force_distance = is_distance_event(event_name)
    has_dist_chars = ("'" in m or '"' in m or
                      (bool(re.search(r'\d-\d', m)) and ':' not in m))

    if force_distance or has_dist_chars:
        # Feet-inches: "19-09.50"  or  "19'9.5\""
        feet = re.match(r"^(\d+)['\-]", m)
        inches = re.search(r"['\-\s](\d+(?:\.\d+)?)", m)
        total = 0.0
        if feet:
            total += int(feet.group(1)) * 12
        if inches:
            total += float(inches.group(1))
        return (total if total > 0 else None), True

    # Time
    cleaned = re.sub(r'[A-Z]+$', '', m)  # strip trailing 'H' for hand-timed
    parts = cleaned.split(':')
    try:
        nums = [float(p) for p in parts if p]
        if len(nums) == 1:
            val = nums[0]
        elif len(nums) == 2:
            val = nums[0] * 60 + nums[1]
        elif len(nums) == 3:
            val = nums[0] * 3600 + nums[1] * 60 + nums[2]
        else:
            return None, None
        return (val if val > 0 else None), False
    except (ValueError, IndexError):
        return None, None


def is_better(new_mark: str, old_mark: str, event_name: str = "") -> bool:
    """True if new_mark is a better result than old_mark for this event."""
    nv, nd = parse_mark_value(new_mark, event_name)
    ov, _ = parse_mark_value(old_mark, event_name)
    if nv is None or ov is None:
        return False
    return nv > ov if nd else nv < ov


# ---------------------------------------------------------------------------
# PR / SB Calculation
# ---------------------------------------------------------------------------

def recalculate_prs(performances: list) -> list:
    """
    Compute was_pr, is_pr, and is_sb for a list of performance dicts.

    was_pr : True if this result was a PR at the time it was run
             (better than everything before it for that athlete+event).
             This flag NEVER changes once set — it's a historical record.
    is_pr  : True for the single current best mark per athlete+event.
             Only one record per athlete+event can have is_pr=True.
    is_sb  : True for the best mark per athlete+event+year+season.

    The performances list may contain data from multiple athletes.
    Sorts chronologically, mutates in-place, and returns the list.
    """
    sorted_p = sorted(performances, key=lambda p: p.get('date', ''))

    # --- Pass 1: was_pr and is_sb ---
    running_best: dict = {}   # (athlete_id, event) -> best numeric value
    running_sb: dict = {}     # (athlete_id, event, year, season) -> best value

    for p in sorted_p:
        event = p.get('event', '')
        aid = p.get('athlete_id', '')
        mark = p.get('mark', '')
        year = p.get('year', '')
        season = p.get('season', '')

        val, _ = parse_mark_value(mark, event)

        if val is None:
            p['was_pr'] = False
            p['is_sb'] = False
            p['is_pr'] = False
            continue

        # PRs are tracked separately for Indoor and Outdoor (displayed as
        # PR-sub-I / PR-sub-O in the UI)
        pr_key = (aid, event, season)
        sb_key = (aid, event, year, season)

        # was_pr
        if pr_key not in running_best:
            p['was_pr'] = True
            running_best[pr_key] = (val, mark)
        else:
            old_val, old_mark = running_best[pr_key]
            if is_better(mark, old_mark, event):
                p['was_pr'] = True
                running_best[pr_key] = (val, mark)
            else:
                p['was_pr'] = False

        # is_sb
        if sb_key not in running_sb:
            p['is_sb'] = True
            running_sb[sb_key] = (val, mark)
        else:
            old_val, old_mark = running_sb[sb_key]
            if is_better(mark, old_mark, event):
                p['is_sb'] = True
                running_sb[sb_key] = (val, mark)
            else:
                p['is_sb'] = False

    # --- Pass 2: is_pr (last was_pr chronologically = current best) ---
    current_pr_id: dict = {}  # (athlete_id, event, season) -> perf id
    for p in sorted_p:
        if p.get('was_pr'):
            current_pr_id[(p.get('athlete_id'), p.get('event'), p.get('season'))] = p['id']

    for p in sorted_p:
        key = (p.get('athlete_id'), p.get('event'), p.get('season'))
        p['is_pr'] = (p.get('id') == current_pr_id.get(key))

    return performances


# ---------------------------------------------------------------------------
# Atomic file I/O
# ---------------------------------------------------------------------------

def _atomic_write(path: str, data):
    """Write JSON atomically (write to tmp, then rename) to avoid corruption.
    Paths ending in .gz are gzip-compressed (deterministic: mtime=0)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.tmp')
    try:
        if path.endswith('.gz'):
            with os.fdopen(tmp_fd, 'wb') as raw:
                with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as f:
                    f.write(json.dumps(data, ensure_ascii=False).encode('utf-8'))
        else:
            with os.fdopen(tmp_fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
        shutil.move(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def _load_json(path: str, default):
    if path.endswith('.gz'):
        if not os.path.exists(path):
            path = path[:-3]  # transitional fallback to plain json
    elif not os.path.exists(path) and os.path.exists(path + '.gz'):
        path = path + '.gz'
    if not os.path.exists(path):
        return default
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


def _chunk_files(d: str):
    """Yield (chunk_key, filename) for a team dir, gz or plain."""
    for fn in sorted(os.listdir(d)):
        if fn.endswith('.json.gz'):
            yield fn[:-8], fn
        elif fn.endswith('.json'):
            yield fn[:-5], fn


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

_SLUG_TO_CANONICAL = None

def canonical_team_name(dir_name: str) -> str:
    """Map a team directory name back to the canonical team name (with
    punctuation) using the team registry; falls back to underscore->space."""
    global _SLUG_TO_CANONICAL
    if _SLUG_TO_CANONICAL is None:
        _SLUG_TO_CANONICAL = {}
        reg_path = os.path.join(BASE_DIR, 'backend', 'data', 'team_registry.json')
        try:
            reg = _load_json(reg_path, {})
            for canon in reg.get('teams', {}):
                _SLUG_TO_CANONICAL[slugify_team(canon)] = canon
        except Exception:
            pass
    return _SLUG_TO_CANONICAL.get(dir_name, dir_name.replace('_', ' '))


def team_path(team_name: str) -> str:
    """Legacy flat-file path (pre-chunking). Kept for migration reads."""
    return os.path.join(TEAMS_DIR, slugify_team(team_name) + '.json')


def team_dir(team_name: str) -> str:
    return os.path.join(TEAMS_DIR, slugify_team(team_name))


def _chunk_key(p: dict) -> str:
    return f"{p.get('year') or 'Unknown'}_{p.get('season') or 'Unknown'}"


# Fields stripped from stored rows because they're derivable from the chunk
# path (team, year, season) or from other fields (athlete_id, id). Stripping
# them halves the deployed JSON size; enrich_rows() restores them on read.
def slim_row(p: dict) -> dict:
    out = {k: v for k, v in p.items()
           if k not in ('team', 'season', 'year', 'athlete_id', 'id')}
    if not out.get('splits'):
        out.pop('splits', None)
    d = out.get('date', '')
    if isinstance(d, str) and d.endswith('T12:00:00'):
        out['date'] = d[:10]
    return out


def enrich_rows(team_name: str, chunk_key: str, rows: list) -> list:
    """Rebuild the full performance dicts from a slim chunk."""
    year, _, season = chunk_key.partition('_')
    for p in rows:
        p.setdefault('team', team_name)
        p.setdefault('year', year)
        p.setdefault('season', season)
        p.setdefault('splits', [])
        d = p.get('date', '')
        if d and d != 'Unknown' and 'T' not in d:
            p['date'] = d + 'T12:00:00'
        if 'athlete_id' not in p:
            p['athlete_id'] = store_athlete_id(p.get('athlete_name', ''), team_name, year, season,
                                               p.get('event', ''), 'relay' in (p.get('event') or '').lower())
        if 'id' not in p:
            p['id'] = make_perf_id(p['athlete_id'], p.get('event', ''),
                                   p.get('mark', ''), p.get('date', ''),
                                   p.get('meet_name', ''))
    return rows


def load_team(team_name: str) -> list:
    """Load all performances for a team (all season chunks concatenated,
    enriched back to full rows). Falls back to the legacy flat layout."""
    d = team_dir(team_name)
    if os.path.isdir(d):
        perfs = []
        for key, fn in _chunk_files(d):
            rows = _load_json(os.path.join(d, fn), [])
            perfs.extend(enrich_rows(team_name, key, rows))
        return perfs
    return _load_json(team_path(team_name), [])


def save_team(team_name: str, performances: list, only_chunks=None):
    """Save a team's performances as slimmed per-season chunk files:
    teams/{TeamSlug}/{year}_{season}.json — small enough for the UI to
    lazy-load only the seasons it needs. Stale chunks and the legacy flat
    file are removed."""
    d = team_dir(team_name)
    os.makedirs(d, exist_ok=True)
    by_chunk = {}
    for p in performances:
        by_chunk.setdefault(_chunk_key(p), []).append(slim_row(p))
    for key, perfs in by_chunk.items():
        _atomic_write(os.path.join(d, key + '.json.gz'), perfs)
    if only_chunks is not None:
        # (a scoped rebuild writes its own seasons and leaves the others as stored)
        return
    wanted = {key + '.json.gz' for key in by_chunk}
    for fn in os.listdir(d):
        if (fn.endswith('.json') or fn.endswith('.json.gz')) and fn not in wanted:
            os.remove(os.path.join(d, fn))
    legacy = team_path(team_name)
    if os.path.exists(legacy):
        os.remove(legacy)


def load_athletes() -> dict:
    """Returns { athlete_name: {id, name, primary_team} }"""
    data = _load_json(ATHLETES_PATH, [])
    if isinstance(data, list):
        return {a['name']: a for a in data}
    return data


def save_athletes(athletes: dict):
    """Save athletes as a sorted list (frontend expects array)."""
    arr = sorted(athletes.values(), key=lambda a: a['name'])
    _atomic_write(ATHLETES_PATH, arr)


def load_scrape_state() -> dict:
    """Returns { 'synced_meets': { meet_key: date_str } }"""
    return _load_json(SCRAPE_STATE_PATH, {'synced_meets': {}})


def save_scrape_state(state: dict):
    _atomic_write(SCRAPE_STATE_PATH, state)


def load_manifest() -> dict:
    return _load_json(MANIFEST_PATH, {'teams': [], 'seasons': []})


def save_manifest(manifest: dict):
    _atomic_write(MANIFEST_PATH, manifest)


def publish_namesakes():
    """Put the current table in the manifest (the catalog is built after it)."""
    manifest = _load_json(MANIFEST_PATH, None)
    if manifest and manifest.get('namesakes') != namesakes():
        manifest['namesakes'] = namesakes()
        save_manifest(manifest)


def list_teams() -> list:
    """Return list of canonical team names from the teams directory
    (chunk dirs, plus any legacy flat files)."""
    if not os.path.exists(TEAMS_DIR):
        return []
    names = []
    for fn in sorted(os.listdir(TEAMS_DIR)):
        full = os.path.join(TEAMS_DIR, fn)
        if os.path.isdir(full):
            names.append(canonical_team_name(fn))
        elif fn.endswith('.json'):
            names.append(canonical_team_name(fn[:-5]))
    return names


# ---------------------------------------------------------------------------
# Performance insertion with dedup + PR recalc
# ---------------------------------------------------------------------------

def add_performances_for_team(team_name: str, new_perfs: list,
                               athletes: dict, only_chunks=None) -> tuple:
    """
    Merge new_perfs into the existing team file.
    Handles deduplication and recalculates all PR flags after the merge.

    Returns (updated_athletes, inserted_count).
    new_perfs items must have keys:
      athlete_name, athlete_id, event, mark, grade, team,
      date, season, year, meet_name, splits
    (id will be generated here if missing)
    """
    if only_chunks is None:
        existing = load_team(team_name)
    else:
        # only these season chunks are read and written; PR flags over a whole
        # career are set by the athlete catalog's apply step afterwards
        d = team_dir(team_name)
        existing = []
        for key, fn in (_chunk_files(d) if os.path.isdir(d) else []):
            if key in only_chunks:
                existing.extend(enrich_rows(team_name, key, _load_json(os.path.join(d, fn), [])))
        new_perfs = [p for p in new_perfs if _chunk_key(p) in only_chunks]
    existing_ids = {p['id'] for p in existing}

    inserted = 0
    for p in new_perfs:
        pid = p.get('id') or make_perf_id(
            p['athlete_id'], p['event'], p['mark'], p['date'], p['meet_name']
        )
        p['id'] = pid
        if pid in existing_ids:
            continue
        existing.append(p)
        existing_ids.add(pid)
        inserted += 1

        # Register athlete
        aname = p['athlete_name']
        if aname and aname not in athletes:
            athletes[aname] = {
                'id': p['athlete_id'],
                'name': aname,
                'primary_team': team_name,
            }

    if inserted > 0:
        recalculate_prs(existing)
        save_team(team_name, existing, only_chunks)

    return athletes, inserted


# Season windows are measured on a calendar that starts July 1, so indoor
# (December to March) doesn't wrap the new year.
_SEASON_YEAR_START = (7, 1)


def _season_offset(month, day):
    """Days since July 1 on a fixed 366-day calendar (leap day included)."""
    d = date(2000, month, day)
    start = date(2000 if (month, day) >= _SEASON_YEAR_START else 1999, *_SEASON_YEAR_START)
    return (d - start).days


def rebuild_manifest() -> dict:
    """
    Regenerate manifest.json by scanning all team chunk directories.
    Gathers available seasons (= chunk files), per-team performance counts,
    each team's level (hs/ms/college) from the team registry, and each
    sport's season window: the earliest and latest month-day any result of
    that season type was run, which the site uses to open on the sport
    that's in season.
    """
    registry_teams = {}
    reg_path = os.path.join(BASE_DIR, 'backend', 'data', 'team_registry.json')
    try:
        registry_teams = _load_json(reg_path, {}).get('teams', {})
    except Exception:
        pass

    teams_meta = []
    all_seasons = set()
    window = {}   # season type -> [earliest, latest] (offset, 'MM-DD')
    sports = defaultdict(set)   # athlete id -> season types they have results in

    for fn in sorted(os.listdir(TEAMS_DIR)):
        full = os.path.join(TEAMS_DIR, fn)
        if not os.path.isdir(full):
            continue
        slug = fn
        team_name = canonical_team_name(fn)
        seasons = []
        count = 0
        by_sport = defaultdict(int)
        has_splits = False
        for key, chunk_fn in _chunk_files(full):
            perfs = _load_json(os.path.join(full, chunk_fn), [])
            if not perfs:
                continue
            seasons.append(key)
            if 'Unknown' not in key:
                all_seasons.add(key)
            count += len(perfs)
            stype = key.split('_', 1)[1] if '_' in key else key
            by_sport[stype] += len(perfs)
            for p in perfs:
                sports[row_athlete_id(p, team_name, key.split('_', 1)[0], stype)].add(stype)
                d = p.get('date') or ''
                if len(d) < 10 or not d[:4].isdigit():
                    continue
                try:
                    off = _season_offset(int(d[5:7]), int(d[8:10]))
                except ValueError:
                    continue
                w = window.setdefault(stype, [(off, d[5:10]), (off, d[5:10])])
                if off < w[0][0]:
                    w[0] = (off, d[5:10])
                if off > w[1][0]:
                    w[1] = (off, d[5:10])
            if not has_splits and any(bool(p.get('splits')) for p in perfs):
                has_splits = True
        teams_meta.append({
            'slug': slug,
            'name': team_name,
            'count': count,
            'counts': dict(sorted(by_sport.items())),
            'seasons': sorted(seasons),
            'has_splits': has_splits,
            'level': registry_teams.get(team_name, {}).get('level', 'hs'),
        })

    manifest = {
        'teams': teams_meta,
        'seasons': sorted(all_seasons),
        'season_windows': {k: {'start': w[0][1], 'end': w[1][1]}
                           for k, w in sorted(window.items()) if k != 'Unknown'},
        'namesakes': namesakes(),
    }
    save_manifest(manifest)

    # The site's athlete pickers list only athletes who competed in the sport
    # being viewed; record each athlete's season types in the registry. The
    # registry is a list keyed by id (two runners can share a name), and a
    # runner from the athlete catalog covers several store ids (`members`).
    registry = _load_json(ATHLETES_PATH, [])
    if isinstance(registry, list):
        changed = False
        for a in registry:
            sp = sorted(set().union(*(sports.get(i, set()) for i in (a.get('members') or [a.get('id')]))))
            if a.get('sports') != sp:
                a['sports'] = sp
                changed = True
        if changed:
            _atomic_write(ATHLETES_PATH, registry)
    return manifest
