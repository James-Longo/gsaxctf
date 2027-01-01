"""
athlete_catalog.py - one id per runner, across every spelling of their name.

The store keys an athlete by slug(printed name + store team), so "Addison
Pellerano", "Adison Pellarano" and "Pellerano Addison" are three athletes and
none of them has a whole career. This module groups those spellings into one
runner, with evidence. Every individual result is grouped by (school,
gender, printed name). Inside one school and gender, candidate pairs are
found by how their names relate (case/order/punctuation, joined surnames, a
typo, truncation to a column width, a dropped leading letter, nicknames,
extra name tokens) and settled by the rule: a runner stays on one team and
never races against themself, so two spellings that never share a race are
one runner -- unless the results contradict it:

  * two spellings in the same race are two people (hard);
  * graduation years that disagree are two people;
  * a combined span longer than a career (LONG_SPAN) keeps them apart;
  * track only: no event in common, or marks more than 25% apart.

Long careers on one team are NOT evidence of two people: a middle school and
high school can share a team. A one-token or initial name ("Smith",
"J Smith") joins the one full-name runner on the roster it can be, else it
stays its own entry. Nothing is left for a person to decide. A correction
goes in backend/data/athlete_decisions.json (`review-import`): decisions
are permanent and override the rule.

Relay teams are not athletes but are kept as their own entities: one relay
team is one school, gender, event and SET of legs, so the same four runners
in another order are the same team.

Ids: a runner's catalog id is the store id of their main spelling (the one
with the most results), so most runners -- never split -- keep the id they
have now. The store itself is not rewritten (its row ids derive from the
store athlete id and drive the double-ingest guard); the catalog is a map
from store ids to runners that PR flags, the athlete registry, the site and
the XC simulator all resolve through.

    python3 -m backend.athlete_catalog build          # pairs, rule -> catalog
    python3 -m backend.athlete_catalog stats
    python3 -m backend.athlete_catalog review-import <decisions.json> --by <who>
    python3 -m backend.athlete_catalog apply          # PR flags + registry
"""

import argparse
import collections
import gzip
import itertools
import json
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend import json_store as js  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, 'backend', 'data')
CATALOG_PATH = os.path.join(DATA, 'athlete_catalog.json.gz')
DECISIONS_PATH = os.path.join(DATA, 'athlete_decisions.json')
GRADE_QUEUE_PATH = os.path.join(DATA, 'grade_review_queue.json')
BUILDER_VERSION = 1

GRADE_WORDS = {'FR': 9, 'FY': 9, 'SO': 10, 'JR': 11, 'SR': 12}
GRADE_TOKENS = {'fr', 'so', 'jr', 'sr', 'ms'}
SUFFIX_TOKENS = {'ii', 'iii', 'iv'}
# a runner's results can span middle school and high school on one team;
# beyond this many academic years a span is worth a reviewer's look
LONG_SPAN = 7

# English diminutives seen in Maine results (pairs are review, never auto)
NICK = [
    ('matthew', 'matt'), ('michael', 'mike'), ('christopher', 'chris'),
    ('nicholas', 'nick'), ('alexander', 'alex'), ('alexandra', 'alex'),
    ('benjamin', 'ben'), ('samuel', 'sam'), ('samantha', 'sam'),
    ('william', 'will'), ('william', 'bill'), ('william', 'liam'),
    ('robert', 'rob'), ('robert', 'bob'), ('robert', 'bobby'),
    ('richard', 'rick'), ('richard', 'ricky'), ('richard', 'rich'),
    ('james', 'jim'), ('james', 'jimmy'), ('joseph', 'joe'), ('joseph', 'joey'),
    ('daniel', 'dan'), ('daniel', 'danny'), ('jonathan', 'jon'),
    ('jonathan', 'john'), ('john', 'jack'), ('thomas', 'tom'),
    ('thomas', 'tommy'), ('anthony', 'tony'), ('andrew', 'andy'),
    ('andrew', 'drew'), ('zachary', 'zach'), ('zachary', 'zack'),
    ('zachary', 'zac'), ('jacob', 'jake'), ('joshua', 'josh'),
    ('timothy', 'tim'), ('patrick', 'pat'), ('steven', 'steve'),
    ('stephen', 'steve'), ('edward', 'ed'), ('edward', 'eddie'),
    ('elizabeth', 'liz'), ('elizabeth', 'beth'), ('elizabeth', 'lizzie'),
    ('elizabeth', 'eliza'), ('elizabeth', 'libby'), ('katherine', 'kate'),
    ('katherine', 'katie'), ('kathryn', 'kate'), ('kathryn', 'katie'),
    ('catherine', 'cate'), ('catherine', 'katie'), ('margaret', 'maggie'),
    ('margaret', 'meg'), ('rebecca', 'becca'), ('rebecca', 'becky'),
    ('jennifer', 'jen'), ('jennifer', 'jenny'), ('abigail', 'abby'),
    ('abigail', 'abbie'), ('madeline', 'maddie'), ('madeleine', 'maddie'),
    ('madison', 'maddie'), ('isabella', 'bella'), ('isabelle', 'bella'),
    ('isabel', 'izzy'), ('isabella', 'izzy'), ('olivia', 'liv'),
    ('victoria', 'tori'), ('gabriella', 'gabby'), ('gabrielle', 'gabby'),
    ('caroline', 'carrie'), ('emily', 'em'), ('emma', 'em'),
    ('allison', 'ally'), ('alexis', 'lexi'), ('nathaniel', 'nate'),
    ('nathan', 'nate'), ('gregory', 'greg'), ('jeffrey', 'jeff'),
    ('kenneth', 'ken'), ('ronald', 'ron'), ('donald', 'don'),
    ('charles', 'charlie'), ('charlotte', 'charlie'), ('frederick', 'fred'),
    ('theodore', 'theo'), ('theodore', 'ted'), ('benjamin', 'benji'),
    ('maxwell', 'max'), ('maximilian', 'max'), ('cameron', 'cam'),
    ('jackson', 'jack'), ('peter', 'pete'), ('douglas', 'doug'),
    ('susanna', 'susie'), ('susan', 'sue'), ('christina', 'tina'),
    ('christine', 'chris'), ('kristen', 'kris'), ('jessica', 'jess'),
    ('jessica', 'jessie'), ('stephanie', 'steph'), ('natalie', 'nat'),
    ('josephine', 'josie'), ('evelyn', 'evie'), ('eleanor', 'ellie'),
    ('eleanor', 'nora'), ('gabriel', 'gabe'), ('mitchell', 'mitch'),
    ('spencer', 'spence'), ('sebastian', 'seb'), ('vincent', 'vinny'),
    ('lawrence', 'larry'), ('raymond', 'ray'), ('henry', 'hank'),
]
# More short forms, added 2026-12-22: each splits runners in the store who share a school, a surname and events and
# are almost never seen in one race (David/Dave 11 pairs, none in one race).
NICK += [(full, short) for full, shorts in {
    'david': 'dave davey', 'robert': 'robbie', 'abraham': 'abe', 'mathew': 'matt', 'sullivan': 'sully',
    'harold': 'harry', 'timothy': 'timmy', 'oliver': 'ollie', 'theodore': 'teddy', 'jonathan': 'jonny',
    'kenneth': 'kenny', 'nicolas': 'nick', 'tobias': 'toby', 'edmund': 'eddie', 'alfred': 'alfie',
    'gerald': 'gerry jerry', 'frederick': 'freddie fritz', 'donald': 'donnie', 'joshua': 'joshie', 'jakob': 'jake',
    'cassandra': 'cassie', 'kassandra': 'kassie', 'kassandre': 'kassie', 'allison': 'allie ali', 'alison': 'allie ally ali',
    'allyson': 'allie ally ali', 'alexandra': 'allie ali ally lexi', 'nicole': 'nikki', 'lillian': 'lily lilly', 'lilian': 'lily',
    'addison': 'addie addy', 'adeline': 'addie addy', 'madelyn': 'maddy maddie madi', 'madeline': 'maddy madi',
    'madeleine': 'maddy madi', 'madison': 'maddy madi', 'madalyn': 'maddie maddy', 'melissa': 'missy',
    'kathleen': 'katie kate', 'katherine': 'katy', 'kathryn': 'katy', 'katharine': 'katie kate', 'catherine': 'catie cathy',
    'katelyn': 'katie kate katy', 'katelynn': 'katie kate', 'kaitlyn': 'katie kate', 'kaitlin': 'katie kate',
    'kaitlynn': 'katie', 'cathalina': 'cathy', 'abigail': 'abbey', 'tabitha': 'tabby', 'gabrielle': 'gabi gabbie',
    'gabriella': 'gabi gabbie', 'guinevere': 'gwen', 'samantha': 'sammi sammy', 'lucia': 'lucy', 'lucinda': 'lucy',
    'elisabeth': 'ellie liz', 'elizabeth': 'ellie lizzy', 'rosemary': 'rosie', 'theresa': 'tess', 'emily': 'emmy',
    'dustin': 'dusty', 'evelyn': 'evvie', 'jacalyn': 'jacki jackie', 'jacqueline': 'jackie', 'michaela': 'mickey',
}.items() for short in shorts.split()]
NICKSET = {frozenset(p) for p in NICK}


# ---------------------------------------------------------------------------
# String helpers
# ---------------------------------------------------------------------------

@js._memo
def osa(a, b):
    """Optimal string alignment distance (Levenshtein + adjacent swap)."""
    la, lb = len(a), len(b)
    if abs(la - lb) > 3:
        return 9
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            c = a[i - 1] != b[j - 1]
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[la][lb]


def soundex(s):
    codes = {**dict.fromkeys('bfpv', '1'), **dict.fromkeys('cgjkqsxz', '2'),
             **dict.fromkeys('dt', '3'), 'l': '4', **dict.fromkeys('mn', '5'), 'r': '6'}
    s = re.sub(r'[^a-z]', '', s.lower())
    if not s:
        return ''
    out, last = s[0].upper(), codes.get(s[0], '')
    for ch in s[1:]:
        c = codes.get(ch, '')
        if c and c != last:
            out += c
        if ch not in 'hw':
            last = c
    return (out + '000')[:4]


def clean_name(raw):
    """(cached; a fresh list each call, since callers keep and change it)"""
    return list(_clean_name(raw))


@js._memo
def _clean_name(raw):
    return tuple(_clean_name_impl(raw))


def _clean_name_impl(raw):
    """Printed name -> tokens: column bleed ('Drake Smith    LE'), punctuation,
    grade tags and generational suffixes dropped."""
    s = re.sub(r'&#39;', "'", raw or '')
    s = re.sub(r'\s{2,}[A-Z]{1,4}(\s+[a-z]{1,4})?\s*$', '', s).strip()
    s = re.sub(r'^[Xx]\s+(?=\S)', '', s)   # "X McGrath": MileSplit's exhibition mark
    s = s.lower().replace("'", '').replace('’', '').replace('`', '').replace('.', ' ')
    s = re.sub(r'[-_/]', ' ', s)
    toks = re.findall(r'[a-z]+', s)
    while len(toks) > 2 and toks[-1] in GRADE_TOKENS | SUFFIX_TOKENS:
        toks.pop()
    # 'St. Pierre', 'StPierre' and 'Van Dintel', 'VanDintel' are one surname, with or without a first name
    # (also turned around: 'Van Lonkhuyzen Ben', and 'Clair Abby St' from "St Clair, Abby" cut at the wrong space)
    lone = bool(js.LONE_SURNAME.fullmatch((raw or '').strip())) or len(toks) == 3
    if len(toks) == 3 and toks[-1] == 'st':
        toks = [toks[1], 'st', toks[0]]
    for i in range(len(toks) - 1):
        if len(toks[i + 1]) >= 3 and (toks[i] == 'st' or toks[i] == 'van' and (i or lone)):
            toks[i:i + 2] = [toks[i] + toks[i + 1]]
            break
    return toks


def grade_num(g):
    s = str(g or '').strip().upper()
    if not s:
        return None
    if s in GRADE_WORDS:
        return GRADE_WORDS[s]
    m = re.fullmatch(r'0?(\d{1,2})', s)
    if m:
        n = int(m.group(1))
        return n if 5 <= n <= 12 else None
    return None


def grade_fits(unit, g):
    """A grade a runner on this school unit can be in (elementary schools send 3rd and 4th
    graders to middle-school races; a middle school has no grade over 8)."""
    return 3 <= g <= 12 and not (unit.startswith('me-ms-') and g > 8)


def academic_year(year, season):
    """Academic year named by its spring: fall 2025 XC belongs to 2026."""
    y = int(year)
    return y + 1 if season == 'XC' else y


def gender_of(event):
    m = re.match(r'(Boys|Girls|Men|Women|Mixed)', event or '')
    g = m.group(1) if m else '?'
    return {'Men': 'Boys', 'Women': 'Girls'}.get(g, g)


def family(event, season):
    e = (event or '').lower()
    if season == 'XC' or 'cross country' in e:
        return 'xc'
    # (a combined event's leg, "Indoor Pentathlon: 55 Meter Hurdles", is a
    # multi-event mark, not a hurdler's)
    if re.search(r'triathlon|pentathlon|heptathlon|decathlon', e):
        return 'multi'
    for k, f in (('hurdle', 'hurdles'), ('steeple', 'distance'), ('jump', 'jumps'),
                 ('vault', 'jumps'), ('put', 'throws'), ('weight throw', 'throws'),
                 ('discus', 'throws'), ('javelin', 'throws'), ('hammer', 'throws'),
                 ('pentathlon', 'multi'), ('heptathlon', 'multi'),
                 ('decathlon', 'multi'), ('walk', 'walk')):
        if k in e:
            return f
    if 'mile' in e:
        return 'distance'
    m = re.search(r'(\d+)\s*(meter|m\b|yard)', e)
    if m:
        d = int(m.group(1))
        return 'sprint' if d <= 400 else ('mid' if d <= 1000 else 'distance')
    return 'other'


def is_relay(name, event):
    return ',' in (name or '') or 'relay' in (event or '').lower()


@js._memo
def is_team_label(name, team):
    """'Brewer B', 'MDI  A Relay', 'a runner1' are labels, not athletes."""
    n = re.sub(r'\s+', ' ', (name or '').strip())
    if not n or re.search(r'relay|runner\s*\d|^team\b|unknown|^tbd', n, re.I):
        return True
    m = re.match(r'^(.*\S)\s+([A-Fa-f]{1,2})$', n)
    if m:
        pre = m.group(1).lower().replace('.', '').strip()
        hay = (team or '').lower().replace('.', '')
        if pre and (pre in hay or pre.split()[0] in hay):
            return True
        # "GSA A" for George Stevens Academy: the team's initials
        initials = ''.join(w[0] for w in re.findall(r'[a-z]+', hay))
        if pre and len(pre) >= 2 and ' ' not in pre and initials.startswith(pre):
            return True
    return False


BLEED = re.compile(r'\s{2,}[A-Z]{1,4}(\s+[a-z]{1,4})?\s*$')


def tidy(name):
    """A printed name without column bleed ('Drake Smith    LE') or doubled spaces."""
    return re.sub(r'\s+', ' ', BLEED.sub('', name or '')).strip()


PARTICLES = {'de', 'da', 'van', 'von', 'la', 'le', 'del', 'della', 'di', 'du', 'der', 'den', 'dos', 'das', 'y'}
ROMAN = {'II', 'III', 'IV', 'JR', 'SR', 'JR.', 'SR.'}


