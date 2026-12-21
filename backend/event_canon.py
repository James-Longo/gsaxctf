"""
event_canon.py - single source of truth for event names.

canonical_event(raw_event, gender) -> (gender, canonical_name) or None.

Fixes, in order:
  1. Inner-gender correction: "Girls #15 Men's 400m Hurdles" is a Boys event
     whose section header bled the wrong gender prefix.
  2. Out-of-scope rejection: USATF youth/masters age-division events
     (Bantam, 8&U, "11-12 Division", "40-44", ...) return None.
  3. Core-event extraction: distance + unit + type, relays, field events —
     tolerant of "100M Dash", "4X800 relay", "1600 M Run", all-caps, etc.
  4. Division/meet suffixes are dropped ("Meet A", "JR. DIV", "5th/6th
     grade", "Open Division", "Varsity", heat/page/bleed junk).
  5. Unrecognizable labels return None (they're parse debris).
"""

import re

FIELD_EVENTS = [
    (re.compile(r'high\s*jump|\bhj\b', re.I), 'High Jump'),
    (re.compile(r'long\s*jump|\blj\b', re.I), 'Long Jump'),
    (re.compile(r'triple\s*jump|\btj\b', re.I), 'Triple Jump'),
    (re.compile(r'pole\s*vault|\bpv\b|ole\s*va', re.I), 'Pole Vault'),
    (re.compile(r'shot\s*put|\bshot\b|\bsp\b', re.I), 'Shot Put'),
    (re.compile(r'discus|\bdisc\b|discu\b', re.I), 'Discus'),
    (re.compile(r'javelin|\bjav\b|javel\b', re.I), 'Javelin'),
    (re.compile(r'weight\s*throw', re.I), 'Weight Throw'),
    (re.compile(r'hammer', re.I), 'Hammer Throw'),
]

OUT_OF_SCOPE = re.compile(
    r'bantam|midget|8\s*&\s*u|8 & under|9-10|11-12|13-14|15-16|17-18|19-29|'
    r'\b[3-9]\d-\d\d\b|youth (?:girls|boys)|young (?:men|women)|masters|'
    r'\bkg\b|\blb\b\.?|\bhog\s+relay\b', re.I)   # (a 'Hog relay' is a throwers' novelty 4x100: 2015 Downeaster)

INNER_GENDER = re.compile(r"\b(men|boys|male)'?s?\b|\b(women|girls|female)'?s?\b", re.I)

DIST_RE = re.compile(
    r'\b(10000|5000|3200|3000|2000|1600|1500|1320|1000|880|800|600|500|440|400|300|240|220|200|150|110|100|'
    r'80|65|60|55|50|45|40)(?!\d)\s*(m\b|meters?\b|metre|yard|yd\b|y\b)?', re.I)
RELAY_RE = re.compile(r'([432])\s*[xX]\s*(\d{2,4}|880|1?\s*mile|8)(?=\b|y|m\b)', re.I)   # "4x140y" (MS sheets), "4x100m Relay" (Leavitt 2008, UNH 2021)

TYPE_HURDLES = re.compile(r'hurd|\bhh\b|\bih\b|\blh\b|\bh\b$', re.I)
TYPE_WALK = re.compile(r'race\s*walk|racewalk|\brw\b', re.I)
TYPE_STEEPLE = re.compile(r'steeple', re.I)
WHEELCHAIR = re.compile(r"wheel\s*chair", re.I)   # "Wheel chair" too (Morse 2016, Caribou 2011)
# (an ambulatory para division: "Boys Shot Put Para Ambulatory", neresults.pdf)
PARA = re.compile(r'\bpara\b|ambulatory', re.I)
MILE_RE = re.compile(r'\b(1|2|one|two)?\s*miles?\b', re.I)
MEDLEY = re.compile(r'medley', re.I)
PENTA = re.compile(r'triathlon|pentathlon|heptathlon|decathlon', re.I)

JUNK = re.compile(
    r'page \d|maine\s*today|team\s+mark|team\s+best|per/sc|bowdoin college|'
    r'\bcont|\d/\d{1,2}/\d{2,4}|,', re.I)


