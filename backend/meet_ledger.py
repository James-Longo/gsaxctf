"""Meet ledger: every meet we know exists, and whether we have it.

The ledger answers "which meets exist, and do we have each one?" across all
sources. It is derived, never edited by hand:

  have      every results file in backend/data/parsed_results (sub5 parses,
            Five K Sport, New England and MileSplit transcriptions); the
            boys' and girls' files of one meet are one meet
  listings  backend/data/meet_listings/*.json: meets some site says exist
            (a MileSplit season list, a sub5 index page, the Internet
            Archive's sub5 captures), written by agents or scripts:
            {"site": "milesplit", "year": 2015, "season": "Outdoor",
             "listed": "<list page url>", "meets": [{"id": "205897",
             "name": "...", "date": "2015-05-22", "url": "...",
             "kind": "hs|ms|youth|college|open",
             "match": "<stem of the stored file, when a reader decides they are one meet>"}]}
  not found backend/data/missing_meets_not_found.txt and
            ne_meets_not_found.txt ("<year> <season> <meet>: <where>")

A listed meet is matched to a meet we have by URL, else by date (within a
day) and name. Statuses: have, missing (listed, high school or middle
school, not matched), not_found (looked for, nowhere to be had), skipped
(listed but not a school meet).

Each file also carries a parse confidence (certain / changed / high /
unverified / suspect; see "parse confidence" below).

usage: python3 -m backend.meet_ledger build     write backend/data/meet_ledger.json
       python3 -m backend.meet_ledger report [--season 2014/Outdoor]
       python3 -m backend.meet_ledger missing <year> <season>
       python3 -m backend.meet_ledger review [N] [--season ...]   files to check, worst first
       python3 -m backend.meet_ledger signoff --auto
       python3 -m backend.meet_ledger signoff <path>... --by <who> --evidence <how checked>
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')
PARSED = os.path.join(DATA, 'parsed_results')
LISTINGS = os.path.join(DATA, 'meet_listings')
LEDGER = os.path.join(DATA, 'meet_ledger.json')
NOT_FOUND = [os.path.join(DATA, 'missing_meets_not_found.txt'), os.path.join(DATA, 'ne_meets_not_found.txt')]
SEASONS = ('Indoor', 'Outdoor', 'XC')


def source_of(stem, doc):
    p = doc.get('parser') or ''
    if p == 'milesplit-manual':
        return 'milesplit'
    if p == 'ne-manual':
        return 'new-england'
    if p == 'coolrunning-manual':
        return 'coolrunning'
    if p == 'pph-manual':
        return 'press-herald'
    if p == 'perf-manual':
        return 'season-list'
    if stem.startswith('fiveks-'):
        return 'fiveksport'
    return 'sub5'


def urls_of(doc):
    u = (doc.get('source') or {}).get('url') if isinstance(doc.get('source'), dict) else None
    return [x for x in (u if isinstance(u, list) else [u]) if x]


def words(s):
    s = re.sub(r'([a-z])([A-Z])', r'\1 \2', s or '')
    # "So. Portland", "South Portland": one school, not Portland ("portland" alone matched a
    # 1/12/2022 Bonny Eagle-Noble-Portland-Scarborough listing to the So. Portland meet of 1/13)
    s = re.sub(r'\b(?:so|south|s)\W{0,2}portland', 'southportland', s, flags=re.I)
    return {w for w in re.findall(r'[a-z]{3,}', s.lower())} - {
        'boys', 'girls', 'results', 'result', 'meet', 'track', 'field', 'outdoor', 'indoor', 'high',
        'school', 'the', 'and', 'final', 'finals', 'revised', 'updated', 'corrected', 'htm', 'html',
        'txt', 'pdf', 'json', 'varsity', 'female', 'male', 'men', 'women'}


# words every other meet's name shares: a match on these alone is no evidence
# ("Searsport Invitational" is not "Presque Isle Invitational", "MVC CHAMP" is not
# the KVAC championship the same day)
GENERIC = {'invitational', 'invite', 'invitation', 'championship', 'championships', 'champ', 'champs',
           'cross', 'country', 'conference', 'league', 'regional', 'regionals', 'state', 'class',
           'annual', 'open', 'relays', 'relay', 'dual', 'tri', 'quad', 'run', 'race', 'mile', 'miles',
           'middle', 'junior', 'jv', 'wmc', 'kvac', 'mvc', 'smaa', 'pvc', 'sml', 'ccc', 'emitl', 'busline',
           'triple', 'season', 'regular', 'home', 'opener', 'preview', 'fall', 'xc'}
# words that make two meets on one day different meets ("Western Maine Class A" is not "Eastern Maine")
OPPOSED = [{'eastern', 'western'}, {'northern', 'southern'}, {'large', 'small'}]


def mile_meet_id(url):
    m = re.search(r'milesplit\.com/meets/(\d+)', url or '')
    return m.group(1) if m else None


def schools_of(doc, year, season, resolve, cache, meet_name=None):
    """(catalog ids of the schools in a file, rows whose school doesn't resolve). Resolved as the sync
    does: with the file's name (its per-file rules and overrides), each row's gender and grade."""
    out = set()

    def res(raw, gender=None, grade=None):
        k = (raw, year, season, meet_name, gender, grade)
        if k not in cache:
            try:
                cache[k] = resolve(raw, year=year, season=season, gender=gender, meet_name=meet_name, grade=grade)
            except Exception:
                cache[k] = None
        return cache[k]
    bad = 0
    for e in doc.get('events', []):
        g = e.get('gender') or None
        for r in e.get('results', []):
            raw = r.get('school')
            sid = res(raw, g, r.get('grade') or None) if raw else None
            if sid:
                out.add(sid)
            else:
                bad += 1
    for x in doc.get('team_rankings', []):
        if isinstance(x, dict):
            for t in x.get('teams', []):
                if isinstance(t, dict) and t.get('team'):
                    sid = res(t['team'], x.get('gender') or None)
                    if sid:
                        out.add(sid)
    return out, bad


# ---- parse confidence -------------------------------------------------------
# Each file gets a confidence from the evidence we hold, and a file we are sure
# of is signed off (backend/data/parse_signoff.json) against fingerprints of
# its source and of our parse. A signed-off file is never revisited while both
# fingerprints hold; if either changes (a re-parse moved its rows, sub5
# replaced the file) the sign-off lapses and the file shows as `changed`.
#
#   certain     signed off and unchanged
#   changed     signed off, but the source or the parse is no longer the same
#   high        score check within rounding, a reader's transcription, a
#               hand transcription from another site, or a clean audit;
#               no warning signs
#   unverified  nothing confirms or questions it (most files with no team
#               scores to check against)
#   not-results / unrecoverable   a reader judged the file has nothing to
#               ingest (backend/data/unparsed_audit.json)
#   suspect     a warning sign: no rows, team scores that don't add up,
#               schools we can't identify, or results flagged as implausible
#
# Auto sign-off (`signoff --auto`): team scores verified exactly, every school
# identified, no flags. Everything else is signed off by a reader after
# checking the file against its source (`signoff <path> --by ... --evidence`).
SIGNOFF = os.path.join(DATA, 'parse_signoff.json')
SUB5 = os.path.join(DATA, 'sub5_archive')
TRANSCRIBED = os.path.join(DATA, 'transcribed')
_ctx = {}


def _sha(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()[:16]


def parse_sha(doc):
    return _sha(json.dumps([doc.get('events'), doc.get('team_rankings')], sort_keys=True).encode())


def source_path(year, season, stem):
    hits = [p for p in glob.glob(os.path.join(SUB5, str(year), season, glob.escape(stem) + '.*'))
            if os.path.splitext(os.path.basename(p))[0] == stem]
    return hits[0] if hits else None


MANY_MARKS = 30


def printed_marks(path):
    """How many times and distances a text or HTML sheet prints (0 for a PDF or picture)."""
    if not path or not path.lower().endswith(('.htm', '.html', '.txt')):
        return 0
    text = re.sub(rb'<[^>]+>', b' ', open(path, 'rb').read()).decode('utf-8', 'replace')
    return len(re.findall(r'\b\d{1,2}:\d\d\.\d|\b\d\d\.\d{1,2}\b|\b\d{1,3}-\d\d', text))


def source_sha(year, season, stem, path):
    src = source_path(year, season, stem)
    return _sha(open(src, 'rb').read()) if src else _sha(open(os.path.join(os.path.dirname(BASE), path), 'rb').read())


def _context():
    if not _ctx:
        _ctx['verify'] = json.load(open(os.path.join(DATA, 'meet_verification.json'))) \
            if os.path.exists(os.path.join(DATA, 'meet_verification.json')) else {}
        # a scores-only sheet checked against the results file beside it (ScoresSMAA1 -> ResultsSMAA1)
        # is that results file's check too
        rank = {'verified': 0, 'verified_close': 1, 'mismatch': 2}
        via = {}
        for k, v in _ctx['verify'].items():
            rf = (v or {}).get('results_file')
            if rf and v.get('status') in rank:
                rk = '_'.join(k.split('_', 2)[:2]) + '_' + rf
                if rk not in via or rank[v['status']] < rank[via[rk][0]]:
                    via[rk] = (v['status'], k.split('_', 2)[2])
        _ctx['via_scores'] = via
        flags = collections.Counter()
        fp = os.path.join(DATA, 'qaqc_flags.json')
        for x in (json.load(open(fp)) if os.path.exists(fp) else []):
            flags[(str(x.get('year')), x.get('season'), x.get('meet'))] += 1
        _ctx['flags'] = flags
        audits = {}
        for d in ('track_audit', 'track_audit_r2'):
            for f in glob.glob(os.path.join(DATA, d, '*', 'findings.json')):
                try:
                    a = json.load(open(f))
                    audits[a.get('key')] = a.get('verdict')
                except Exception:
                    pass
        _ctx['audits'] = audits
        _ctx['signoff'] = json.load(open(SIGNOFF)) if os.path.exists(SIGNOFF) else {}
        ua = os.path.join(DATA, 'unparsed_audit.json')
        _ctx['unparsed'] = {os.path.splitext(k)[0]: v.get('status') for k, v in
                            (json.load(open(ua)).items() if os.path.exists(ua) else [])}
        sp = os.path.join(DATA, 'meet_scope.json')
        scope = json.load(open(sp)) if os.path.exists(sp) else {}
        _ctx['out_of_scope'] = set(scope.get('excluded') or {}) | set(scope.get('summer') or {})
    return _ctx


def confidence(path, year, season, stem, doc, rows, unresolved):
    c = _context()
    key = f'{year}_{season}_{stem}'
    score = (c['verify'].get(key) or {}).get('status')
    via = c['via_scores'].get(key)
    if via and score in (None, 'no_rankings'):
        score = via[0]
    flags = c['flags'][(str(year), season, stem)]
    transcribed = os.path.exists(os.path.join(TRANSCRIBED, str(year), season, stem + '.json'))
    manual = (doc.get('parser') or '').endswith('-manual')
    audit = c['audits'].get(key)
    psha, ssha = parse_sha(doc), source_sha(year, season, stem, path)
    out = dict(score=score, flags=flags, unresolved=unresolved, parse_sha=psha, source_sha=ssha)
    if via and score == via[0]:
        out['score_via'] = via[1]
    if transcribed:
        out['transcribed'] = True
    so = c['signoff'].get(path)
    if key in c['out_of_scope']:
        return dict(out, confidence='out-of-scope')   # not an MPA school meet: never stored (meet_scope.json)
    warn = []
    unparsed = c['unparsed'].get(f'{year}/{season}/{stem}')
    if rows == 0 and unparsed in ('not-results', 'unrecoverable'):
        n = printed_marks(source_path(year, season, stem)) if unparsed == 'not-results' and season != 'XC' else 0
        if n < MANY_MARKS or so:
            return dict(out, confidence=unparsed)   # judged by a reader: nothing to ingest
        # the 2006 KVAC Class A championship sat unread under such a verdict until 2026-12-22
        warn.append(f'judged not to be results, but the sheet prints {n} marks')
    elif rows == 0 and not doc.get('team_rankings'):
        warn.append('no rows')
    if score == 'mismatch':
        warn.append('team scores do not add up')
    if rows and unresolved > max(2, 0.05 * rows):
        warn.append(f'{unresolved} rows with an unidentified school')
    if flags >= 3:
        warn.append(f'{flags} results flagged as implausible')
    if so and so.get('parse_sha') == psha and so.get('source_sha') == ssha:
        out['confidence'] = 'certain'
        out['signed_off'] = so.get('by')
    elif so:
        out['confidence'] = 'changed'
        out['was'] = so.get('by')
    elif warn:
        out['confidence'] = 'suspect'
    elif score == 'verified_close' or score == 'verified' or transcribed or manual or audit == 'clean':
        out['confidence'] = 'high'
    else:
        out['confidence'] = 'unverified'
    if warn:
        out['warnings'] = warn
    return out


def signoff(paths, by, evidence, auto=False):
    """Record files as certain against their current fingerprints."""
    so = json.load(open(SIGNOFF)) if os.path.exists(SIGNOFF) else {}
    led = json.load(open(LEDGER))['meets']
    n = 0
    today = dt.date.today().isoformat()
    for r in led:
        for f in r['files']:
            pick = (auto and f.get('score') == 'verified' and not f.get('warnings') and not f.get('flags')
                    and f.get('unresolved') == 0 and f.get('confidence') != 'changed') or f['path'] in paths
            if not pick or (so.get(f['path']) and f.get('confidence') == 'certain'):
                continue
            so[f['path']] = dict(parse_sha=f['parse_sha'], source_sha=f['source_sha'], date=today,
                                 by='auto: team scores verified exactly, all schools identified, no flags' if auto and f['path'] not in paths else by,
                                 evidence=evidence)
            n += 1
    json.dump(dict(sorted(so.items())), open(SIGNOFF, 'w'), indent=1)
    return n


_web_dates = None
_exact_dates = None


def in_season(d, year, season):
    """The store's season windows (scraper_v2.is_date_in_season)."""
    lo, hi = {'Indoor': (f'{year - 1}-11-01', f'{year}-04-15'), 'Outdoor': (f'{year}-03-01', f'{year}-06-30'),
              'XC': (f'{year}-08-01', f'{year}-12-10')}.get(season, ('0', '9'))
    return lo <= d[:10] <= hi


def file_date(doc, year, season, stem):
    """The file's own date, else the season index's date for it (what the store uses).
    An exact meet correction in manual_fixes.json (stem, year, season) wins, as in the store."""
    global _web_dates, _exact_dates
    if _exact_dates is None:
        p = os.path.join(BASE, 'manual_fixes.json')
        mc = json.load(open(p)).get('meet_corrections', []) if os.path.exists(p) else []
        _exact_dates = {(str(m.get('year')), m.get('season'), m['meet_name_fragment']): m['new_date']
                        for m in mc if m.get('exact') and m.get('year') and m.get('season')}
    fixed = _exact_dates.get((str(year), season, stem))
    if fixed:
        return fixed
    d = doc.get('date')
    own = d if d and re.match(r'\d{4}-\d\d-\d\d', d) and in_season(d, int(year), season) else None
    # (a date outside the season is a typo on the sheet: "11jan2024" in 2025 Indoor)
    if _web_dates is None:
        p = os.path.join(BASE, 'web_date_mapping.json')
        _web_dates = json.load(open(p)) if os.path.exists(p) else {}
    # as the store (scraper_v2): the season index's date wins over the sheet's, when it falls in the
    # season; a multi-day index date keeps the sheet's day. (Sheets reuse old Hy-Tek titles: 2013
    # Cohen 4-30 was titled 5/25, Bangor 4/23 titled 4/12, and the ledger's sheet dates hid six
    # MileSplit copies of meets we hold from milesplit_bulk's same-day check, 2026-12-09.)
    for ext in ('.htm', '.html', '.pdf', '.txt'):
        raw = _web_dates.get(f'{year}/{season}/{stem}{ext}')
        if raw:
            from backend.scraper_v2 import Sub5ScraperV2
            import types
            web = Sub5ScraperV2.parse_web_date(None, raw)
            shim = types.SimpleNamespace(parse_web_date=lambda s: Sub5ScraperV2.parse_web_date(None, s))
            if own and own in Sub5ScraperV2.web_date_days(shim, raw):
                return own
            if web and in_season(web, int(year), season):
                return web
            break
    return own or d or None


def load_have():
    from backend import school_catalog
    cache = {}
    files = []
    for path in sorted(glob.glob(os.path.join(PARSED, '*', '*', '*.json'))):
        year, season = path.split(os.sep)[-3:-1]
        if season not in SEASONS:
            continue
        try:
            doc = json.load(open(path))
        except Exception:
            continue
        stem = os.path.splitext(os.path.basename(path))[0]
        # (a flat file lists its rows themselves as events: 2018 KVAC class-a-results.pdf)
        rows = sum(len(e['results']) if 'results' in e else int(bool(e.get('athlete_name'))) for e in doc.get('events', []))
        schools, unresolved = schools_of(doc, int(year), season, school_catalog.resolve, cache, meet_name=os.path.basename(path))
        rel = os.path.relpath(path, os.path.dirname(BASE))
        files.append(dict(year=int(year), season=season, stem=stem, date=file_date(doc, year, season, stem),
                          name=doc.get('meet_name') or '', source=source_of(stem, doc), urls=urls_of(doc),
                          rows=rows, schools=schools, path=rel,
                          check=confidence(rel, int(year), season, stem, doc, rows, unresolved)))
    # one meet = files of one season on one date whose schools overlap (boys + girls files)
    meets = []
    by_day = collections.defaultdict(list)
    for f in files:
        key = (f['year'], f['season'], f['date'] if f['date'] and f['date'] != 'Unknown' else 'nodate:' + f['stem'])
        group = None
        for m in by_day[key]:
            a, b = m['schools'], f['schools']
            if a and b and len(a & b) / min(len(a), len(b)) >= 0.6:
                group = m
                break
        if group is None:
            group = dict(year=f['year'], season=f['season'], date=f['date'], name=f['name'] or f['stem'],
                         schools=set(), files=[], urls=[])
            by_day[key].append(group)
            meets.append(group)
        group['schools'] |= f['schools']
        group['files'].append(dict(path=f['path'], source=f['source'], rows=f['rows'], **f['check']))
        group['urls'] += f['urls']
    return meets


def load_listings():
    out = []
    for path in sorted(glob.glob(os.path.join(LISTINGS, '*.json'))):
        doc = json.load(open(path))
        for m in doc.get('meets', []):
            year, season = int(m.get('year') or doc['year']), m.get('season') or doc['season']
            d = m.get('date') or ''
            if season == 'Indoor' and d[:4] == str(year) and d[5:7] in ('11', '12'):
                year += 1   # MileSplit lists a December meet under its calendar year; it opens the next season
            out.append(dict(m, site=doc.get('site'), year=year, season=season, listed=doc.get('listed'),
                            listing_file=os.path.basename(path)))
    return out


def load_not_found():
    out = []
    for path in NOT_FOUND:
        if not os.path.exists(path):
            continue
        for line in open(path):
            m = re.match(r'\s*(\d{4})\s+(indoor|outdoor|xc)\b\s*(.*)', line, re.I)
            if m:
                season = {'indoor': 'Indoor', 'outdoor': 'Outdoor', 'xc': 'XC'}[m.group(2).lower()]
                out.append(dict(year=int(m.group(1)), season=season, text=m.group(3).strip()))
    return out


def near(d1, d2, days=1):
    try:
        a, b = dt.date.fromisoformat(d1[:10]), dt.date.fromisoformat(d2[:10])
    except (TypeError, ValueError):
        return False
    return abs((a - b).days) <= days


LEAGUES = 'kvac|emitl|smaa|wmc|pvc|mvc|gpc|sml|ccc'


def meet_code(name):
    """('kvac', '1a') from "KVAC Meet 1A 2026"; None when the name has no league + meet code."""
    m = re.search(r'\b(' + LEAGUES + r')\b\W*(?:indoor\W*)?(?:meet\W*)?#?(\d{1,2}[a-d]{0,2})\b', (name or '').lower())
    return (m.group(1), m.group(2)) if m else None


def has_code(m, code):
    league, c = code
    text = re.sub(r'[^a-z0-9]', '', ' '.join([m['name']] + [os.path.basename(f['path']) for f in m['files']]).lower())
    end = r'(?![a-d])' if c[-1].isalpha() else r'(?![a-d0-9])'   # "emitl1a6dec2025": a date may follow a lettered code
    return bool(re.search(league + r'(?:indoor)?(?:meet)?' + c + end, text)) or \
        (league not in text and bool(re.search(r'meet' + c + end, text)) and
         any(league in os.path.basename(f['path']).lower() for f in m['files']))


def match(listing, meets, by_url, by_stem):
    mid = mile_meet_id(listing.get('url'))
    held = by_url.get(mid) if mid else None
    if held and any(f['rows'] for f in held['files']):
        return held
    if listing.get('match'):   # a reader's verdict: this listing is the meet stored as <stem>
        return by_stem.get((listing['year'], listing['season'], listing['match']))
    if held:   # an import emptied because another file holds the meet: that file is the listing's "match"
        return held
    code = meet_code(listing.get('name'))
    if code:   # "KVAC Meet 1A": the held file that names the same league and code, within a few days
        hits = [m for m in meets if m['year'] == listing['year'] and m['season'] == listing['season']
                and near(m['date'], listing.get('date'), 4) and has_code(m, code)]
        if len(hits) == 1:
            return hits[0]
    cands = [m for m in meets if m['year'] == listing['year'] and m['season'] == listing['season']
             and near(m['date'], listing.get('date'))]
    if not cands:
        return None
    lw = words(listing.get('name')) - GENERIC
    def score(m):
        mw = words(m['name']) | {w for f in m['files'] for w in words(os.path.basename(f['path']))}
        glued = ' '.join(os.path.basename(f['path']).lower() for f in m['files'])
        return len(lw & mw) + sum(1 for w in lw - mw if len(w) >= 4 and w in glued)
    lw_all = words(listing.get('name'))
    def opposed(m):
        mw = words(m['name']) | {w for f in m['files'] for w in words(os.path.basename(f['path']))}
        return any(lw_all & o and mw & o and not lw_all & mw & o for o in OPPOSED)
    # a held MileSplit meet under another MileSplit id is another meet (the same id matched above;
    # a meet MileSplit lists twice is matched by a reader's "match")
    cands = [m for m in cands if not opposed(m) and not (mid and any(mile_meet_id(u) for u in m['urls']))]
    if not cands:
        return None
    best = max(cands, key=score)
    same_day = [m for m in cands if near(m['date'], listing.get('date'), 0)]
    if score(best) > 0:
        return best
    if len(same_day) == 1 and len(cands) == 1 and not mid:
        return best   # the only meet that day: likely the same one under another name (a MileSplit listing
                      # is left to milesplit_bulk, which compares the runners themselves)
    return None


def build():
    meets = load_have()
    by_url = {}
    # (a stem names a file within its season: wmcjvboys is a file in 2009, 2010 and 2020)
    by_stem = {(m['year'], m['season'], os.path.splitext(os.path.basename(f['path']))[0]): m
               for m in meets for f in m['files']}
    for m in meets:
        for u in m['urls']:
            mid = mile_meet_id(u)
            if mid and (mid not in by_url or any(f['rows'] for f in m['files'])):
                by_url[mid] = m
    rows = []
    for m in meets:
        rows.append(dict(year=m['year'], season=m['season'], date=m['date'], name=m['name'], status='have',
                         schools=sorted(m['schools']), files=m['files'], listed=[]))
    index = {id(m): r for m, r in zip(meets, rows)}
    for l in load_listings():
        hit = match(l, meets, by_url, by_stem)
        ref = dict(site=l['site'], id=l.get('id'), url=l.get('url'), name=l.get('name'))
        if hit is not None:
            index[id(hit)]['listed'].append(ref)
            index[id(hit)]['school_listing'] = index[id(hit)].get('school_listing') or l.get('kind', 'hs') in ('hs', 'ms')
            continue
        kind = l.get('kind', 'hs')
        if l.get('site') == 'milesplit' and l.get('url') and not re.match(r'https?://me\.milesplit', l['url']) and kind in ('hs', 'ms'):
            kind = 'out-of-state'   # a meet on another state's MileSplit: Maine rows only, low priority
        rows.append(dict(year=l['year'], season=l['season'], date=l.get('date'), name=l.get('name'),
                         status='missing' if kind in ('hs', 'ms') else 'skipped', kind=kind,
                         schools=[], files=[], listed=[ref]))
    # a listed meet held only as team scores (its results sheet lost, e.g. a reused sub5 file name)
    # is still missing its results: 2018 WMC meet 2 of 1/5 was held as WMC2.htm's scores alone
    for r in rows:
        # (a college or open meet of that day says nothing about the school meet's results)
        if r.pop('school_listing', False) and r['status'] == 'have' and r['files'] and not any(f.get('rows') for f in r['files']):
            r['status'], r['why'] = 'missing', 'held only as team scores'
    for nf in load_not_found():
        rows.append(dict(year=nf['year'], season=nf['season'], date=None, name=nf['text'], status='not_found',
                         schools=[], files=[], listed=[]))
    # a missing listing that a not-found line names (by MileSplit id) is not_found
    nf_ids = {i for nf in load_not_found() for i in re.findall(r'\b(\d{5,6})\b', nf['text'])}
    for r in rows:
        if r['status'] == 'missing' and any(x.get('id') in nf_ids for x in r['listed']):
            r['status'] = 'not_found'
    rows.sort(key=lambda r: (r['year'], SEASONS.index(r['season']), r['date'] or '', r['name'] or ''))
    out = dict(_meta=dict(built=dt.datetime.now().isoformat(timespec='seconds'),
                          note='derived by backend/meet_ledger.py; do not edit'), meets=rows)
    json.dump(out, open(LEDGER, 'w'), indent=1)
    return rows


def report(rows, season=None):
    agg = collections.defaultdict(collections.Counter)
    for r in rows:
        key = f"{r['year']}/{r['season']}"
        if season and key != season:
            continue
        agg[key][r['status']] += 1
        agg[key]['files'] += len(r['files'])
        if r['status'] == 'have':
            agg[key]['listed_have'] += bool(r['listed'])
            for f in r['files']:
                agg[key]['src:' + f['source']] += 1
                agg[key]['c:' + f.get('confidence', '?')] += 1
    print(f"{'season':13} {'meets':>6} {'files':>6} {'missing':>8} {'notfound':>8} {'certain':>8} {'high':>5} {'unver':>6} {'suspect':>8} {'changed':>8}  sources")
    for key in sorted(agg, key=lambda k: (k.split('/')[0], SEASONS.index(k.split('/')[1]))):
        c = agg[key]
        src = ' '.join(f"{k[4:]}={v}" for k, v in sorted(c.items()) if k.startswith('src:'))
        print(f"{key:13} {c['have']:6} {c['files']:6} {c['missing']:8} {c['not_found']:8} {c['c:certain']:8} {c['c:high']:5} {c['c:unverified']:6} {c['c:suspect']:8} {c['c:changed']:8}  {src}")
    tot = collections.Counter()
    for c in agg.values():
        tot.update({k: v for k, v in c.items() if k.startswith('c:')})
    print('all files:', ', '.join(f"{k[2:]} {v}" for k, v in tot.most_common()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['build', 'report', 'missing', 'review', 'signoff'])
    ap.add_argument('args', nargs='*')
    ap.add_argument('--season')
    ap.add_argument('--auto', action='store_true')
    ap.add_argument('--by', default='')
    ap.add_argument('--evidence', default='')
    a = ap.parse_args()
    if a.cmd == 'build':
        rows = build()
        report(rows, a.season)
        return
    if a.cmd == 'signoff':
        if not a.auto and not (a.args and a.by and a.evidence):
            sys.exit('signoff <path>... --by <who> --evidence <how it was checked>, or signoff --auto')
        n = signoff(set(a.args), a.by, a.evidence, auto=a.auto)
        print(f'signed off {n} files; rebuilding')
        _ctx.clear()
        report(build(), a.season)
        return
    rows = json.load(open(LEDGER))['meets']
    if a.cmd == 'review':
        # files to look at, worst first: changed sign-offs, suspect, unverified
        order = {'changed': 0, 'suspect': 1, 'unverified': 2}
        todo = [(order[f['confidence']], r['year'], r['season'], f) for r in rows for f in r['files']
                if f.get('confidence') in order and (not a.season or f"{r['year']}/{r['season']}" == a.season)]
        for _, y, s_, f in sorted(todo, key=lambda t: (t[0], t[1], t[2], t[3]['path']))[:int(a.args[0]) if a.args else 50]:
            print(f['confidence'], f['path'], f.get('score') or '-', '; '.join(f.get('warnings', [])) or f.get('was', ''))
        return
    if a.cmd == 'report':
        report(rows, a.season)
    else:
        year, season = int(a.args[0]), a.args[1]
        for r in rows:
            if r['year'] == year and r['season'] == season and r['status'] in ('missing', 'not_found'):
                print(r['status'], r['date'], r['name'], ' '.join(x.get('url') or '' for x in r['listed']))


if __name__ == '__main__':
    main()