def _bad_word(w, all_caps=False):
    # (two capitals are initials -- 'DJ Smith', 'AJ' -- unless the whole name is in capitals)
    letters = re.sub(r"[^A-Za-z]", '', w)
    return bool(letters) and ((w.islower() and w not in PARTICLES)
                              or (w.isupper() and len(letters) >= (2 if all_caps else 3) and w not in ROMAN))


def _all_caps(name):
    return sum(c.isalpha() for c in name or '') > 3 and (name or '').isupper()


def bad_case(name):
    """A name printed all lower or all capitals, wholly or in one word ('caitlin Jenkins', 'MIKHAIL EL BADRY')."""
    return any(_bad_word(w, _all_caps(name)) for w in (name or '').split())


def recase(name):
    """Proper case for the words a sheet printed all lower or all capitals; other words as printed
    ('caitlin Jenkins' -> 'Caitlin Jenkins', 'MIKHAIL EL BADRY' -> 'Mikhail El Badry', 'McKay' stays)."""
    caps = _all_caps(name)

    def word(w):
        if not _bad_word(w, caps):
            return w
        return re.sub(r"[A-Za-z]+", lambda m: m.group(0)[0].upper() + m.group(0)[1:].lower(), w)
    return ' '.join(word(w) for w in (name or '').split())


def recase_legs(legs, good_name):
    """A relay's leg list ('Sophie Neville, carmen Doe') with each badly cased leg recased the way a
    single row is: its catalog name when it has the same letters, else proper case when the catalog knows
    the runner (good_name(leg) -> catalog name or None). A list whose parts are not all full names
    ('Shurtleff, miranda', surname-first) stays as printed."""
    parts = (legs or '').split(', ')
    if len(parts) < 2 or any(len(p.split()) < 2 for p in parts):
        return legs
    out = []
    for p in parts:
        if bad_case(p):
            good = good_name(p)
            p = good if good and same_letters(good, p) and not bad_case(good) else recase(p) if good else p
        out.append(p)
    return ', '.join(out)


def same_letters(a, b):
    """One name but for its letter case. Spacing and hyphens count: they are part of the store id, and
    'MIKE MC COLLETT' rewritten as 'Mike McCollett' became another athlete at the next build."""
    return (a or '').lower().split() == (b or '').lower().split()


# first names cut off at a sheet's column width ('Russell-Bickford, Jennif'); only cuts that are no name themselves
# and can end one way ('Micha', 'Corin', 'Natali', 'Alexandr' are names)
CUT_FIRSTS = {'jennif': 'Jennifer', 'samanth': 'Samantha', 'samant': 'Samantha', 'rebecc': 'Rebecca',
              'courtn': 'Courtney', 'zachar': 'Zachary', 'anthon': 'Anthony', 'jessic': 'Jessica',
              'jacqueli': 'Jacqueline', 'meliss': 'Melissa', 'phoeb': 'Phoebe', 'dominiq': 'Dominique',
              'chelse': 'Chelsea', 'mercede': 'Mercedes', 'ashto': 'Ashton', 'isaa': 'Isaac'}


def whole_first(name):
    """The shown name with a first name cut by the sheet's column written out."""
    first, _, rest = name.partition(' ')
    return f'{CUT_FIRSTS[first.lower()]} {rest}' if rest and first.lower() in CUT_FIRSTS else name


def display_name(names_counts, first_freq=None, meets=None):
    """Canonical spelling for a cluster: a clean First Last in proper case,
    then the spelling with the most results (both word orders of one spelling
    counted together). Word order then follows whichever word more often
    leads a name than ends one across the store (first_freq: word -> (that
    share, how often the word is seen)), so a runner printed "Pelletier
    Caleb" in most files still reads "Caleb Pelletier", and "Dulcie Mitchell"
    is not reversed. A rare word's share is only its own runner's sheets, so
    it counts as neither ('Jenson Niejadlik' keeps the order printed most).
    Hyphen and space forms of a name are one spelling ('Manner-Wheeldon',
    'Manner Wheeldon'), and with meets (printed name -> its meets) a
    spelling seen at more meets beats one a single timer repeats on many
    rows by a clear margin ('Orion Ouellette' at 10 meets over 'Ouelette' on
    11 rows at 5)."""
    first_freq = first_freq or {}
    meets = meets or {}
    tidy_counts = collections.Counter()
    for name, n in names_counts.items():
        tidy_counts[tidy(name)] += n

    def words(nm):
        return tuple(sorted(t.lower().strip('.') for t in re.sub(r'(?<=\w)[-\u2010\u2011](?=\w)', ' ', nm).split()))

    def quality(nm):
        toks = nm.split()
        return (len(toks) >= 2,
                len(toks[0].rstrip('.')) > 1,                # a first name, not an initial
                all(t[:1].isupper() for t in toks),          # every word capitalized
                not nm.isupper() and not nm.islower(),       # mixed case
                not re.search(r'\b(?!(?:St|Ste|Jr|Sr|Mt)\.)[^\W\d_]{2,}\.', nm))   # no stray period: 'Bailey. Mercer'

    def share(t):
        sh, seen = first_freq.get(t, (0.5, 0))
        return sh if seen >= 20 else 0.5

    spelled = collections.Counter()
    seen_at = collections.defaultdict(set)
    for nm, n in names_counts.items():
        spelled[words(tidy(nm))] += n
        seen_at[words(tidy(nm))] |= set(meets.get(nm, ()))
    best = max(tidy_counts, key=lambda nm: (quality(nm), spelled[words(nm)], tidy_counts[nm], len(nm)))
    # (meets overrule rows only by a clear margin: 3 meets against 2 is noise, and 'Barlett' would beat 'Bartlett')
    wide = [nm for nm in tidy_counts if quality(nm) == quality(best)
            and len(seen_at[words(nm)]) >= max(2 * len(seen_at[words(best)]), len(seen_at[words(best)]) + 3)]
    if wide:
        best = max(wide, key=lambda nm: (len(seen_at[words(nm)]), spelled[words(nm)], tidy_counts[nm], len(nm)))
    orders = [nm for nm in tidy_counts if words(nm) == words(best) and quality(nm) == quality(best)]

    def first_first(nm):
        lo = [t.lower() for t in nm.split()]
        # (only a clear difference turns a two-word name round; 'Abby St. Clair' is not 'Clair Abby St')
        return len(lo) != 2 or share(lo[0]) > share(lo[-1]) - 0.2
    # (the order printed three times as often stands -- 'Harvey Crider' 58, 'Crider Harvey' once -- unless
    # its words plainly say it is reversed: 'Pelletier Caleb')
    ranked = sorted(orders, key=lambda nm: (tidy_counts[nm], len(nm)), reverse=True)
    if len(ranked) > 1 and tidy_counts[ranked[0]] >= 3 * tidy_counts[ranked[1]]:
        lo = [t.lower() for t in ranked[0].split()]
        if len(lo) != 2 or share(lo[-1]) - share(lo[0]) < 0.6:
            return recase(ranked[0])
    return recase(max(orders, key=lambda nm: (first_first(nm), tidy_counts[nm], len(nm))))


# ---------------------------------------------------------------------------
# Loading the store
# ---------------------------------------------------------------------------

def _unit_for(folder, team, cache={}):
    """School unit (catalog id) a store team folder belongs to, or a
    'store:' placeholder for folders the school catalog cannot place."""
    if folder not in cache:
        try:
            from backend import school_catalog as sc
            sid = sc.id_for_store_name(team) or sc.id_for_store_name(folder.replace('_', ' '))
        except Exception:  # noqa: BLE001 - catalog optional
            sid = None
        cache[folder] = sid or f'store:{team}'
    return cache[folder]


def load_rows():
    """Every row of the store as a compact tuple:
    (folder, team, unit, year, season, ay, name, store_id, event, mark, grade, meet, date)."""
    out = []
    for folder in sorted(os.listdir(js.TEAMS_DIR)):
        d = os.path.join(js.TEAMS_DIR, folder)
        if not os.path.isdir(d):
            continue
        team = js.canonical_team_name(folder)
        unit = _unit_for(folder, team)
        for key, fn in js._chunk_files(d):
            year, _, season = key.partition('_')
            if not year.isdigit():
                continue
            ay = academic_year(year, season)
            for p in js.enrich_rows(team, key, js._load_json(os.path.join(d, fn), [])):
                out.append((folder, team, unit, int(year), season, ay,
                            p.get('athlete_name', '') or '', p.get('athlete_id', ''),
                            p.get('event', ''), p.get('mark', ''), grade_num(p.get('grade')),
                            p.get('meet_name', '') or '', (p.get('date') or '')[:10]))
    return out


# ---------------------------------------------------------------------------
# Entities
# ---------------------------------------------------------------------------

def entity_key(unit, gender, name):
    """One name is one entry whatever its letter case: apply() rewrites 'CRONIN' to 'Cronin' in the store,
    so a key that kept the case gave the build after a sync and the next build different runners."""
    return f"{unit}|{gender}|{' '.join((name or '').lower().split(' '))}"


def relay_key(unit, gender, name):
    """One relay team is one school, gender and set of legs, in any order and
    any event: the store id of a relay (its printed legs + school) does not
    name the event, so the 4x100 and 4x200 of the same four are one team."""
    legs = sorted(' '.join(clean_name(x)) for x in name.split(',') if clean_name(x))
    return f'relay|{unit}|{gender}|' + ';'.join(legs)


def relay_leg_names(name):
    """The printed legs of a relay row ('A B, C D, ...'); a file that prints
    them last name first ('Saucier, Taylor, Stivers, Harrison, ...') gives
    eight one-word pieces, read in pairs."""
    legs = [x.strip() for x in (name or '').split(',') if clean_name(x)]
    if len(legs) == 8 and all(len(x.split()) == 1 for x in legs):
        legs = [f'{legs[i + 1]} {legs[i]}' for i in range(0, 8, 2)]
    return legs


def leg_near(a, b):
    """A printed name a is a spelling b (token lists from clean_name): same
    first name and a surname one or two slips apart ('King-Ofsiani' /
    'King-Ofsiany', 'Kingofsiany'), the same surname and a first name one
    slip apart ('Zac' / 'Zach') or an initial, or a surname printed alone."""
    if len(a) < len(b) and b[-len(a):] == a:
        return len(''.join(a)) >= 4      # the leg printed as a surname alone
    if len(b) < len(a) and a[-len(b):] == b:
        return False                     # a surname-alone spelling never claims a full name
    if len(a) < 2 or len(b) < 2:
        return False
    fa, la, fb, lb = a[0], ''.join(a[1:]), b[0], ''.join(b[1:])
    if fa == fb:
        return len(la) >= 4 and osa(la, lb) <= (1 if len(la) < 7 else 2)
    if la == lb and len(la) >= 3:
        return (min(len(fa), len(fb)) == 1 and fa[0] == fb[0]) or (min(len(fa), len(fb)) >= 3 and osa(fa, fb) <= 1)
    return False


def leg_genders(gender):
    """The rosters a relay's legs come from: a mixed relay's legs are the
    team's boys and girls (never a separate 'Mixed' runner)."""
    return (gender,) if gender in ('Boys', 'Girls') else ('Boys', 'Girls')


def other_genders(gender):
    """Where else a leg can be: a coed relay printed under a boys' or girls'
    event (or a sheet that files a relay under the wrong gender) has legs of
    the other gender; tried only when no runner of the relay's gender fits."""
    return {'Boys': ('Girls',), 'Girls': ('Boys',)}.get(gender, ())


def match_leg(name, unit, gender, ay, roster, spell, prefer=None):
    """The runner a printed relay leg is: on the team's roster that season,
    else the season before or after (roster: (unit, gender, ay) -> ids;
    spell: id -> cleaned spellings). The exact spelling in any of the three
    seasons wins over a near one ('Jenn Adams' a season away beats 'Kristen
    Adams' this season); None when no runner, or more than one, fits."""
    if ',' in name:          # 'Saucier, Taylor'
        last, first = name.split(',', 1)
        name = f'{first} {last}'
    toks = clean_name(name)
    if not toks:
        return None
    key = ' '.join(toks)
    for test in (lambda sp: sp == key, lambda sp: leg_near(toks, sp.split())):
        for y in (ay, ay - 1, ay + 1):
            hit = [a for a in roster.get((unit, gender, y), ()) if any(test(sp) for sp in spell.get(a, ()))]
            if len(hit) == 1:
                return hit[0]
            if hit:
                # two runners of one name: the one the leg's own printing is filed under
                # (Edward Little's 'Josh Martin 12' and plain 'Josh Martin', 2007)
                return prefer if prefer in hit else None
    return None


def _two_in_one_race(e):
    """A surname or initial printed twice in one XC race at different times (more than a second
    apart): two runners under one printed name."""
    for race, marks in e['race_marks'].items():
        if '|XC|' not in race or len(marks) < 2:
            continue
        secs = sorted(s for s in (_mark_secs(m) for m in marks) if s is not None)
        if secs and secs[-1] - secs[0] > 1:
            return True
    return False


def _side_by_side(a, b):
    """Two full names that are not spellings of each other, or that carry different middle initials
    ('Kevin A Smith', 'Kevin J Smith'), both entered in two or more of the same meets: two runners.
    (One shared meet is not enough: a sheet can misprint a name two ways, 'Kelly Tanan' / 'Kelly Tyran'.)"""
    if len(a['meets'] & b['meets']) < 2 or _short_form(a) or _short_form(b):
        return False
    ta, tb = a['toks'], b['toks']
    if len(ta) < 2 or len(tb) < 2:
        return False
    if len(ta) == len(tb) == 3 and (ta[0], ta[2]) == (tb[0], tb[2]) and len(ta[1]) == len(tb[1]) == 1:
        return ta[1] != tb[1]
    return not name_relation(a, b)


def _mark_secs(m):
    p = re.fullmatch(r'(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)', str(m or '').strip())
    return int(p.group(1) or 0) * 3600 + int(p.group(2)) * 60 + float(p.group(3)) if p else None