XC_TOKEN = re.compile(r'\bcc\b|cross\s*country|\bxc\b', re.I)
K_DIST = re.compile(r'\b([2-9](?:\.\d)?)\s*k\b', re.I)
# a freshman or frosh-soph relay run beside the varsity one at a relays meet ('Boys 4x100 Meter
# Frosh-SophRelay', 'Girls 4x100 Meter Relay FRESH/SOPH', '1600 Sprint Medley FRESHMAN'): its own race
FROSH_SOPH = re.compile(r'fresh\w*\s*/\s*soph|frosh\W*soph|\bfreshm[ae]n\b', re.I)


def canonical_event(raw, gender, season=None, level=None, relay=False):
    out = _canonical_event(raw, gender, season, level, relay)
    if out and season != 'XC' and 'Relay' in out[1] and FROSH_SOPH.search(str(raw)):
        div = 'Freshman/Sophomore' if re.search(r'(?i)soph', str(raw)) else 'Freshman'
        return out[0], f'{out[1]} {div}'
    return out


def _canonical_event(raw, gender, season=None, level=None, relay=False):
    """Return (gender, canonical_event_name) or None to drop the row.

    `level` is the meet level ('hs', 'ms', 'college') when known. It only
    matters for cross country with no stated distance: high-school varsity
    races are 5K, but a middle-school race is 1.5-2 miles, so it stays
    distance-unknown rather than being stored as a fake 5K. `relay` (an XC
    relay meet) does the same: a relay leg is 1.5-2 miles, not a 5K."""
    if not raw:
        return None
    s = str(raw).strip()

    if OUT_OF_SCOPE.search(s):
        return None

    # Cross country: one race per gender; distance from "5k"/"5000m"/miles.
    if season == 'XC' or XC_TOKEN.search(s):
        m = INNER_GENDER.search(s)
        if m:
            gender = 'Boys' if m.group(1) else 'Girls'
        k = K_DIST.search(s)
        if k:
            return gender, f'{k.group(1).upper()}K Cross Country'
        # (Laliberte's '3900 Yard Run CC Varsity': a yard course, not a 5K)
        y = re.search(r'(\d{4})\s*(?:yards?|yds?)\b', s, re.I)
        if y:
            return gender, f'{y.group(1)} Yard Cross Country'
        # (middle-school '2400 Meter Run' / York's '2436 Meter Run CC': any metric XC course)
        xm = re.search(r'\b(\d{4,5})\s*(?:m|meters?|metres?)\b', s, re.I)
        if xm and int(xm.group(1)) >= 1500 and int(xm.group(1)) % 1000:
            return gender, f'{int(xm.group(1))} Meter Cross Country'
        d = DIST_RE.search(s)
        if d and int(d.group(1)) >= 1500:
            meters = int(d.group(1))
            if meters % 1000 == 0:
                return gender, f'{meters // 1000}K Cross Country'
            return gender, f'{meters} Meter Cross Country'
        mi = re.search(r'(\d(?:\.\d+)?)\s*miles?', s, re.I)
        if mi:
            return gender, f'{mi.group(1)} Mile Cross Country'
        if level == 'ms' or relay:
            return gender, 'Cross Country'   # distance unknown: not a 5K
        return gender, '5K Cross Country'  # the default HS race

    # inner gender overrides the section prefix
    m = INNER_GENDER.search(s)
    if m:
        inner = 'Boys' if m.group(1) else 'Girls'
        if inner != gender:
            gender = inner
        s = INNER_GENDER.sub(' ', s)

    # a continuation page of the same event: "#36 Women's Shot Put (cont'd)"
    s = re.sub(r"\(\s*cont(?:'?d|inued)?\.?\s*\)", ' ', s, flags=re.I)
    # obvious debris: commas (athlete bleed), dates, header words
    if JUNK.search(s):
        return None

    wheelchair = bool(WHEELCHAIR.search(s))
    adaptive = ' (Wheelchair)' if wheelchair else ' (Para Ambulatory)' if PARA.search(s) else ''
    penta = PENTA.search(s)
    if penta:
        head, colon, leg = s.partition(':')
        kind = penta.group(0).title()
        multi = f'Indoor {kind}' if 'indoor' in (head if colon else s).lower() else kind
        # one leg of it, "Indoor Pentathlon: 800 Meter Run": its own event
        if colon and PENTA.search(head):
            # (an older store name keeps Hy-Tek's leg number and the repeat:
            # "Heptathlon: #1 60 Meter Dash Heptathlon")
            leg = PENTA.sub(' ', re.sub(r'^\s*#\s*\d+\s', ' ', leg))
            leg = re.sub(r'\b(?:indoor|outdoor)\b', ' ', leg, flags=re.I)
            sub = canonical_event(leg, gender, season=season, level=level)
            if sub and not PENTA.search(sub[1]):
                return gender, f'{multi}: {sub[1]}'
        # (the leg first, Hy-Tek flat rows: "55 Meter Hurdles Indoor Pentathlon")
        pre = re.sub(r'\b(?:indoor|outdoor|girls|boys|women|men)\b', ' ', s[:penta.start()], flags=re.I).strip()
        if not colon and re.search(r'\d|jump|vault|put|throw|hurdle', pre, re.I):
            sub = canonical_event(pre, gender, season=season, level=level)
            if sub and not PENTA.search(sub[1]):
                return gender, f'{multi}: {sub[1]}'
        return gender, multi

    # relays first (so "4x800" isn't read as an 800)
    m = RELAY_RE.search(s.replace(' ', ' '))
    if m or MEDLEY.search(s) or re.search(r'\brelay\b', s, re.I):
        if MEDLEY.search(s):
            # (Scarborough Relays' 'Short Distance Medley' runs ~4:55-5:30: not the DMR)
            name = 'Sprint Medley Relay' if re.search(r'sprint', s, re.I) else \
                   'Short Distance Medley Relay' if re.search(r'short', s, re.I) else \
                   'Distance Medley Relay' if re.search(r'distance', s, re.I) else 'Medley Relay'
            # (an 800, 1200 and 1600 sprint medley are different races: each its own event; 1320 and
            # 1760 are yards -- 220-220-440-440, the 'Long' mile medley)
            d = re.search(r'\b(800|880|1000|1200|1320|1600|1760|1800)\b', s) if name == 'Sprint Medley Relay' else None
            # ('Distance Medley MDR-2-2-4-8', SMAA Relays: 200-200-400-800 is the 1600 sprint medley)
            if re.search(r'\b2-2-4-8\b', s) and not d:
                name = '1600 Meter Sprint Medley Relay'
            if d:
                unit = 'Yard' if d.group(1) in ('880', '1320', '1760') or re.search(r'y(ar)?d', s, re.I) else 'Meter'
                name = f'{d.group(1)} {unit} Sprint Medley Relay'
            return gender, name
        if re.search(r'shut+le|shut\s*hurd', s, re.I):
            # (a 3x55, 4x55, 4x50 and 4x60y shuttle are different races: each its own event)
            if m:
                unit = 'Yard' if re.search(r'y(ar)?d|\dy\b', s, re.I) else 'Meter'
                return gender, f'{m.group(1)}x{m.group(2)} {unit} Shuttle Hurdle Relay'
            return gender, 'Shuttle Hurdle Relay'
        if m:
            legs = m.group(1)    # a 3x55 shuttle or 3x1600 is not a 4x
            leg = m.group(2).replace(' ', '').lower()
            unit = 'Yard' if re.search(r'y(ar)?d|\dy\b', s, re.I) or leg == '880' else 'Meter'
            if 'mile' in leg or leg in ('1', '1mile'):
                # (Bowdoin 2006 heads its 3x1 'Girls 4x1 Mile Relay Race 3X1': the Hy-Tek race code wins)
                three = s.replace(' ', '').lower().startswith('3x') or re.search(r'\brace\s*3x1\b', s, re.I)
                return gender, '3x1 Mile Relay' if three else '4x1 Mile Relay'
            if leg == '8':
                leg = '800'
            # (EMITL's '4x100/4x200 Meter Throwers Relay': its own event, not the sprint relay)
            # (a walked or hurdled relay is not the flat one: '4x800 Meter Relay RACEWALK' 17:44,
            # '3x300 Meter Relay 900 M HURDLE')
            kind = 'Throwers Relay' if re.search(r'thrower', s, re.I) else \
                   'Race Walk Relay' if TYPE_WALK.search(s) else \
                   'Hurdle Relay' if TYPE_HURDLES.search(s) else 'Relay'
            return gender, f'{legs}x{leg} {unit} {kind}'
        # bare "... Relay" with a distance elsewhere: "1600 Relay" = 4x400
        d = DIST_RE.search(s)
        if d:
            total = int(d.group(1))
            if total in (400, 800, 1600, 3200):
                unit = 'Yard' if re.search(r'y(ar)?d', s, re.I) else 'Meter'
                return gender, f'4x{total // 4} {unit} Relay'
        if re.search(r'one\s*mile', s, re.I):
            return gender, '4x400 Meter Relay'
        return None  # relay without a resolvable distance

    # the modified jumps of the 2021 COVID season ("Long Jump Standing
    # Bro[ad]", "Triple Jump Five Strider"): not the long or triple jump
    if re.search(r'\bstanding\b', s, re.I) and re.search(r'jump|broad|\bbro\b', s, re.I):
        return gender, 'Standing Triple Jump' if re.search(r'triple', s, re.I) else 'Standing Long Jump'
    if re.search(r'\b(?:five|5)[\s-]*strid', s, re.I):
        return gender, 'Five Stride Jump'

    # field events
    for pat, name in FIELD_EVENTS:
        if pat.search(s):
            return gender, name + adaptive

    # miles
    m = MILE_RE.search(s)
    if m and not DIST_RE.search(s):
        n = (m.group(1) or '1').lower()
        n = {'one': '1', 'two': '2'}.get(n, n)
        if TYPE_WALK.search(s) or re.search(r'\bwalk\b', s, re.I):   # ('Girls 1 Mile Race Walk', 2025 SMAA)
            return gender, f'{n} Mile Race Walk'
        return gender, f'{n} Mile Run' + (' (Wheelchair)' if wheelchair else '')

    # distance + type
    m = DIST_RE.search(s)
    # a high-school outdoor race walk printed with no distance ('Racewalk', 'Race Walk', 'RW'; SMAA
    # recaps, Greely and Poland 2010 score sheets) is the 1600 m walk Maine schools run; a middle-school
    # one is often 800 m (Lewiston MS 2011, 4:13-6:32), so it stays distance-unknown
    if not m and season == 'Outdoor' and level != 'ms' and \
            re.fullmatch(r'\s*(?:race\s*walk|racewalk|walk|rw)\s*', s, re.I):
        return gender, '1600 Meter Race Walk'
    if not m:
        return None
    dist = int(m.group(1))
    unit = 'Yard' if (m.group(2) and re.match(r'y', m.group(2), re.I)) or \
                     re.search(r'\byard|\byd\b', s, re.I) else 'Meter'

    if TYPE_WALK.search(s):
        return gender, f'{dist} {unit} Race Walk'
    if TYPE_STEEPLE.search(s):
        return gender, f'{dist} {unit} Steeplechase'
    if TYPE_HURDLES.search(s):
        if dist == 55 and unit == 'Yard':
            # (SMAA sheets 2016-2026 print the boys' 55m hurdle qualifier heat
            # as '55 Yard Hurdles'; its times sit at the runners' 55m marks,
            # half a second slower than 55 yards would be. No Maine meet ran
            # a 55-yard hurdles.)
            unit = 'Meter'
        return gender, f'{dist} {unit} Hurdles'

    suffix = adaptive
    # dash for sprints, run for 600+ (metric convention used site-wide)
    if unit == 'Meter':
        kind = 'Dash' if dist <= 400 else 'Run'
    else:
        kind = 'Dash' if dist <= 600 else 'Run'
    return gender, f'{dist} {unit} {kind}{suffix}'