def build_entities(rows):
    ents, relays = {}, {}
    for (folder, team, unit, year, season, ay, name, aid, event, mark, g, meet, d) in rows:
        gender = gender_of(event)
        if is_relay(name, event):
            if ',' not in name:
                continue
            k = relay_key(unit, gender, name)
            r = relays.setdefault(k, dict(unit=unit, gender=gender, events=collections.Counter(),
                                          members=collections.Counter(), names=collections.Counter(),
                                          teams=collections.Counter(), seasons=set(), ays=set()))
            r['events'][event] += 1
            r['members'][aid] += 1
            r['names'][name] += 1
            r['teams'][team] += 1
            r['seasons'].add(season)
            r['ays'].add(ay)
            continue
        if is_team_label(name, team):
            continue
        k = entity_key(unit, gender, name)
        if _short_form(dict(toks=clean_name(name))):
            # (one entry per season: the store files a short name per season,
            # each to be attached to the runner it belongs to)
            k = f'{k} #{year} {season}'
        elif '--from-' in aid:
            # (another person of the name, years later: json_store.split_id)
            k = f"{k} @{aid.rsplit('--from-', 1)[1]}"
        e = ents.get(k)
        if e is None:
            e = ents[k] = dict(key=k, unit=unit, g=gender, name=name, toks=clean_name(name),
                               num=tuple(re.findall(r'\d+', name)), n=0, ays=set(), years=set(),
                               seasons=collections.Counter(), grads=collections.Counter(),
                               grad_meets=collections.defaultdict(set),
                               grad_ays=collections.defaultdict(collections.Counter),
                               sid_ays=collections.defaultdict(set),
                               races=set(), meets=set(), fams=set(), best={},
                               race_marks=collections.defaultdict(set),
                               names=collections.Counter(), name_meets=collections.defaultdict(set),
                               ay_sports=set(),
                               members=collections.Counter(), teams=collections.Counter())
        e['n'] += 1
        e['names'][name] += 1        # (each printing, for the display name)
        e['name_meets'][name].add(f'{meet}|{year}|{season}')
        e['ays'].add(ay)
        e['sid_ays'][aid].add(ay)
        e['ay_sports'].add((ay, 'xc' if season == 'XC' else 'track'))
        e['years'].add(year)
        e['seasons'][season] += 1
        # (a middle school has no grade over 8: MileSplit's 'Yr 12' in a middle-school meet is an age or a typo)
        if g is not None and not (unit.startswith('me-ms-') and g > 8):
            e['grads'][ay + 12 - g] += 1
            e['grad_ays'][ay + 12 - g][ay] += 1
            e['grad_meets'][ay + 12 - g].add(f'{meet}|{d}')
        e['races'].add(f'{meet}|{year}|{season}|{event}')
        e['race_marks'][f'{meet}|{year}|{season}|{event}'].add(mark)
        e['meets'].add(f'{meet}|{year}|{season}')
        e['fams'].add(family(event, season))
        e['members'][aid] += 1
        e['teams'][team] += 1
        try:
            v, _ = js.parse_mark_value(mark, event)
        except Exception:  # noqa: BLE001
            v = None
        if v:
            k2 = (event, ay)
            cur = e['best'].get(k2)
            if cur is None or (v > cur if js.is_distance_event(event) else v < cur):
                e['best'][k2] = v
    # a store id is one relay team (a race read as the wrong gender files
    # the same printed relay under both)
    owner = {}
    for k in list(relays):
        r = relays[k]
        into = next((owner[sid] for sid in r['members'] if sid in owner), None)
        if into is None:
            for sid in r['members']:
                owner[sid] = k
            continue
        t = relays.pop(k)
        for f in ('events', 'members', 'names', 'teams'):
            relays[into][f].update(t[f])
        relays[into]['seasons'] |= t['seasons']
        relays[into]['ays'] |= t['ays']
        for sid in t['members']:
            owner[sid] = into
    for e in ents.values():
        e['ays'] = sorted(e['ays'])
        e['years'] = sorted(e['years'])
    return ents, relays


# ---------------------------------------------------------------------------
# Candidate pairs and evidence
# ---------------------------------------------------------------------------

def name_relation(a, b):
    """How two names relate, or None. Returns (relation, detail)."""
    ta, tb = a['toks'], b['toks']
    if not ta or not tb:
        return None
    if sorted(ta) == sorted(tb):
        return ('trivial', 'case/punctuation/order/spacing')
    if ''.join(sorted(ta)) == ''.join(sorted(tb)) or ''.join(ta) == ''.join(tb):
        return ('concat', 'space or hyphen joined')
    if len(ta) == len(tb) and len(ta) >= 2 and ta[1:] == tb[1:] and ta[0] != tb[0]:
        s1, l1 = sorted((ta[0], tb[0]), key=len)
        if len(s1) >= 2 and len(l1) - len(s1) <= 2 and l1.endswith(s1):
            return ('leaddrop', f'{l1}->{s1}')
    ja, jb = ' '.join(ta), ' '.join(tb)
    short, long_ = (ja, jb) if len(ja) <= len(jb) else (jb, ja)
    if len(short) >= 12 and long_.startswith(short) and len(ta) >= 2 and len(tb) >= 2:
        return ('truncated', f'{len(short)}-character prefix')
    if len(ta) == 1 or len(tb) == 1:
        one, other = (ta, tb) if len(ta) == 1 else (tb, ta)
        if len(other) >= 2 and one[0] in other:
            return ('single', 'one-token name')
        return None
    sa, sb = set(ta), set(tb)
    if (sa < sb or sb < sa) and len(sa & sb) >= 2:
        return ('subset', 'extra name token')
    if len(ta) == len(tb) >= 3 and ta[0] == tb[0] and ta[-1] == tb[-1]:
        # first and last words agree, one middle word differs: "Stiles-Martin" / "Stilles-Martin"
        diff = [(x, y) for x, y in zip(ta, tb) if x != y]
        if len(diff) == 1:
            x, y = diff[0]
            d = osa(x, y)
            if d <= (1 if min(len(x), len(y)) <= 5 else 2):
                return ('typo_last', f'{x}~{y} d={d}')
    best = None
    for (fa, la_), (fb, lb) in (((ta[0], ta[-1]), (tb[0], tb[-1])),
                                ((ta[0], ta[-1]), (tb[-1], tb[0]))):
        for rel in _pair_rel(fa, la_, fb, lb):
            if best is None or rel[2] < best[2]:
                best = rel
    return (best[0], best[1]) if best else None


def _pair_rel(fa, la_, fb, lb):
    out = []
    lim = lambda s: 1 if len(s) <= 5 else 2  # noqa: E731
    if fa == fb and la_ != lb:
        d = osa(la_, lb)
        if d <= lim(min(la_, lb, key=len)):
            out.append(('typo_last', f'{la_}~{lb} d={d}', d))
    if la_ == lb and fa != fb:
        if frozenset((fa, fb)) in NICKSET:
            out.append(('nickname', f'{fa}/{fb}', 1))
        elif len(fa) == 1 or len(fb) == 1:
            if fa[0] == fb[0]:
                out.append(('initial', f'{fa}/{fb}', 1))
        elif (fa.startswith(fb) or fb.startswith(fa)) and min(len(fa), len(fb)) >= 3:
            out.append(('prefix_first', f'{fa}/{fb}', 1))
        else:
            d = osa(fa, fb)
            if d <= lim(min(fa, fb, key=len)):
                out.append(('typo_first', f'{fa}~{fb} d={d}', d))
    if fa != fb and la_ != lb and len(fa) > 2 and len(fb) > 2:
        if osa(fa, fb) == 1 and osa(la_, lb) == 1:
            out.append(('typo_both', f'{fa}~{fb},{la_}~{lb}', 2))
    return out


def blocking_keys(e):
    keys = set()
    for t in e['toks']:
        keys.add(('sx', soundex(t)))
        if len(t) >= 3:
            keys.add(('p3', t[:3]))
        if len(t) >= 4:
            keys.add(('s3', t[-3:]))
    j = ' '.join(e['toks'])
    if len(j) >= 6:
        keys.add(('d1', j[1:4]))
        keys.add(('d1', j[:3]))
        keys.add(('d2', j[2:5]))
    return keys


def _mark_gap(a, b):
    gaps = []
    for (ev, ay), va in a['best'].items():
        for dy in (-1, 0, 1):
            vb = b['best'].get((ev, ay + dy))
            if vb:
                gaps.append(abs(va - vb) / min(va, vb))
    return min(gaps) if gaps else None


def _grad_check(a, b):
    ga, gb = a['grads'], b['grads']
    if not ga or not gb:
        return 'unknown', None, None
    ma, mb = ga.most_common(1)[0][0], gb.most_common(1)[0][0]
    if ma == mb:
        return 'agree', ma, mb
    sa, sb = ga[ma] / sum(ga.values()), gb[mb] / sum(gb.values())
    if sum(ga.values()) >= 2 and sum(gb.values()) >= 2 and sa >= .75 and sb >= .75:
        return 'conflict', ma, mb
    return ('mixed' if set(ga) & set(gb) else 'conflict_weak'), ma, mb


def evaluate(a, b, rel, tf):
    """Evidence for one candidate pair and the code layer's label:
    'auto' (merge), 'reject' (two people: same race, graduation years),
    'separate' (kept apart: the results contradict one runner) or, for a
    one-token or initial name, 'review' until resolve_by_roster settles it."""
    major, minor = (a, b) if a['n'] >= b['n'] else (b, a)
    co_race = len(a['races'] & b['races'])
    co_meet = len(a['meets'] & b['meets'])
    ays = sorted(set(a['ays']) | set(b['ays']))
    span = ays[-1] - ays[0] + 1
    gap = min(abs(x - y) for x in a['ays'] for y in b['ays'])
    gstat, gma, gmb = _grad_check(a, b)
    fam_j = len(a['fams'] & b['fams']) / max(1, len(a['fams'] | b['fams']))
    mgap = _mark_gap(a, b)
    diff_tokens = set(minor['toks']) - set(major['toks'])
    rare = all(tf.get(t, 0) <= 2 for t in diff_tokens) if diff_tokens else True
    sib = False
    if rel in ('typo_first', 'prefix_first', 'initial', 'nickname') and a['toks'][-1] == b['toks'][-1]:
        fa, fb = a['toks'][0], b['toks'][0]
        sib = tf.get(fa, 0) >= 3 and tf.get(fb, 0) >= 3 and rel != 'nickname'
    neg, soft = [], []
    if co_race:
        neg.append(f'same race x{co_race}')
    if gstat == 'conflict':
        neg.append(f'graduation year {gma} vs {gmb}')
    if a['num'] and b['num'] and a['num'] != b['num']:
        neg.append(f"different number tags {a['num']} vs {b['num']}")
    if co_meet and not co_race and rel not in ('trivial', 'concat'):
        soft.append(f'same meet x{co_meet}')
    if gstat == 'conflict_weak':
        soft.append(f'graduation year (weak) {gma} vs {gmb}')
    if span > LONG_SPAN:
        soft.append(f'combined span {span} academic years')
    if gap > 1:
        soft.append(f'gap {gap} years')
    if fam_j == 0:
        soft.append('no shared event family')
    tol = .25 if 'xc' in (a['fams'] & b['fams']) else .15
    if mgap is not None and mgap > tol:
        soft.append(f'marks differ {mgap:.0%}')
    if sib:
        soft.append('sibling risk (both first names common)')
    # The rule (James, 2026-10-21): a runner stays on one team and never
    # races against themself, so two spellings on one team that never share a race are
    # one runner -- unless the results contradict it: graduation years that
    # disagree, a combined span longer than a career, or (track only, where a
    # runner's events show who they are) no event in common or marks far apart.
    # Checked against 11,000 reviewed pairs: 99.4% of the pairs it merges were
    # reviewed as one runner (XC pairs 98-99.7%), and the ones it keeps apart
    # are where reviewers said "different" or could not say.
    # A one-token or initial name ("Smith", "J Smith") is settled by the
    # roster instead (resolve_by_roster).
    track_only = 'xc' not in (a['fams'] | b['fams'])
    keep_apart = [x for x in soft if x.startswith(('graduation year (weak)', 'combined span'))]
    if track_only and fam_j == 0:
        keep_apart.append('track: no event in common')
    if track_only and mgap is not None and mgap > .25:
        keep_apart.append(f'track: marks differ {mgap:.0%}')
    if neg:
        label = 'reject'
    elif rel in ('single', 'initial'):
        label = 'review'      # until the roster settles it
    else:
        label = 'separate' if keep_apart else 'auto'
    return dict(a=major['key'], b=minor['key'], relation=rel, label=label,
                negatives=neg, soft=soft, co_race=co_race, co_meet=co_meet, span=span, gap=gap,
                grad=gstat, mark_gap=None if mgap is None else round(mgap, 3),
                minor_tokens_rare=rare, sibling_risk=sib, n_a=major['n'], n_b=minor['n'],
                last_year=max(a['years'][-1], b['years'][-1]))


def candidate_pairs(ents):
    tf = collections.Counter()
    for e in ents.values():
        for t in set(e['toks']):
            tf[t] += 1
    by_unit = collections.defaultdict(list)
    for e in ents.values():
        if e['g'] in ('Boys', 'Girls'):
            by_unit[(e['unit'], e['g'])].append(e)
    pairs = []
    unit_pairs = []
    for lst in by_unit.values():
        if len(lst) < 2:
            continue
        idx = collections.defaultdict(list)
        for i, e in enumerate(lst):
            for k in blocking_keys(e):
                idx[k].append(i)
        seen = set()
        for _, bucket in sorted(idx.items()):     # (sorted: a set of strings has another order every run)
            for i, j in itertools.combinations(bucket, 2):
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                a, b = lst[i], lst[j]
                if min(abs(x - y) for x in a['ays'] for y in b['ays']) > 3:
                    continue
                r = name_relation(a, b)
                if not r:
                    continue
                ev = evaluate(a, b, r[0], tf)
                ev['detail'] = r[1]
                pairs.append(ev)
                unit_pairs.append(ev)
        resolve_by_roster(lst, unit_pairs)
        for p in unit_pairs:   # a short name the roster can't place stays its own entry
            if p['label'] == 'review':
                p['label'] = 'separate'
        unit_pairs = []
    return pairs


def _short_form(e):
    """('single', surname) for a one-token name, ('initial', (letter,
    surname)) for "J Smith", else None."""
    t = e['toks']
    if len(t) == 1 and len(t[0]) >= 2:
        return ('single', t[0])
    if len(t) == 2 and len(t[0]) == 1 and len(t[1]) >= 2:
        return ('initial', (t[0], t[1]))
    if len(t) == 2 and len(t[1]) == 1 and len(t[0]) >= 2:      # "Smith J"
        return ('initial', (t[1], t[0]))
    return None


def resolve_by_roster(roster, pairs):
    """A surname-only ("Sanborn"), first-name-only ("Hanna") or initial ("J
    Smith") name is the one full-name runner on the roster it can be: same
    surname (and initial) -- or, when no surname fits, same first name --
    on the team in every season the short name raced, never in one race
    with it. Exactly one such runner -> that pair merges; the short name's
    other pairs are settled ('resolved'). Two or more -> it stays its own
    entry. A first-name match whose marks are more than 25% apart (a
    "Taylor" who is someone's surname) is no match."""
    full = [e for e in roster if len(e['toks']) >= 2 and all(len(t) >= 2 for t in e['toks'][:2])
            and '/' not in e['name']]     # ("Robitaille/Hallsworth": two runners)
    by_key = {e['key']: e for e in roster}
    # two spellings of one full name (Zac/Zach Greaton) already join: one candidate
    joined = {frozenset((p['a'], p['b'])) for p in pairs if p['label'] == 'auto'}

    owner = {}

    def one_runner(cs):
        return all(frozenset((x['key'], y['key'])) in joined for x, y in itertools.combinations(cs, 2))
    # a two-word surname printed alone ('St. Amand') is not a first and a last name: of two sisters,
    # Melissa and Jessica St Amand, it is the one on the team those years, or neither
    tails = collections.defaultdict(list)
    for f in full:
        if len(f['toks']) >= 3:
            tails[tuple(f['toks'][1:])].append(f)
    for e in roster:
        fs = [f for f in tails.get(tuple(e['toks']), []) if f is not e] if len(e['toks']) >= 2 else []
        if len(fs) < 2 or one_runner(fs):
            continue
        here = [f for f in fs if set(e['ays']) <= set(f['ays']) and not e['races'] & f['races']]
        off = {f['key'] for f in fs if not (one_runner(here) and f in here)}
        for p in pairs:
            if p['label'] == 'auto' and e['key'] in (p['a'], p['b']) and (p['b'] if p['a'] == e['key'] else p['a']) in off:
                p['label'] = 'resolved'
    for e in roster:
        sf = _short_form(e)
        if not sf or any(len(m) > 1 for r, m in e['race_marks'].items() if r.split('|')[2] == 'XC'):
            continue   # one short name at two times in an XC race: two runners
        kind, v = sf

        def fits(f, ok, near=False):
            if not ok or e['races'] & f['races']:
                return False
            # (a 'Lessard' racing after Lauren Lessard's class graduated is her sister)
            if f['grads'] and max(e['ays']) > f['grads'].most_common(1)[0][0]:
                return False
            if not near:
                return set(e['ays']) <= set(f['ays'])
            # (a high school's 'Clark' of spring 2004 is not Kira Clark, a freshman the next winter)
            if f['grads'] and '-hs-' in f['key'].split('|')[0] and min(e['ays']) < f['grads'].most_common(1)[0][0] - 3:
                return False
            # a season away: the runner's full name printed the year before or after
            return (all(min(abs(a - b) for b in f['ays']) <= 1 for a in e['ays'])
                    and (_mark_gap(e, f) or 0) <= .2)

        def find(near):
            if kind == 'single':
                cands = [f for f in full if fits(f, f['toks'][-1] == v, near)]
                if not cands:
                    cands = [f for f in full if fits(f, f['toks'][0] == v, near)]
                    if len(cands) == 1 and (_mark_gap(e, cands[0]) or 0) > .25:
                        cands = []
                return cands
            cands = [f for f in full if fits(f, f['toks'][-1] == v[1] and f['toks'][0][0] == v[0], near)]
            return cands

        def one_initial():
            """No sheet prints a first name: 'Roberts' is the 'E Roberts' of that school year when E is the
            only Roberts on the team that year and the years beside it, they share an event at like
            marks, and no meet lists both."""
            kin = [f for f in roster if f is not e and v in f['toks'] and len(f['toks']) >= 2
                   and min(abs(a - b) for a in e['ays'] for b in f['ays']) <= 1]
            forms = [_short_form(f) for f in kin]
            if not kin or any(not x or x[0] != 'initial' or x[1][1] != v for x in forms) or len({x[1][0] for x in forms}) != 1 \
                    or any(e['meets'] & f['meets'] for f in kin):
                return []
            near = [(f, _mark_gap(e, f)) for f in kin if f['ays'] == e['ays'] and f['fams'] & e['fams']]
            near = [(f, g) for f, g in near if g is not None and g <= .15]
            return [min(near, key=lambda x: (x[1], x[0]['key']))[0]] if near else []
        cands = find(False) or find(True) or (one_initial() if kind == 'single' else [])
        if len(cands) > 1 and one_runner(cands):
            cands = [max(cands, key=lambda f: f['n'])]
        mine = [p for p in pairs if e['key'] in (p['a'], p['b']) and p['label'] == 'review']
        if len(cands) != 1:
            continue
        f = cands[0]
        owner[e['key']] = f['key']
        for p in mine:
            other = p['b'] if p['a'] == e['key'] else p['a']
            if other == f['key']:
                p['label'] = 'auto'
                p['detail'] = (p.get('detail') or '') + f"; roster context: the only {f['name']} on the team those seasons"
            else:
                p['label'] = 'resolved'
    # (two seasons of one short name that belong to two runners -- 'Lessard' 2008 is Lauren, 2010
    # her sister Renee -- are not one runner by their spelling)
    for p in pairs:
        if p['label'] == 'auto' and owner.get(p['a'], p['a']) != owner.get(p['b'], p['b']) \
                and p['a'] in owner and p['b'] in owner:
            p['label'] = 'resolved'
    # (nor are a placed short name and a season of it after that runner's class graduated:
    # 'Johnston' 2010 is Sarah, class of 2011; 'Johnston' 2012 is someone else)
    for p in pairs:
        if p['label'] != 'auto':
            continue
        for x, y in ((p['a'], p['b']), (p['b'], p['a'])):
            f = by_key.get(owner.get(x))
            if f and y in by_key and _short_form(by_key[y]) and f['grads'] \
                    and max(by_key[y]['ays']) > f['grads'].most_common(1)[0][0]:
                p['label'] = 'resolved'
            # (nor one before that runner's freshman year: 'Smith' 2003 is not Nicole, class of 2011;
            # an eighth grader printed in full on the team that year stays)
            if f and y in by_key and _short_form(by_key[y]) and f['grads'] and '-hs-' in f['key'].split('|')[0] \
                    and min(by_key[y]['ays']) < f['grads'].most_common(1)[0][0] - 3 \
                    and not set(by_key[y]['ays']) <= set(f['ays']):
                p['label'] = 'resolved'


# ---------------------------------------------------------------------------
# Decisions and clustering
# ---------------------------------------------------------------------------

def pair_key(a, b):
    return '||'.join(sorted((a, b)))


def _fold_key(k):
    """A decision's 'unit|sex|Name', 'unit|sex|NAME #2016 Outdoor' or '... @2021' as entity_key writes it."""
    unit, gender, name = k.split('|', 2)
    m = re.match(r'(.*?)( [#@].*)?$', name, re.S)
    return entity_key(unit, gender, m.group(1)) + (m.group(2) or '')


def fold_decisions(pairs):
    """Reviewed pairs without regard to letter case. Rulings on two printings of one pair that disagree:
    'different' beats 'same' beats 'unsure', then the later one."""
    rank = {'different': 2, 'same': 1}
    out = {}
    for pk, d in sorted(pairs.items()):
        ks = [_fold_key(k) for k in pk.split('||')]
        if len(ks) != 2 or ks[0] == ks[1]:
            continue
        k, old = pair_key(*ks), out.get(pair_key(*ks))
        if old is None or (rank.get(d.get('decision'), 0), d.get('date') or '') >= (rank.get(old.get('decision'), 0), old.get('date') or ''):
            out[k] = d
    return out


def load_decisions(part='pairs'):
    try:
        with open(DECISIONS_PATH, encoding='utf-8') as f:
            got = json.load(f).get(part, {})
    except (OSError, ValueError):
        return {}
    return fold_decisions(got) if part == 'pairs' else got


def settle_class(cid, grads, es, decisions):
    """(class years, issue) for one runner. Printed grades that name one class
    year settle it, and so do grades where one meet alone disagrees (a sheet
    misprint: the rest outvote it). Four different high-school years settle it
    too, with or without printed grades: the last is senior year. Anything else
    -- grades that disagree, a class year that puts a season outside grades
    3-12 (over 8 at a middle school) -- is an issue for a reviewer
    (`class-import`). A reviewed runner keeps the reviewer's class years (two
    when two runners share the profile) while the printed grades are those
    reviewed or the most-printed year is among them; an 'unsure' holds until
    the printed grades change."""
    hs = set().union(*[e['ays'] for e in es if e['unit'].startswith(('me-hs-', 'coop-'))])
    four = max(hs) if len(hs) == 4 and max(hs) - min(hs) == 3 else None
    if not grads:
        return ([four], None) if four else (None, None)
    top = grads.most_common(1)[0][0]
    dec = decisions.get(cid) or {}
    votes = {str(y): n for y, n in grads.items()}
    if dec.get('decision') == 'class' and (top in dec.get('class_of', []) or dec.get('votes') == votes):
        return sorted(dec['class_of']), None
    if dec.get('decision') == 'unsure' and dec.get('votes') == votes:
        return None, None
    year = top if len(grads) == 1 else None
    if year is None and four in grads:
        year = four
    if year is None:
        meets = collections.defaultdict(set)
        for e in es:
            for y, ms in e.get('grad_meets', {}).items():
                meets[y] |= ms
        best = max(meets, key=lambda y: len(meets[y]), default=None)
        others = set().union(*[ms for y, ms in meets.items() if y != best])
        if best is not None and len(meets[best]) >= 2 and len(others - meets[best]) == 1:
            year = best
    if year is None:
        return None, 'grades disagree'
    for e in es:
        for ay in e['ays']:
            if not grade_fits(e['unit'], 12 - (year - ay)):
                return None, 'grade out of range'
    return [year], None


def outdated(decided, pairs, ents):
    """'different' rulings that later 'same' rulings contradict: 'Sullivan' 2010 was no Connan Sullivan until
    Connan was found to be Conor, and that 'Sullivan' Conor. Both steps from one name to the other must be newer
    than the ruling. For a ruling on a short name one of them may instead be two full names the rule joins by
    itself (Rob and Robert Smith)."""
    same = collections.defaultdict(dict)
    for a, b, dec, day in decided:
        if dec == 'same':
            same[a][b] = same[b][a] = max(day, same[a].get(b, ''))
    auto = collections.defaultdict(set)
    for p in pairs:
        if p['label'] == 'auto' and not _short_form(ents[p['a']]) and not _short_form(ents[p['b']]):
            auto[p['a']].add(p['b'])
            auto[p['b']].add(p['a'])
    out = set()
    for a, b, dec, day in decided:
        if dec != 'different':
            continue
        new = [{x for x, d in same[k].items() if d > day} for k in (a, b)]
        # (or the pair itself ruled again: 'Josh Jones' from 2011 is Joshua, the one before is not)
        if same[a].get(b, '') > day or new[0] & new[1] or ((_short_form(ents[a]) or _short_form(ents[b]))
                               and (new[0] & auto[b] or new[1] & auto[a])):
            out.add(pair_key(a, b))
    return out


def cluster(ents, pairs, decisions):
    """Union-find over auto pairs and reviewed 'same' decisions. A union is
    refused when it would put two entities that ran the same race, or that a
    reviewer decided are different, into one runner."""
    parent = {k: k for k in ents}
    members = {k: {k} for k in ents}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    different = collections.defaultdict(set)
    # a decision on a short name made before it was split by season applies
    # to each of its seasons
    seasons_of = collections.defaultdict(list)
    parts_of = collections.defaultdict(list)     # a name several people had, years apart
    for k in ents:
        if ' #' in k:
            seasons_of[k.split(' #', 1)[0]].append(k)
        elif ' @' in k:
            parts_of[k.split(' @', 1)[0]].append(k)

    def expand(k):
        return ([k] if k in ents else seasons_of.get(k, [])) + parts_of.get(k, [])

    decided = []
    for pk, d in decisions.items():
        a0, b0 = pk.split('||')
        for a in expand(a0):
            for b in expand(b0):
                dec = d.get('decision')
                if dec == 'same' and (a != a0 or b != b0):
                    # (a season of the short name joins the runner only when
                    # that runner was on the team that season)
                    sa, sb = set(ents[a]['ays']), set(ents[b]['ays'])
                    if ' @' in a + b:
                        if min(abs(x - y) for x in sa for y in sb) > 1:
                            continue
                    elif not (sa <= sb or sb <= sa):
                        continue
                decided.append((a, b, dec, d.get('date') or ''))
    stale = outdated(decided, pairs, ents)
    for a, b, dec, _ in decided:
        if dec == 'different' and pair_key(a, b) not in stale:
            different[a].add(b)
            different[b].add(a)
    for k0, ks in parts_of.items():
        for a, b in itertools.combinations(ks + [k0] * (k0 in ents), 2):
            different[a].add(b)
            different[b].add(a)

    refused = []

    def union(a, b, why):
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        ma, mb = members[ra], members[rb]
        for x in ma:
            if different[x] & mb:
                refused.append((a, b, why, 'reviewed as different'))
                return
        ra_races = set().union(*(ents[x]['races'] for x in ma))
        # (one store id under one name in two cases, 'NIck Marcelino' and
        # 'Nick Marcelino', is one runner even when a race lists him twice)
        same_name = why == 'store id' and ents[a]['toks'] == ents[b]['toks']
        if not same_name and any(ra_races & ents[y]['races'] for y in mb):
            refused.append((a, b, why, 'same race'))
            return
        if why != 'store id' and _too_long([ents[x] for x in ma | mb]):
            refused.append((a, b, why, 'more years than one person has'))
            return
        if why != 'store id' and any(_side_by_side(ents[x], ents[y]) for x in ma for y in mb
                                     if why != 'reviewed' or {x, y} != {a, b}):
            # (Marie and Melanie Delcourt of Windham, joined through misprints in between)
            refused.append((a, b, why, 'two names side by side in the same meets'))
            return
        if why in ('auto', 'roster', 'short') and any(_short_form(ents[x]) and _two_in_one_race(ents[x]) for x in ma | mb):
            # ('Swiatek' 19:27 and 'Swiatek' 23:25 for York in one race: two girls, one of them no Michaela)
            refused.append((a, b, why, 'two runners in one race'))
            return
        if why in ('roster', 'short'):
            # ... nor outlives the runner's class: 'Johnston' 2012 is not Sarah Johnston, class of 2011
            for m, n in ((ma, mb), (mb, ma)):
                grads = sum((ents[x]['grads'] for x in m), collections.Counter())
                late = max((max(ents[y]['ays']) for y in n if _short_form(ents[y])), default=0)
                if grads and late > grads.most_common(1)[0][0]:
                    refused.append((a, b, why, 'after graduation'))
                    return
            # a short name placed by the roster never bridges two full-name
            # runners (a "Zuke" placed with Wyatt while another season is Joe's)
            fa = [ents[x] for x in ma if not _short_form(ents[x]) and len(ents[x]['toks']) >= 2]
            fb = [ents[y] for y in mb if not _short_form(ents[y]) and len(ents[y]['toks']) >= 2]
            if any(not name_relation(x, y) for x in fa for y in fb):
                refused.append((a, b, why, 'two full names'))
                return
        if len(ma) < len(mb):
            ra, rb = rb, ra
        parent[rb] = ra
        members[ra] |= members.pop(rb)

    # One store id is one runner (see below). A name in two cases ('M Delcourt', 'm delcourt') is joined
    # first, so its two halves go to one runner instead of bridging two (Marie and Melanie).
    by_sid = collections.defaultdict(list)
    for k, e in ents.items():
        for sid in e['members']:
            by_sid[sid].append(k)
    for ks in by_sid.values():
        for k in ks[1:]:
            if ents[ks[0]]['toks'] == ents[k]['toks'] and ents[ks[0]]['g'] == ents[k]['g']:
                union(ks[0], k, 'store id')

    # (newest first: where two cannot both hold, 'Griffin' 2006 as Travis and as Sean, the later one does)
    for a, b, dec, _ in sorted(decided, key=lambda d: d[3], reverse=True):
        if dec == 'same':
            union(a, b, 'reviewed')
    auto = [p for p in pairs if p['label'] == 'auto'
            and decisions.get(pair_key(p['a'], p['b']), {}).get('decision') not in ('same', 'different')]
    # (roster placements after the full names, so they meet the runners the names already made;
    # then one short name's seasons, nearest first, so a season joins the runner its neighbors are)
    def stage(p):
        if 'roster context' in (p.get('detail') or ''):
            return (1, 0)
        a, b = ents[p['a']], ents[p['b']]
        if _short_form(a) and _short_form(b):
            return (2, min(abs(x - y) for x in a['ays'] for y in b['ays']))
        return (0, 0)

    # (between equals the nearer marks: 'Mitchell' 2011 at 12.6 is the sprinter, not her sister the
    # distance runner; then by name, so every build gives the same runners)
    def order(p):
        return stage(p) + (1 if p['mark_gap'] is None else p['mark_gap'], p['a'], p['b'])

    for p in sorted(auto, key=order):
        union(p['a'], p['b'], ('auto', 'roster', 'short')[stage(p)[0]])
    # One store id is one runner: the site resolves a profile by it, so a
    # name filed under both genders (a race the parser read as the wrong
    # sex, a Mixed list) must not become two runners with one id. The
    # conflict is reported by build() for QAQC.
    for ks in by_sid.values():
        for k in ks[1:]:
            union(ks[0], k, 'store id')
    groups = collections.defaultdict(list)
    for k in ents:
        groups[find(k)].append(k)
    return list(groups.values()), refused


# ---------------------------------------------------------------------------
# One name, two people years apart
# ---------------------------------------------------------------------------

def _years(es):
    return sorted({a for e in es for a in e['ays']})


def _too_long(es):
    """More school years on one team than one person can have. Rows of a middle-schooler filed under
    the high school, or a high-schooler's under the middle school, stretch a career (Luke Staires of
    Fryeburg: grade 5 in 2018, grade 12 in 2025), so the limit is grade 5 to 12, or 4 to 12 with a
    middle school in it when the printed grades name a class those years fit."""
    ays = _years(es)
    if not ays:
        return False
    n = ays[-1] - ays[0] + 1
    if n == 9 and any(e['unit'].startswith('me-ms-') for e in es):
        # (Rose O'Brien: Lincolnville's first meet in grade 4, a senior at Camden Hills)
        return not (es[0]['unit'].startswith('me-ms-') or _clear_class(es, ays[0], ays[-1]) == ays[-1])
    return n > 8


def _class_votes(es, lo, hi):
    """Printed class years over the school years lo..hi: {class year: meets}."""
    c = collections.Counter()
    for e in es:
        for y, by_ay in e['grad_ays'].items():
            c[y] += sum(n for ay, n in by_ay.items() if lo <= ay <= hi)
    return +c


def _clear_class(es, lo, hi):
    """The class year the grades printed over lo..hi clearly name (two or more, three in four agreeing)."""
    votes = _class_votes(es, lo, hi)
    if sum(votes.values()) < 2:
        return None
    year, n = votes.most_common(1)[0]
    return year if n >= .75 * sum(votes.values()) else None


def _side(es, ys, cut):
    """What the printed grades say of the years before and from `cut`: True, two people (classes three or
    more years apart, or one side's class puts every year of the other below grade 5 at a high school,
    3 at a middle school, or past grade 14); False, one person (the same class, a year's slip allowed); None, nothing."""
    left, right = [y for y in ys if y < cut], [y for y in ys if y >= cut]
    a, b = _clear_class(es, left[0], left[-1]), _clear_class(es, right[0], right[-1])
    if a and b:
        return True if abs(a - b) >= 3 else False if abs(a - b) <= 1 else None
    # (across two or more empty years, no grade printed before them, 6 at a high school: Hermon's Emily Bell put the shot in the winter
    # of 2003; the one of 2006-07 was in grade 5 then)
    young = 3 if es[0]['unit'].startswith('me-ms-') else 6 if '-hs-' in es[0]['unit'] and right[0] - left[-1] > 2 \
        and not _class_votes(es, left[0], left[-1]) else 5
    for year, other in ((a, right), (b, left)):
        if year and not any(young <= 12 - (year - y) <= 14 for y in other):
            return True
    la, lb = _class_votes(es, left[0], left[-1]), _class_votes(es, right[0], right[-1])
    if la and lb and abs(la.most_common(1)[0][0] - lb.most_common(1)[0][0]) <= 1:
        return False
    return None


def _odd(es):
    """Years no usual career has at this school: over 7 (6 at a middle school), or past the class
    the grades name. Often rows filed under the wrong level or year: listed for a look."""
    ays = _years(es)
    if not ays:
        return False
    ms = es[0]['unit'].startswith('me-ms-')
    year = _clear_class(es, ays[0], ays[-1])
    return ays[-1] - ays[0] + 1 > (6 if ms else 7) or bool(year and 12 - (year - ays[-1]) > (9 if ms else 13))


def namesake_cuts(es):
    """(school years where another person of the name starts, an odd career left?) for one runner's
    entries. Cut only on proof: more years than one person can have, at the longest empty stretch, or
    printed grades of two people on the two sides of empty years."""
    cuts, odd = [], False

    def walk(ys):
        nonlocal odd
        part = [dict(e, ays={a for a in e['ays'] if ys[0] <= a <= ys[-1]},
                     grad_ays={y: {a: n for a, n in c.items() if ys[0] <= a <= ys[-1]}
                               for y, c in e['grad_ays'].items()}) for e in es]
        long = _too_long(part)
        spots = [(b, b - a - 1, _side(es, ys, b)) for a, b in zip(ys, ys[1:])]
        spots = [x for x in spots if x[2] is not False and (x[2] and (x[1] or long) or long and x[1])]
        if not spots:
            odd = odd or _odd(part)
            return
        # (the longest gap; between equals the one that leaves the shorter careers)
        cut = max(spots, key=lambda x: (x[1], bool(x[2]), -max(x[0] - ys[0], ys[-1] - x[0])))[0]
        cuts.append(cut)
        walk([y for y in ys if y < cut])
        walk([y for y in ys if y >= cut])
    ays = _years(es)
    if ays:
        walk(ays)
    return sorted(cuts), odd


def find_namesakes(groups, ents, reviewed=None):
    """({store id: [cut years]}, runners whose years no cut explains). `reviewed`: {store id: dict(years=[...])},
    school years where a reviewer found another person of the name to start."""
    table, unexplained = {}, []
    for keys in groups:
        es = [ents[k] for k in keys]
        cuts, stuck = namesake_cuts(es)
        if stuck:
            unexplained.append(max(es, key=lambda e: e['n'])['key'])
        if not cuts:
            continue
        ays_of = collections.defaultdict(set)
        for e in es:
            if not _short_form(e):          # (a short name has an id per season already)
                for sid, ays in e['sid_ays'].items():
                    ays_of[sid] |= ays
        for sid, ays in ays_of.items():
            mine = [c for c in cuts if min(ays) < c <= max(ays)]
            if mine:
                table[sid] = mine
    for sid, d in (reviewed or {}).items():
        table[sid] = sorted({*table.get(sid, []), *d['years']})
    # the school's other teams too: Gardiner's Jordan Brown of 2024 is the one on its shared indoor team of 2026,
    # not the one of 2010 whose id has no cut there
    first = dict(table)
    for e in ents.values():
        cuts = {c for sid in e['sid_ays'] for c in first.get(sid, ())}
        if cuts and not _short_form(e):
            for sid, ays in e['sid_ays'].items():
                mine = {c for c in cuts if c <= max(ays)}
                if mine:
                    table[sid] = sorted({*table.get(sid, []), *mine})
    return table, sorted(unexplained)


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

FEEDER_MIN = 5      # different runners who make a school-to-school move before it counts as a route
FEEDER_SHARE = 0.5  # ... or at least half (and 2+) of the runners who leave a small school take it
CHAIN_GAP = 4       # academic years a career may pause between schools (middle-school seasons are often missing)
CHAIN_SPAN = 8      # grades 5-12
SAME_TEAM_MIN = 3   # runners on both schools' lists one season before two schools are one team printed two ways
SAME_TEAM_SHARE = 0.6
CO_FEEDERS = True    # two middle schools that feed one high school are one route
GRAD_CHECK = True    # parts whose printed grades put them in different classes stay apart

# a first name and the formal name it is short for, by sex: 'Charlie Bach' at Surry is 'Charles Bach'
# at GSA. Only names short for one formal name (not 'Max', 'Nate', 'Izzy').
NICKNAMES = {
    'Boys': {'charlie': 'charles', 'chuck': 'charles', 'will': 'william', 'willie': 'william', 'billy': 'william',
             'bill': 'william', 'bob': 'robert', 'bobby': 'robert', 'rob': 'robert', 'robbie': 'robert',
             'mike': 'michael', 'mikey': 'michael', 'matt': 'matthew', 'nick': 'nicholas', 'ben': 'benjamin',
             'benny': 'benjamin', 'sam': 'samuel', 'sammy': 'samuel', 'jake': 'jacob', 'alex': 'alexander',
             'andy': 'andrew', 'drew': 'andrew', 'tom': 'thomas', 'tommy': 'thomas', 'joe': 'joseph',
             'joey': 'joseph', 'dan': 'daniel', 'danny': 'daniel', 'dave': 'david', 'jim': 'james',
             'jimmy': 'james', 'jon': 'jonathan', 'zach': 'zachary', 'zack': 'zachary', 'josh': 'joshua',
             'chris': 'christopher', 'tony': 'anthony', 'eddie': 'edward', 'greg': 'gregory', 'jeff': 'jeffrey',
             'teddy': 'theodore', 'theo': 'theodore', 'pete': 'peter', 'steve': 'steven', 'tim': 'timothy',
             'timmy': 'timothy', 'ken': 'kenneth', 'kenny': 'kenneth', 'rick': 'richard', 'ricky': 'richard',
             'pat': 'patrick', 'ron': 'ronald', 'larry': 'lawrence', 'gus': 'august'},
    'Girls': {'abby': 'abigail', 'abbie': 'abigail', 'liz': 'elizabeth', 'lizzie': 'elizabeth',
              'lizzy': 'elizabeth', 'beth': 'elizabeth', 'sam': 'samantha', 'sammy': 'samantha',
              'alex': 'alexandra', 'charlie': 'charlotte', 'jenny': 'jennifer', 'jen': 'jennifer',
              'becca': 'rebecca', 'becky': 'rebecca', 'mandy': 'amanda', 'josie': 'josephine', 'tori': 'victoria',
              'nikki': 'nicole', 'steph': 'stephanie', 'cassie': 'cassandra', 'maggie': 'margaret',
              'peggy': 'margaret', 'liv': 'olivia', 'livvy': 'olivia', 'jess': 'jessica', 'jessie': 'jessica',
              'kim': 'kimberly', 'chrissy': 'christina', 'debbie': 'deborah', 'sue': 'susan', 'susie': 'susan'},
}


def formal_name(name, gender):
    """'charlie bach' -> 'charles bach' (Boys); a name with no listed nickname comes back as it is."""
    first, _, rest = name.partition(' ')
    f = NICKNAMES.get(gender, {}).get(first)
    return f'{f} {rest}' if f and rest else name


def link_across_schools(groups, ents, debug=None, first=None):
    """One runner at several schools: the same full name and sex at a middle school and then a high
    school (Bay School -> George Stevens Academy), or a transfer, joins into one runner when
      - the careers follow one another: each starts the year after the last ends or later, at most CHAIN_GAP
        years later, middle school before high school, CHAIN_SPAN years in all (one school year shared
        only by one sport at each school: Bay School XC in the fall, Blue Hill track in the spring);
      - every runner of that name and sex in the state is part of the one chain (two Emma Smiths
        racing at once are two girls), and no two parts ran one race;
      - each move is within a town, or along a route FEEDER_MIN different runners take (the data's own
        feeders: Reeds Brook -> Hampden, Cohen -> Bangor, Bay School -> GSA).
    first: the debug of an earlier pass. Then only runners at several high schools (a transfer a
    reviewer or transfers.py joined) are linked to their middle schools, on that pass's routes.
    Returns the merged groups and how many groups were joined."""
    from backend import school_catalog as sc
    schools = sc._load()[0]['schools']

    def level(u):
        # (a youth club that is a town's middle-school XC team: Sandy River TC, then Mt. Blue)
        if schools.get(u, {}).get('youth_ms'):
            return 0
        return 0 if u.startswith('me-ms-') else 1 if u.startswith('me-hs-') else None

    info, linked = [], set()
    for keys in groups:
        es = [ents[k] for k in keys]
        # (on the second pass a transfer, Ellsworth and one spring at GSA, is one part of the chain, at
        # the school of most rows)
        by_unit = collections.Counter()
        for e in es:
            by_unit[e['unit']] += e['n']
        # (a team the runner's school shares with another is that school)
        by_unit = collections.Counter({u: n for u, n in by_unit.items() if not u.startswith('coop-')}) or by_unit
        if len(by_unit) != 1 and (first is None or len({level(u) for u in by_unit}) != 1):
            linked |= {(' '.join(e['toks']), e['g']) for e in es}
            info.append(None)
            continue
        unit = min(by_unit, key=lambda u: (-by_unit[u], u))
        names = collections.Counter()
        for e in es:
            t = e['toks']
            if len(t) >= 2 and all(len(x) >= 2 for x in t) and not _short_form(e):
                names[' '.join(t)] += e['n']
        sports = collections.defaultdict(set)
        for e in es:
            for ay, sp in e['ay_sports']:
                sports[ay].add(sp)
        ays = sorted({a for e in es for a in e['ays']})
        gs = {e['g'] for e in es} - {None, '?', 'Mixed'}
        if not names or level(unit) is None or len(gs) != 1 or not ays:
            info.append(None)
            continue
        info.append(dict(name=names.most_common(1)[0][0], names=set(names), g=gs.pop(), unit=unit, units=sorted(by_unit),
                         lo=ays[0], hi=ays[-1], sports=sports, races=set().union(*(e['races'] for e in es)),
                         grads=sum((e['grads'] for e in es), collections.Counter())))
    # (every spelling a runner has: 'Ariana' at Blue Hill, 'Arianna' at Bay School and GSA)
    # (and the formal name of a nickname: 'Charlie Bach' at Surry, 'Charles Bach' at GSA)
    by_name = collections.defaultdict(set)
    for i, x in enumerate(info):
        if x:
            for n in x['names']:
                by_name[(n, x['g'])].add(i)
                if formal_name(n, x['g']) != n:
                    by_name[(formal_name(n, x['g']), x['g'])].add(i)
    # one team printed under two school names a season: most of the smaller list on both
    # (Brooksville and 'Penbrook' in the fall of 2022, 11 of Brooksville's 12)
    roster = collections.defaultdict(set)
    for x in info:
        if x:
            for ay, sps in x['sports'].items():
                for sp in sps:
                    roster[(x['unit'], ay, sp)].add(x['name'])

    def same_team(u, v, ay, sp):
        a, b = roster.get((u, ay, sp), set()), roster.get((v, ay, sp), set())
        both = len(a & b)
        return both >= SAME_TEAM_MIN and both >= SAME_TEAM_SHARE * min(len(a), len(b))
    one_team = set()       # school pairs seen as one team in some season

    def chain(ix):
        # (two careers starting one year: the one that also ends that year comes first -- Woodland
        # XC in the fall of 2021, then Union 122 from the spring; a tie left to group order joined
        # or split Riggs Peterson from one build to the next)
        ix = sorted(ix, key=lambda i: (info[i]['lo'], level(info[i]['unit']), info[i]['hi'], info[i]['unit']))
        if len({info[i]['unit'] for i in ix}) < 2:
            return None
        for a, b in zip(ix, ix[1:]):
            A, B = info[a], info[b]
            # one school year at both is one sport at each (Bay School XC in the fall, Blue Hill
            # track in the spring), never the same sport at two schools
            shared = set(A['sports']) & set(B['sports'])
            # (the same sport at both in one year is one team printed two ways, or two runners)
            clash = {(y, sp) for y in shared for sp in A['sports'][y] & B['sports'][y]}
            if clash and all(same_team(A['unit'], B['unit'], y, sp) for y, sp in clash):
                one_team.add((A['unit'], B['unit']))
            elif clash or len(shared) > 1:
                return None
            # (a gap of more than two years only from middle school to high school, where middle-school
            # seasons are often missing: Brooksville XC 2019-20, then GSA from 2024)
            gap = CHAIN_GAP if (level(A['unit']), level(B['unit'])) == (0, 1) else min(CHAIN_GAP, 2)
            if B['lo'] < A['hi'] or B['lo'] - A['hi'] > gap or level(B['unit']) < level(A['unit']):
                return None
            # printed grades that put the two in different classes are two runners
            if GRAD_CHECK and _grad_check(A, B)[0] == 'conflict':
                return None
        if info[ix[-1]]['hi'] - info[ix[0]]['lo'] > CHAIN_SPAN:
            return None
        if any(info[a]['races'] & info[b]['races'] for a, b in itertools.combinations(ix, 2)):
            return None
        return ix
    def chain_or_without_club(ix):
        # (a youth club's seasons that overlap the school career -- Maeve Hickey at Sandy River TC
        # through 2015, Mt. Blue MS in 2014 -- leave the school chain to stand on its own)
        c = chain(ix)
        if c is None:
            rest = {i for i in ix if not (schools.get(info[i]['unit']) or {}).get('youth_ms')}
            if rest != set(ix):
                c = chain(rest)
        return c
    chains = list({tuple(c) for c in (chain_or_without_club(ix) for ix in by_name.values()) if c})
    # (a runner in two chains, by two spellings that met different runners: neither chain is trusted)
    seen = collections.Counter(i for c in chains for i in c)
    chains = [c for c in chains if all(seen[i] == 1 for i in c)]
    if first is not None:
        # (a runner of the name the first pass already placed at two schools: nothing more is guessed)
        chains = [c for c in chains if any(len(info[i]['units']) > 1 for i in c)
                  and not any((n, info[i]['g']) in linked for i in c for n in info[i]['names'])]
        one_team |= first['one_team']
    routes = collections.defaultdict(set)
    for (u, v), who in (first or {}).get('routes', {}).items():
        routes[(u, v)] |= who
    for c in chains if first is None else ():
        for a, b in zip(c, c[1:]):
            if info[a]['unit'] != info[b]['unit']:
                routes[(info[a]['unit'], info[b]['unit'])].add(info[a]['name'])
    if first is None:
        # (a runner a ruling already placed at both schools took the route too)
        for keys in groups:
            units = sorted({ents[k]['unit'] for k in keys})
            for u, v in itertools.permutations(units, 2):
                if u.startswith('me-ms-') and v.startswith('me-hs-'):
                    routes[(u, v)].add(max((' '.join(ents[k]['toks']) for k in keys), key=len))

    def town(u):
        return (schools.get(u) or {}).get('town')
    leavers = collections.defaultdict(set)      # runners who move on from a school, anywhere
    for (u, v), who in routes.items():
        # (not to the same team under its other name: Brooksville's runners also listed as Penbrook)
        if (u, v) not in one_team and (v, u) not in one_team:
            leavers[u] |= who

    def route(u, v):
        # a route FEEDER_MIN runners take, or most of a small school's leavers: 2 of Sedgwick's 2 go to GSA
        n = len(routes[(u, v)])
        return n >= FEEDER_MIN or (n >= 2 and n >= FEEDER_SHARE * len(leavers[u]))
    # a middle school's main high school: where most of its runners go (not a private school that
    # draws from everywhere: Bonny Eagle and Scarborough both send runners to Cheverus)
    feeds = {}
    for (u, v) in list(routes):
        if level(u) == 0 and level(v) == 1 and route(u, v) and \
                (u not in feeds or len(routes[(u, v)]) > len(routes[(u, feeds[u])])):
            feeds[u] = v

    def supported(u, v):
        if u == v or (town(u) and town(u) == town(v)) or route(u, v):
            return True
        if (u, v) in one_team or (v, u) in one_team:
            return True
        # two middle schools that feed one high school (Surry and Blue Hill, both to GSA)
        return CO_FEEDERS and level(u) == 0 and level(v) == 0 and u in feeds and feeds.get(v) == feeds[u]
    # (a chain is cut at a move nothing supports, and its supported runs still join: Owen Bean at
    # Hall-Dale MS and then Hall-Dale HS, after an Owen Bean at a South Portland middle school)
    joined = set()
    for c in chains:
        run = [c[0]]
        for a, b in zip(c, c[1:]):
            if any(supported(u, v) for u in info[a]['units'] for v in info[b]['units']):
                run.append(b)
                continue
            if len(run) > 1:
                joined.add(tuple(run))
            run = [b]
        if len(run) > 1:
            joined.add(tuple(run))
    if debug is not None:
        debug.update(info=info, chains=chains, routes=routes, joined=joined, one_team=one_team, feeds={k: {v} for k, v in feeds.items()})
    used = {i for c in joined for i in c}
    out = [g for i, g in enumerate(groups) if i not in used]
    for c in joined:
        out.append([k for i in c for k in groups[i]])
    return out, sum(len(c) - 1 for c in joined)


def link_to_feeder_school(groups, ents, feeds, decisions):
    """Pairs of group indexes: a middle-school page and the one high-school page of that name at the school
    it feeds (or in its town), whoever else in the state has the name: Abbey Morgan, Mt. Ararat MS and then
    Mt. Ararat HS, and another elsewhere. link_across_schools asks that nobody else has it.
    The years must be grades 5-8 and 9-12 of one class, or with no grade printed at most two years apart; two
    printed classes may be one year apart (a misprint, or a roster a year old); and there must be one high-school
    page that fits. Several middle-school pages that fit it are one runner's if they never met in a race: a child
    runs for Conners Emerson and for the island's combined team.
    Of 699 such pairs that print both classes (2027-01-01) 3% are two or more classes apart, nearly all of them
    rare names with a wrong grade; at schools the middle school does not feed it is 15%."""
    from backend import school_catalog as sc
    schools = sc._load()[0]['schools']
    info, by_name = {}, collections.defaultdict(list)
    for i, keys in enumerate(groups):
        es = [ents[k] for k in keys]
        units = {e['unit'] for e in es}
        ms, hs = ({u for u in units if u.startswith(p)} for p in ('me-ms-', 'me-hs-'))
        names = {' '.join(e['toks']) for e in es if len(e['toks']) >= 2 and all(len(t) >= 2 for t in e['toks']) and not _short_form(e)}
        sex, grads = collections.Counter(), collections.Counter()
        for e in es:
            sex[e['g']] += e['n']
            grads.update(e['grads'])
        if not names or not ms and not hs:
            continue
        # (a page a ruling joined over both levels takes the runner's other middle school like a high-school
        # page, by its high-school years: Lucy O'Brien, Lincolnville and the Camden-Rockport team)
        own = [e for e in es if e['unit'] in hs] or es
        top = grads.most_common(1)
        info[i] = dict(ms=ms, hs=hs, names=names, g=sex.most_common(1)[0][0], keys=keys,
                       lo=min(a for e in own for a in e['ays']), hi=max(a for e in own for a in e['ays']),
                       races=set().union(*(e['races'] for e in es)),
                       grad=top[0][0] if top and top[0][1] >= .7 * sum(grads.values()) else None, clear=not top or top[0][1] >= .7 * sum(grads.values()))
        for n in names:
            by_name[(n, info[i]['g'], bool(hs))].append(i)

    def town(u):
        return (schools.get(u) or {}).get('town')

    def near(a, b):
        return any(v in feeds.get(u, ()) or (town(u) and town(u) == town(v)) for u in a['ms'] for v in b['hs'])

    def in_time(a, b):
        return 0 <= b['lo'] - a['hi'] <= CHAIN_GAP and b['hi'] - a['lo'] <= CHAIN_SPAN or b['lo'] < a['hi'] and one_class(a, b)

    def one_class(a, b):
        # (an eighth grader's one meet for the high school, or a freshman's row under the old school:
        # Lucas Demarco of Mt Blue. Two children of one name, class and town would meet in a race)
        return bool(a['clear'] and b['clear'] and a['grad'] and a['grad'] == b['grad'] and a['lo'] < b['hi']
                    and b['hi'] - a['lo'] <= CHAIN_SPAN and not a['races'] & b['races'])

    def fits(a, b):
        if not (a['clear'] and b['clear']) or a['grad'] and b['grad'] and abs(a['grad'] - b['grad']) > 1:
            return False
        if any(decisions.get(pair_key(x, y), {}).get('decision') in ('different', 'unsure') for x in a['keys'] for y in b['keys']):
            return False
        if b['lo'] <= a['hi'] and one_class(a, b):
            return True
        printed = {a['grad'], b['grad']} - {None}
        if printed:
            return any(y - 7 <= a['lo'] and a['hi'] <= y - 4 and y - 3 <= b['lo'] and b['hi'] <= y for y in printed)
        return 1 <= b['lo'] - a['hi'] <= 2

    def of(x, high):
        return sorted({j for n in x['names'] for j in by_name.get((n, x['g'], high), ())})
    joins = []
    for i, a in info.items():
        if a['hs'] or a['g'] not in ('Boys', 'Girls'):
            continue
        at = [j for j in of(a, True) if near(a, info[j]) and in_time(a, info[j]) and fits(a, info[j])]
        if len(at) != 1:
            continue
        b = info[at[0]]
        others = [info[j] for j in of(b, False) if j != i and near(info[j], b) and in_time(info[j], b)]
        if all(fits(x, b) and not x['races'] & a['races'] and abs((x['grad'] or a['grad'] or 0) - (a['grad'] or x['grad'] or 0)) <= 1 for x in others):
            joins.append((i, at[0], sorted(a['names'])[0]))
    return joins


def link_schools(groups, ents, rows, decisions):
    """All changes of school: the moves the data supports; lone changes of high school, by name, class, events
    and marks (transfers.py, which takes no evidence from the routes); teams two schools share, and changes
    to or from those; then the middle schools of all these. Returns groups, runners linked, transfers joined, and two lists for a reviewer."""
    from backend import transfers
    moved, _, _ = transfers.find(groups, ents, rows, decisions, 'me-hs-')
    first = {}
    groups, n = link_across_schools(groups, ents, first)
    at = {k: i for i, ks in enumerate(groups) for k in ks}
    pairs = [(at[o['keys'][0]], at[o['keys'][1]], o) for _, _, o in moved]
    moved = [o for i, j, o in pairs if i != j]
    groups = transfers.merge(groups, [p for p in pairs if p[0] != p[1]])
    groups = transfers.merge(groups, transfers.at_home(groups, ents, rows, decisions))
    pairs, waiting, doubles = transfers.find(groups, ents, rows, decisions)
    moved += [o for _, _, o in pairs]
    groups = transfers.merge(groups, pairs)
    groups, more = link_across_schools(groups, ents, first=first)
    home = link_to_feeder_school(groups, ents, first['feeds'], decisions)
    groups = transfers.merge(groups, home)
    more += len(home)
    at = {k: i for i, ks in enumerate(groups) for k in ks}
    waiting, doubles = ([o for o in L if at[o['keys'][0]] != at[o['keys'][1]]] for L in (waiting, doubles))
    return groups, n + more, moved, waiting, doubles


def home_team(es):
    """The team a runner is listed under: the high school with most rows, else a middle school, else a shared team."""
    def level(e):
        return 2 if e['unit'].startswith('me-hs-') else 0 if e['unit'].startswith('coop-') else 1
    top = max(map(level, es))
    teams = collections.Counter()
    for e in es:
        if level(e) == top:
            teams.update(e['teams'])
    return min(teams, key=lambda t: (-teams[t], t))


def build(rows=None, quiet=False):
    save = rows is None
    say = (lambda *a: None) if quiet else (lambda *a: print(*a, file=sys.stderr))
    rows = rows if rows is not None else load_rows()
    say(f'{len(rows):,} rows')
    decisions = load_decisions()
    class_decisions = load_decisions('class_of')
    # one name years apart is two people: worked out afresh from the plain names on each build
    rows = [r if '--from-' not in r[7] else r[:7] + (r[7].split('--from-')[0],) + r[8:] for r in rows]
    ents, relays = build_entities(rows)
    pairs = candidate_pairs(ents)
    groups, refused = cluster(ents, pairs, decisions)
    table, unexplained = find_namesakes(groups, ents, load_decisions('splits'))
    js.set_namesakes(table, save)
    if table:
        rows = [r if r[7] not in table else r[:7] + (js.split_id(r[7], r[5]),) + r[8:] for r in rows]
        ents, relays = build_entities(rows)
        pairs = candidate_pairs(ents)
        groups, refused = cluster(ents, pairs, decisions)
    say(f'{len(table):,} names of two or more people years apart; {len(unexplained):,} careers of odd years')
    labels = collections.Counter(p['label'] for p in pairs)
    say(f'{len(ents):,} name entities, {len(relays):,} relay teams, {len(pairs):,} candidate pairs: {dict(labels)}')
    groups, n_linked, moved, waiting, doubles = link_schools(groups, ents, rows, decisions)
    say(f'{len(moved):,} more joined over a lone change of high school')
    say(f'{n_linked:,} runners joined across schools (middle school to high school, transfers)')
    say(f'changes of school waiting for a ruling: {len(waiting):,}; one name at two schools in one season: {len(doubles):,}')
    # (how often each word leads a name rather than ends one: 'Ryan', 'Mitchell' are often first names but
    # mostly surnames, so 'Sylvia Ryan' and 'Dulcie Mitchell' are in First Last order)
    firsts = collections.Counter(e['toks'][0] for e in ents.values() if len(e['toks']) >= 2)
    lasts = collections.Counter(e['toks'][-1] for e in ents.values() if len(e['toks']) >= 2)
    first_freq = {t: (firsts[t] / (firsts[t] + lasts[t]), firsts[t] + lasts[t]) for t in set(firsts) | set(lasts)}

    athletes = []
    member_of = {}
    gender_conflicts = []
    for keys in groups:
        es = [ents[k] for k in keys]
        store_ids = collections.Counter()
        names = collections.Counter()
        name_meets = collections.defaultdict(set)
        teams = collections.Counter()
        grads = collections.Counter()
        seasons = collections.Counter()
        for e in es:
            store_ids.update(e['members'])
            names.update(e['names'])
            for nm, ms in e['name_meets'].items():
                name_meets[nm] |= ms
            teams.update(e['teams'])
            grads.update(e['grads'])
            seasons.update(e['seasons'])
        cid = store_ids.most_common(1)[0][0]
        by_g = collections.Counter()
        for e in es:
            by_g[e['g']] += e['n']
        gender = max(by_g, key=lambda g: (g in ('Boys', 'Girls'), by_g[g]))
        if len([g for g in by_g if g in ('Boys', 'Girls')]) > 1:
            gender_conflicts.append(dict(
                id=cid, gender=gender, rows=dict(by_g),
                other=sorted(r for e in es if e['g'] != gender for r in e['races'])[:20]))
        a = dict(id=cid, name=whole_first(display_name(names, first_freq, name_meets)), gender=gender, unit=es[0]['unit'],
                 class_of=grads.most_common(1)[0][0] if grads else None,
                 primary_team=home_team(es), teams=sorted(teams),
                 sports=sorted(seasons), rows=sum(e['n'] for e in es),
                 years=[min(min(e['years']) for e in es), max(max(e['years']) for e in es)])
        class_years, issue = settle_class(cid, grads, es, class_decisions)
        if class_years:
            a['class_years'] = class_years
        if issue:
            a['class_issue'] = issue
            a['class_votes'] = {str(y): n for y, n in grads.items()}
        if len(store_ids) > 1:
            a['members'] = sorted(store_ids)
        if len(names) > 1:
            aka = sorted({tidy(n) for n in names} - {a['name']})
            if aka:
                a['aka'] = aka
            a['entities'] = sorted(keys)
        athletes.append(a)
        for sid in store_ids:
            member_of[sid] = cid
    relay_out, n_legs, n_placed = resolve_relays(relays, groups, ents, athletes, member_of, decisions)
    say(f'{len(relay_out):,} relay teams; relay legs placed {n_placed:,}/{n_legs:,}')

    stats = dict(
        built=date.today().isoformat(), builder_version=BUILDER_VERSION, rows=len(rows),
        entities=len(ents), athletes=len(athletes),
        merged_athletes=sum(1 for a in athletes if 'entities' in a),
        entities_merged=sum(len(a.get('entities', [])) for a in athletes),
        relay_teams=len(relay_out), relay_legs=n_legs, relay_legs_placed=n_placed, pairs=dict(labels), decisions=len(decisions), refused=len(refused),
        gender_conflicts=len(gender_conflicts), namesakes=len(table), long_careers=len(unexplained),
        class_settled=sum(1 for a in athletes if a.get('class_years')),
        class_issues=dict(collections.Counter(a['class_issue'] for a in athletes if a.get('class_issue'))))
    say(json.dumps(stats))
    catalog = dict(stats=stats, athletes=athletes, relays=relay_out, member_of=member_of,
                   transfers=dict(joined=moved, waiting=waiting, doubles=doubles),
                   refused=[dict(a=a, b=b, why=w, reason=r) for a, b, w, r in refused], long_careers=unexplained,
                   gender_conflicts=sorted(gender_conflicts, key=lambda c: -sum(c['rows'].values())))
    _write_gz(CATALOG_PATH, catalog)
    return catalog, ents, pairs


def name_from_legs(athletes, resolved):
    """A runner whose own results print no first name ('A Daigle', 'Daigle') is called what the relays call
    that runner ('Alyssa Daigle'), when they agree on one name."""
    called = collections.defaultdict(collections.Counter)
    for names, legs in resolved:
        for x, c in zip(names, legs):
            toks = clean_name(x)
            if c is not None and len(toks) >= 2 and len(toks[0]) > 1:
                called[c][tidy(x)] += 1
    for a in athletes:
        own = clean_name(a['name'])
        full = called.get(a['id'])
        if not full or not own or (len(own) >= 2 and len(own[0]) > 1):
            continue
        if len({' '.join(clean_name(x)) for x in full}) > 1:
            continue
        name = display_name(full)
        toks = clean_name(name)
        if toks[-1] != own[-1] or (len(own) >= 2 and toks[0][0] != own[0]):
            continue
        a['aka'] = sorted((set(a.get('aka') or ()) | {a['name']}) - {name})
        a['name'] = name


def resolve_relays(relays, groups, ents, athletes, member_of, decisions=None):
    """Relay legs are runners: each printed leg goes to the catalog runner it
    is (match_leg over the team's roster, the same spelling grouping as every
    other event), one relay team is one school, gender and set of RUNNERS
    (so 'Ripley King-Ofsiani' and 'Ripley King-Ofsiany' on otherwise the same
    four are one team), each relay lists its legs and each runner its relays.
    A runner who only ever ran relays becomes a runner too (relay_only, no
    store rows). Returns (relay entries, legs, legs placed)."""
    cid_of = {}
    for keys in groups:
        sids = collections.Counter()
        for k in keys:
            sids.update(ents[k]['members'])
        cid = sids.most_common(1)[0][0]
        for k in keys:
            cid_of[k] = cid
    roster, spell = collections.defaultdict(set), collections.defaultdict(set)
    spell_at = collections.defaultdict(lambda: collections.defaultdict(set))   # unit -> id -> spellings there
    runner_of_sid = {}                                                          # store id -> runner
    for k, e in ents.items():
        c = cid_of.get(k)
        if c is None:
            continue
        for sid in e['members']:
            runner_of_sid[sid] = c
        spell[c].add(' '.join(e['toks']))
        spell_at[e['unit']][c].add(' '.join(e['toks']))
        for ay in e['ays']:
            roster[(e['unit'], e['g'], ay)].add(c)
    # 1. the team's runner that season, or the season before or after: first by the
    # spellings printed for that team (a runner's middle-school 'Sarah' does not make
    # her a second fit for the high school's freshman Sarah), then by any of the runner's
    resolved = {}
    for k, r in relays.items():
        names = relay_leg_names(r['names'].most_common(1)[0][0])
        legs = []
        for x in names:
            for gs in (leg_genders(r['gender']), other_genders(r['gender'])):
                got = set()
                prefer = next((runner_of_sid[s] for s in (js.split_id(js.slugify_athlete(x, t), ay)
                                                          for t in r['teams'] for ay in sorted(r['ays'], reverse=True))
                               if s in runner_of_sid), None)
                for sp in (spell_at[r['unit']], spell):
                    got = {match_leg(x, r['unit'], g, ay, roster, sp, prefer)
                           for g in gs for ay in sorted(r['ays'], reverse=True)}
                    got.discard(None)
                    if got:
                        break
                if got:
                    break
            legs.append(got.pop() if len(got) == 1 else None)
        resolved[k] = (names, legs)
    # 2. the same full spelling on the team within four seasons (a relay in a
    # season the runner ran no individual event)
    near_years = range(-4, 5)
    for k, (names, legs) in resolved.items():
        r = relays[k]
        for i, (x, c) in enumerate(zip(names, legs)):
            toks = clean_name(x)
            if c is not None or len(toks) < 2:
                continue
            key = ' '.join(toks)
            for gs in (leg_genders(r['gender']), other_genders(r['gender'])):
                hit = {a for ay in r['ays'] for d in near_years for g in gs
                       for a in roster.get((r['unit'], g, ay + d), ()) if key in spell.get(a, ())}
                if hit:
                    break
            if len(hit) == 1:
                legs[i] = hit.pop()
    # 2b. a name printed only in relays that a reviewer ruled to be a runner of the team
    # (Margaret Lammert, one relay leg in 2007, is Molly Lammert)
    ruled = collections.defaultdict(set)
    for pk, d in (decisions or {}).items():
        if d.get('decision') == 'same':
            a, b = pk.split('||')
            ruled[a].add(b)
            ruled[b].add(a)
    years_of = collections.defaultdict(set)
    for k, c in cid_of.items():
        years_of[c] |= set(ents[k]['ays'])
    for k, (names, legs) in resolved.items():
        r = relays[k]
        for i, (x, c) in enumerate(zip(names, legs)):
            if c is not None or len(clean_name(x)) < 2:
                continue
            for gs in (leg_genders(r['gender']), other_genders(r['gender'])):
                hit = {cid_of[o] for g in gs for o in ruled.get(entity_key(r['unit'], g, x), ()) if o in cid_of}
                hit = {a for a in hit if any(abs(y - ay) <= 4 for y in years_of[a] for ay in r['ays'])}
                if hit:
                    break
            if len(hit) == 1:
                legs[i] = hit.pop()
    # 3. relay-only runners (never in an individual event): one runner per
    # team, gender and full spelling, spellings one slip apart joined when
    # only one other fits; a surname alone stays unplaced
    only = collections.defaultdict(lambda: dict(names=collections.Counter(), teams=collections.Counter(),
                                                genders=collections.Counter(),
                                                seasons=set(), ays=set()))
    for k, (names, legs) in resolved.items():
        r = relays[k]
        for x, c in zip(names, legs):
            toks = clean_name(x)
            if c is None and len(toks) >= 2 and not is_team_label(x, r['teams'].most_common(1)[0][0]) \
                    and not re.search(r'\bathlete\b|\btrack\b', x, re.I):
                # (keyed without gender: the same name on the team's boys',
                # girls' and coed relays is one runner)
                o = only[(r['unit'], '', ' '.join(toks))]
                o['genders'][r['gender']] += 1
                o['names'][tidy(x)] += 1
                o['teams'].update(r['teams'])
                o['seasons'] |= r['seasons']
                o['ays'] |= r['ays']
    parent = {k: k for k in only}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    by_team = collections.defaultdict(list)
    for k in only:
        by_team[k[:2]].append(k)
    for ks in by_team.values():
        for k in ks:
            near = [j for j in ks if j != k and (leg_near(k[2].split(), j[2].split()) or leg_near(j[2].split(), k[2].split()))
                    and any(abs(a - b) <= 1 for a in only[k]['ays'] for b in only[j]['ays'])]
            if len(near) == 1:
                parent[find(k)] = find(near[0])
    taken = {a['id'] for a in athletes}
    runner_of = {}
    for root in {find(k) for k in only}:
        ks = [k for k in only if find(k) == root]
        names, teams, seasons, ays = collections.Counter(), collections.Counter(), set(), set()
        genders = collections.Counter()
        for k in ks:
            names.update(only[k]['names']); teams.update(only[k]['teams'])
            seasons |= only[k]['seasons']; ays |= only[k]['ays']
            genders.update(only[k]['genders'])
        # (a runner's gender from the boys' or girls' relays; Mixed only when
        # every relay is coed)
        bg = [g for g, _ in genders.most_common() if g in ('Boys', 'Girls')]
        gender = bg[0] if bg else genders.most_common(1)[0][0]
        name, team = display_name(names), teams.most_common(1)[0][0]
        rid = js.slugify_athlete(name, team)
        if rid in taken:
            rid += '--relay'
        taken.add(rid)
        a = dict(id=rid, name=name, gender=gender, unit=root[0], class_of=None, primary_team=team,
                 teams=sorted(teams), sports=sorted(seasons), rows=0, relay_only=True,
                 years=[min(ays), max(ays)])
        aka = sorted({n for n in names if n.lower() != name.lower()})
        if aka:
            a['aka'] = aka
        athletes.append(a)
        for k in ks:
            runner_of[k] = rid
    for k, (names, legs) in resolved.items():
        r = relays[k]
        for i, (x, c) in enumerate(zip(names, legs)):
            if c is None:
                legs[i] = runner_of.get((r['unit'], '', ' '.join(clean_name(x))))
    name_from_legs(athletes, resolved.values())
    merged, n_legs, n_placed = {}, 0, 0
    for k, r in relays.items():
        names, legs = resolved[k]
        n_legs += len(legs)
        n_placed += sum(c is not None for c in legs)
        key = (r['unit'], r['gender'], tuple(sorted(c or '?' + ' '.join(clean_name(x)) for c, x in zip(legs, names))))
        m = merged.get(key)
        if m is None:
            merged[key] = dict(r, legs=legs, leg_names=names)
            continue
        for f in ('events', 'members', 'names', 'teams'):
            m[f] = m[f] + r[f]
        m['seasons'] = m['seasons'] | r['seasons']
        m['ays'] = m['ays'] | r['ays']
    by_id = {a['id']: a for a in athletes}
    out = []
    for key, r in merged.items():
        rid = f"relay--{r['members'].most_common(1)[0][0]}"
        out.append(dict(id=rid, key='relay|%s|%s|%s' % (r['unit'], r['gender'], ';'.join(key[2])),
                        name=tidy(r['names'].most_common(1)[0][0]),
                        gender=r['gender'], event=r['events'].most_common(1)[0][0],
                        events=sorted(r['events']), kind='relay',
                        primary_team=r['teams'].most_common(1)[0][0],
                        sports=sorted(r['seasons']), members=sorted(r['members']),
                        legs=r['legs'], leg_names=[tidy(x) for x in r['leg_names']]))
        for sid in r['members']:
            member_of[sid] = rid
        for c in set(r['legs']) - {None}:
            a = by_id.get(c)
            if a is not None:
                a.setdefault('relays', []).append(rid)
    for a in athletes:
        if a.get('relays'):
            a['relays'] = sorted(set(a['relays']))
    return out, n_legs, n_placed


def _write_gz(path, obj):
    tmp = path + '.tmp'
    with gzip.open(tmp, 'wt', encoding='utf-8', compresslevel=6) as f:
        json.dump(obj, f, separators=(',', ':'))
    os.replace(tmp, path)


def _read_gz(path, default=None):
    try:
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def load_catalog():
    return _read_gz(CATALOG_PATH, {})


def resolver():
    """store athlete id -> catalog id (identity for ids the catalog doesn't know)."""
    m = load_catalog().get('member_of', {})
    return lambda aid: m.get(aid, aid)


# ---------------------------------------------------------------------------
# Review layer: export a batch for a reviewer, import decisions
# ---------------------------------------------------------------------------

def review_import(paths, reviewer):
    """Record reviewer decisions: each file holds
    {"decisions": [{"pair": "...", "decision": "same|different|unsure", "reason": "..."}],
     "splits": [{"id": store id, "years": [first school year of another person of the name, ...], "reason": "..."}]}."""
    try:
        with open(DECISIONS_PATH, encoding='utf-8') as f:
            store = json.load(f)
    except (OSError, ValueError):
        store = {'_doc': 'Athlete identity decisions. pair "A||B" -> same/different, '
                         'who decided, why. Permanent: they override the rule in athlete_catalog.py.', 'pairs': {}}
    n = collections.Counter()
    for path in paths:
        with open(path, encoding='utf-8') as f:
            got = json.load(f)
        for d in got.get('decisions', []):
            dec = d.get('decision')
            if dec not in ('same', 'different', 'unsure'):
                n['invalid'] += 1
                continue
            a, b = d['pair'].split('||')
            store['pairs'][pair_key(_fold_key(a), _fold_key(b))] = dict(decision=dec, reason=d.get('reason', ''),
                                                  by=reviewer, date=date.today().isoformat())
            n[dec] += 1
        for d in got.get('splits', []):
            store.setdefault('splits', {})[d['id']] = dict(years=sorted(int(y) for y in d['years']), reason=d.get('reason', ''),
                                                           by=reviewer, date=date.today().isoformat())
            n['split'] += 1
    with open(DECISIONS_PATH, 'w', encoding='utf-8') as f:
        json.dump(store, f, indent=1, sort_keys=True)
    print(dict(n))
    return n


# ---------------------------------------------------------------------------
# Apply: PR flags over whole careers, and the athlete registry
# ---------------------------------------------------------------------------

def apply(catalog=None, quiet=False):
    """Recompute PR / season-best flags with catalog ids (a runner's career
    can span spellings and team folders), rewrite only the chunks whose flags
    change, and rebuild the athlete registry from the catalog."""
    say = (lambda *a: None) if quiet else (lambda *a: print(*a, file=sys.stderr))
    catalog = catalog or load_catalog()
    member_of = catalog.get('member_of', {})
    # a row with no printed grade gets grade_est from the runner's settled class year
    # (one id shared by two runners the catalog could not join gets none)
    ids = collections.Counter(a['id'] for a in catalog.get('athletes', []))
    class_years = {a['id']: a['class_years'] for a in catalog.get('athletes', [])
                   if a.get('class_years') and ids[a['id']] == 1}
    issues = {a['id']: a for a in catalog.get('athletes', []) if a.get('class_issue')}
    evidence = collections.defaultdict(list)
    n_est = 0
    # pass 1: every row's (catalog id, event, season) key and value, in date order
    refs = collections.defaultdict(list)     # key -> [(date, value, mark, event, chunk, i)]
    chunks = {}
    est = {}
    for folder in sorted(os.listdir(js.TEAMS_DIR)):
        d = os.path.join(js.TEAMS_DIR, folder)
        if not os.path.isdir(d):
            continue
        team = js.canonical_team_name(folder)
        unit = _unit_for(folder, team)
        for key, fn in js._chunk_files(d):
            path = os.path.join(d, fn)
            rows = js._load_json(path, [])
            chunks[path] = (team, key, rows)
            year, _, season = key.partition('_')
            ay = academic_year(year, season) if year.isdigit() else None
            for i, p in enumerate(rows):
                aid = js.row_athlete_id(p, team, year, season)
                cid = member_of.get(aid, aid)
                if cid in class_years and ay and not str(p.get('grade') or '').strip():
                    fit = {12 - (y - ay) for y in class_years[cid]}
                    fit = [g for g in fit if grade_fits(unit, g)]
                    if len(fit) == 1:
                        est[(path, i)] = str(fit[0])
                        n_est += 1
                if cid in issues:
                    evidence[cid].append(dict(date=(p.get('date') or '')[:10], season=season, team=team,
                                              name=p.get('athlete_name', ''), event=p.get('event', ''),
                                              mark=p.get('mark', ''), grade=p.get('grade', ''),
                                              meet=p.get('meet_name', '')))
                ev = p.get('event', '')
                val, _ = js.parse_mark_value(p.get('mark', ''), ev)
                refs[(cid, ev, season)].append(((p.get('date') or ''), val, p.get('mark', ''),
                                                year, path, i))
    # pass 2: flags per key, the same rules as json_store.recalculate_prs
    flags = {}
    season_pr = {}                           # key -> (best mark, its row)
    for k, lst in refs.items():
        lst.sort(key=lambda r: r[0])
        best, sb = None, {}
        last_pr = None
        for (dt, val, mark, year, path, i) in lst:
            f = dict(was_pr=False, is_sb=False, is_pr=False)
            if val is not None:
                if best is None or js.is_better(mark, best, k[1]):
                    f['was_pr'] = True
                    best = mark
                    last_pr = (path, i)
                if year not in sb or js.is_better(mark, sb[year], k[1]):
                    f['is_sb'] = True
                    sb[year] = mark
            flags[(path, i)] = f
        if last_pr:
            flags[last_pr]['is_pr'] = True
            season_pr[k] = (best, last_pr)
    # an Indoor or Outdoor PR the other track season beats is only that
    # season's PR (the UI's PR-sub-i / PR-sub-o); the overall best is plain PR
    beaten = set()
    for (cid, ev, season), (mark, row) in season_pr.items():
        other = season_pr.get((cid, ev, {'Indoor': 'Outdoor', 'Outdoor': 'Indoor'}.get(season)))
        if other and js.is_better(other[0], mark, ev):
            beaten.add(row)
    # a row printed all lower or all capitals ('caitlin Jenkins') shows its runner's catalog name, the same letters
    # in proper case; one id shared by two runners the catalog could not join keeps the printed name
    proper = {a['id']: a['name'] for a in catalog.get('athletes', []) if ids[a['id']] == 1}
    n_case = 0
    changed = 0
    for path, (team, key, rows) in chunks.items():
        dirty = False
        year, _, season = key.partition('_')
        ay = js.school_year(year, season)
        for i, p in enumerate(rows):
            nm = p.get('athlete_name', '')
            if bad_case(nm) and not is_relay(nm, p.get('event', '')):
                aid = js.row_athlete_id(p, team, year, season)
                good = proper.get(member_of.get(aid, aid))
                # (a runner the catalog shows under another spelling -- 'micheel Nazaroff', Mike Nazaroff --
                # keeps the printed letters in proper case)
                fixed = good if good and same_letters(good, nm) and not bad_case(good) else recase(nm) if good else nm
            elif bad_case(nm):  # a relay's legs, each recased on its own
                def leg_name(leg, team=team, ay=ay):
                    a = js.split_id(js.slugify_athlete(leg, team), ay)
                    return proper.get(member_of.get(a, a))
                fixed = recase_legs(nm, leg_name)
            else:
                fixed = nm
            if fixed != nm:
                p['athlete_name'] = fixed
                n_case += 1
                dirty = True
            f = flags.get((path, i))
            if f and any(bool(p.get(x)) != f[x] for x in f):
                p.update(f)
                dirty = True
            if ((path, i) in beaten) != bool(p.get('pr_season_only')):
                if (path, i) in beaten:
                    p['pr_season_only'] = True
                else:
                    p.pop('pr_season_only', None)
                dirty = True
            g = est.get((path, i))
            if p.get('grade_est') != g:
                if g:
                    p['grade_est'] = g
                else:
                    p.pop('grade_est', None)
                dirty = True
        if dirty:
            js._atomic_write(path, rows)
            changed += 1
    say(f'PR flags and estimated grades: {changed} chunk files rewritten; {n_est:,} rows have grade_est; '
        f'{n_case:,} names recased')
    _write_grade_queue(issues, evidence)
    _write_registry(catalog)
    js.publish_namesakes()
    # Owen's Predictor reads the store with these merges
    from backend import predictor_data
    predictor_data.build(quiet=quiet)
    return changed


def _write_grade_queue(issues, evidence):
    """grade_review_queue.json: every runner whose printed grades disagree or
    run outside a school career, with each graded row and a count of the
    ungraded ones per season, for a reviewer (docs/agents/grade-review.md)."""
    cases = []
    for cid, a in issues.items():
        rows = sorted(evidence.get(cid, []), key=lambda r: r['date'])
        graded = [r for r in rows if str(r['grade']).strip()]
        ungraded = collections.Counter(f"{r['date'][:4]} {r['season']} {r['team']}"
                                       for r in rows if not str(r['grade']).strip())
        cases.append(dict(id=cid, name=a['name'], gender=a['gender'], issue=a['class_issue'],
                          votes=a.get('class_votes', {}), teams=a.get('teams', []),
                          graded=graded, ungraded=dict(sorted(ungraded.items()))))
    cases.sort(key=lambda c: (c['issue'], -len(c['graded']), c['id']))
    with open(GRADE_QUEUE_PATH, 'w', encoding='utf-8') as f:
        json.dump(dict(built=date.today().isoformat(), cases=cases), f, indent=1)


def class_import(paths, reviewer):
    """Record class-year decisions: each file holds {"decisions": [{"id": catalog id,
    "decision": "class|unsure", "class_of": [year, ...], "reason": "..."}]}."""
    with open(DECISIONS_PATH, encoding='utf-8') as f:
        store = json.load(f)
    queue = {c['id']: c for c in _read_json(GRADE_QUEUE_PATH, {}).get('cases', [])}
    book = store.setdefault('class_of', {})
    n = collections.Counter()
    for path in paths:
        for d in _read_json(path, {}).get('decisions', []):
            dec, cid = d.get('decision'), d.get('id')
            years = sorted({int(y) for y in d.get('class_of') or []})
            if cid not in queue or dec not in ('class', 'unsure') or (dec == 'class' and not years):
                n['invalid'] += 1
                continue
            book[cid] = dict(decision=dec, reason=d.get('reason', ''), by=reviewer,
                             date=date.today().isoformat(), votes=queue[cid]['votes'])
            if dec == 'class':
                book[cid]['class_of'] = years
            n[dec] += 1
    with open(DECISIONS_PATH, 'w', encoding='utf-8') as f:
        json.dump(store, f, indent=1, sort_keys=True)
    print(dict(n))
    return n


def _read_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


SUMMER_PATH = os.path.join(os.path.dirname(js.ATHLETES_PATH), 'summer.json.gz')
# USATF age groups by name (Junior Olympic meets): ages they cover
NAMED_AGE_GROUPS = {'bantam': (0, 10), 'midget': (11, 12), 'youth': (13, 14), 'intermediate': (15, 16),
                    'young': (17, 18)}


def _age_range(group):
    g = (group or '').strip().lower()
    if g in NAMED_AGE_GROUPS:
        return NAMED_AGE_GROUPS[g]
    m = re.fullmatch(r'(\d+)\s*&\s*under', g)
    if m:
        return 0, int(m.group(1))
    m = re.fullmatch(r'(\d+)\s*&\s*over', g)
    if m:
        return int(m.group(1)), 99
    m = re.fullmatch(r'(\d+)(?:\s*-\s*(\d+))?', g)
    if m:
        return int(m.group(1)), int(m.group(2) or m.group(1))
    return None


def _name_key(name):
    return ' '.join(re.sub(r"[^a-z ]", '', (name or '').lower().replace('-', ' ')).split())


def summer_runners(path=SUMMER_PATH):
    """Summer series runners the way the site keys them (SummerTrack.jsx): athletic.net id, else
    the first id printed for that name, gender and club, else 'name|gender|club'.
    Returns {rid: {name, gender, ages: [(year, (lo, hi))]}}."""
    try:
        d = _read_gz(path)
    except (OSError, ValueError):
        return {}
    if not d:
        return {}
    c = {k: i for i, k in enumerate(d['cols'])}
    key = lambda r: f"{r[c['name']]}|{r[c['gender']]}|{r[c['club']]}"
    aid_of = {}
    for r in d['rows']:
        if r[c['aid']] and r[c['name']]:
            aid_of.setdefault(key(r), r[c['aid']])
    out = {}
    for r in d['rows']:
        if r[c['legs']] or not r[c['name']]:
            continue
        rid = r[c['aid']] or aid_of.get(key(r)) or key(r)
        x = out.setdefault(rid, dict(name=r[c['name']], gender=r[c['gender']], ages=[]))
        year = int((d['meets'][r[c['meet']]].get('date') or '0')[:4] or 0)
        age = r[c['age']]
        rng = (age, age) if isinstance(age, int) else _age_range(r[c['age_group']])
        if year and rng:
            x['ages'].append((year, rng))
    return out


def summer_links(athletes, runners):
    """Summer runner -> the school runner they are: the same name (or a spelling the catalog
    has) and sex, and summer ages that fit the runner's class year (a USATF age is the school
    grade just finished + 6 or 7). A summer runner links only when exactly one school runner
    fits, and only on age evidence, never on a name alone. Returns {catalog id: [rid, ...]}."""
    by_name = collections.defaultdict(list)
    for a in athletes:
        if a.get('relay_only') or a.get('gender') not in ('Boys', 'Girls'):
            continue
        classes = a.get('class_years') or ([a['class_of']] if a.get('class_of') and not a.get('class_issue') else [])
        for n in {a['name'], *a.get('aka', [])}:
            by_name[(_name_key(n), a['gender'])].append((a['id'], classes, a.get('years') or [0, 0]))

    def fits(ages, classes):
        for cls in classes:
            # expected age the summer after the school year ending `year`: 18.5 - (class - year)
            ok = [lo <= 18.5 - (cls - y) + 2 and hi >= 18.5 - (cls - y) - 2 for y, (lo, hi) in ages]
            if ok and sum(ok) >= max(1, len(ok) - len(ok) // 10):      # (one sheet in ten may misprint an age)
                return True
        return False
    out = collections.defaultdict(list)
    for rid, x in runners.items():
        if not x['ages']:
            continue
        same = by_name.get((_name_key(x['name']), x['gender']), [])
        cands = {cid for cid, classes, _ in same if classes and fits(x['ages'], classes)}
        lo, hi = min(y for y, _ in x['ages']), max(y for y, _ in x['ages'])
        # (a runner of that name with no class year to check, racing in those years, may be the one)
        unsure = any(not classes and ys[0] <= hi + 1 and ys[1] >= lo - 1 for cid, classes, ys in same if cid not in cands)
        if len(cands) == 1 and not unsure:
            out[cands.pop()].append(rid)
    return {k: sorted(v) for k, v in out.items()}


def _write_registry(catalog):
    """athletes.json.gz for the site: one entry per runner (with the store ids
    it covers and its other spellings) plus relay teams, marked kind='relay'."""
    out = []
    seen = {}
    # the runner's summer series profile (summer_track.py), linked by name and age
    summer = summer_links(catalog.get('athletes', []), summer_runners())
    # two runners of one name on one team (years apart): the picker tells them by their years
    same = collections.Counter((a['name'], a['primary_team']) for a in catalog.get('athletes', []))
    for a in sorted(catalog.get('athletes', []), key=lambda a: (-a['rows'], a['id'], a['name'], a['primary_team'])):
        if a['id'] in seen:
            # two runners on one store id that the catalog could not join
            # (they share a race: "HERMAN" and "Herman" on one list); the
            # site has one profile per id, so they share its entry
            e = seen[a['id']]
            e['sports'] = sorted(set(e['sports']) | set(a['sports']))
            continue
        e = seen[a['id']] = dict(id=a['id'], name=a['name'], primary_team=a['primary_team'],
                                 sports=a['sports'])
        if a.get('members'):
            e['members'] = a['members']
        if same[(a['name'], a['primary_team'])] > 1:
            e['years'] = a['years']
        if a.get('aka'):
            e['aka'] = a['aka']
        if len(a.get('teams', [])) > 1:
            e['teams'] = a['teams']
        if a.get('relays'):
            e['relays'] = a['relays']
        if summer.get(a['id']):
            e['summer'] = summer[a['id']]
        out.append(e)
    for r in catalog.get('relays', []):
        e = dict(id=r['id'], name=r['name'], primary_team=r['primary_team'],
                 sports=r['sports'], kind='relay', members=r['members'])
        if any(r.get('legs') or ()):
            e['legs'] = r['legs']
        out.append(e)
    out.sort(key=lambda e: (e.get('kind') == 'relay', e['name'], e['id']))
    js._atomic_write(js.ATHLETES_PATH, out)


# ---------------------------------------------------------------------------
# QAQC
# ---------------------------------------------------------------------------

def qaqc(catalog=None):
    """Identity checks for the QAQC report."""
    catalog = catalog or load_catalog()
    s = catalog.get('stats', {})
    return dict(athletes=s.get('athletes'), merged=s.get('merged_athletes'),
                decisions=s.get('decisions'),
                refused_merges=s.get('refused'), gender_conflicts=s.get('gender_conflicts'))


def main():
    ap = argparse.ArgumentParser(description='Athlete identity catalog')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('build')
    sub.add_parser('stats')
    sub.add_parser('apply')
    im = sub.add_parser('review-import')
    im.add_argument('paths', nargs='+')
    im.add_argument('--by', required=True, help='who decided, e.g. "agent review" or "James Longo"')
    ci = sub.add_parser('class-import')
    ci.add_argument('paths', nargs='+')
    ci.add_argument('--by', required=True)
    a = ap.parse_args()
    if a.cmd == 'build':
        build()
    elif a.cmd == 'stats':
        print(json.dumps(load_catalog().get('stats', {}), indent=1))
    elif a.cmd == 'apply':
        apply()
    elif a.cmd == 'review-import':
        review_import(a.paths, a.by)
    elif a.cmd == 'class-import':
        class_import(a.paths, a.by)


if __name__ == '__main__':
    main()
