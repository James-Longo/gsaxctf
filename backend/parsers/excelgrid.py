"""
ExcelGridParser - SMAA dual-meet sheets saved from Excel as web pages: an Event x Place table.

    Event | 1st              | 2nd             | 3rd ...  | TA | Bid | BE | Ma     <- place header + team point columns
    RW    | Gagnon TA 8:04.3 | Cox BE 8:21.7   | ...      | 6  | 3   | 4  | 3      <- one-row cells: name CODE mark
    LJ    | Belanger B 19' 5 | ...

or the two-row form, the names on the event row and the marks under them:

    place  | 1st     | 2nd      | 3rd          | ...
    LJ     | Augelew | Rissal   | Swett        | ...
    per/sc | 16' 1 M | 14' 11 TA| 14' 9.5 TA   | ...

Cells print school CODES (TA, BE, M ...); they are kept as printed, and the school catalog maps them per file.
Ties: 'Moravick B/Mason TA 9' 0' (two athletes, one mark), 'Hoseit TA 10' 0 tie', 'Tangney/tie' over '4'4" TA',
'Lachance /Hackney' over 'M/M 4'4'. Feet-inch marks print with a space ("19' 5", "51' 9.5") and become 19-05 / 51-09.50.
"""

import collections
import html as _html
import re

from .base import BaseParser

PLACE = re.compile(r'^(1st|2nd|3rd|4th|5th|6th|first|second|third|fourth|fifth|sixth)(\s*place)?(\s*\(\d+\))?$', re.I)   # '1st Place (8)'
MARKROW = re.compile(r'^(per\s*/\s*sc|perf?s?\.?|marks?|times?|results?|per/score|perf/sc|score)$', re.I)
TIME = re.compile(r'^\d{1,2}(?::\d{2}(?:\.\d{1,2})?|\.\d{1,2})$|^\d{1,2}:\d{2}$')
FEET = re.compile(r"""^(\d{1,3})\s*['`]\s*(\d{0,2}\.\d{1,2}|\d{1,2})?\s*(?:"|'')?$""")
DASHMARK = re.compile(r'^(\d{1,3})-(\d{1,2}(?:\.\d{1,2})?)$')
TIE = re.compile(r'\(\s*(?:tie|t)\s*\)|\btie\b', re.I)   # '(t)', '(tie)', 'tie'; a bare 'T' is a team code ('Lambert T 16.2')

EVENTS = [
    (r'^1600\s*(m\s*)?(rw|race\s*walk|walk)', '1600 Meter Race Walk'),
    (r'^3200\s*(m\s*)?(relay|r\b)', '4x800 Meter Relay'),      # TAACI: '3200R', '1600 R', '400R'
    (r'^1600\s*(m\s*)?(relay|r\b)', '4x400 Meter Relay'),
    (r'^800\s*(m\s*)?(relay|r\b)', '4x200 Meter Relay'),
    (r'^400\s*(m\s*)?(relay|r\b)', '4x100 Meter Relay'),
    (r'^(4\s*x\s*2|4x200)', '4x200 Meter Relay'),
    (r'^(4\s*x\s*8|4x800|4\s*x\s*800)', '4x800 Meter Relay'),
    (r'^(4\s*x\s*4|4x400|4\s*x\s*400)', '4x400 Meter Relay'),
    (r'^(4\s*x\s*1|4x100|4\s*x\s*100)', '4x100 Meter Relay'),
    (r'^(rw|race\s*wa?l?k|1600\s*(m\s*)?(race\s*)?walk|walk)', '1600 Meter Race Walk'),   # 'Racewak' (Windham 5/7/2007)
    (r'^80\s*m?\s*(h\b|hh|hurdles)', '80 Meter Hurdles'),     # middle-school sheets
    (r'^(100\s*m?\s*hh?|hh|high\s*hurdles|100\s*h(urdles)?|110\s*m?\s*(hh|h|hurdles)?)$', 'HH'),
    (r'^(300\s*m?\s*(lh|ih|h|hurd|hurdles)?|lh|ih|int\.?\s*hurdles)$', '300 Meter Hurdles'),
    (r'^(lj|lon[gh]\s*jump)', 'Long Jump'),
    (r'^(t\s*j\b|t(ri|ir)ple\s*ju)', 'Triple Jump'),          # 'Triple Jum p'
    (r'^2\s*mile', '3200 Meter Run'),
    (r'^mile(\s*run)?$', '1600 Meter Run'),              # 'Mile' on a 1600 m dual meet (Windham 5/7/2007)
    (r'^(h\s*j\b|high\s*j(u)?mp)', 'High Jump'),
    (r'^(pv|pole\s*va)', 'Pole Vault'),          # ('Pole Valult' on Cape 5/2/2008)
    (r'^(sp|shot(\s*put)?)', 'Shot Put'),
    (r'^(dis|disc|discus|dsc)', 'Discus'),
    (r'^(jav|javelin|jvl|jv$)', 'Javelin'),
    (r'^3200', '3200 Meter Run'),
    (r'^1600', '1600 Meter Run'),
    (r'^800', '800 Meter Run'),
    (r'^400', '400 Meter Dash'),
    (r'^200', '200 Meter Dash'),
    (r'^100\s*(m|meters?|dash)?$', '100 Meter Dash'),
]


def _clean(s):
    s = _html.unescape(re.sub(r'<[^>]+>', ' ', s))
    s = s.replace('�', ' ').replace('\xa0', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def event_of(label):
    lab = re.sub(r'(?<=\d)oo?(?![a-z])', lambda m: '0' * len(m.group()), label.strip().lower().rstrip(':.'))   # '3OO H' typed with letters O
    for pat, name in EVENTS:
        if re.search(pat, lab):
            return name
    return None


def fix_mark(tok, field):
    """A printed mark -> stored form, or None. Repairs the sheets' typing slips seen on them:
    '!4.3' (shift-1), '6"16.1' / '6;18.1' (colon), '6:18,1' (comma)."""
    t = tok.strip().rstrip('*').strip()
    if not t:
        return None
    t = re.sub(r'^!(?=\d)', '1', t)
    if field:
        m = FEET.match(t) or DASHMARK.match(t)
        if not m and field == 'throw':
            m = re.match(r'^(\d{2,3})\.(\d{1,2})$', t)     # 'Jav. 140.2' = 140'2" on these sheets
        if m:
            ft, inch = m.group(1), m.group(2) or '0'
            if float(inch or 0) >= 12:
                return None          # "132' 78": inches mistyped beyond reading
            if '.' in inch:
                a, b = inch.split('.')
                return f'{int(ft)}-{int(a or 0):02d}.{b.ljust(2, "0")}'
            return f'{int(ft)}-{int(inch):02d}'
        return None
    t = re.sub(r'^(\d{1,2})["; ](\d{2}(?:\.\d+)?)$', r'\1:\2', t)
    t = re.sub(r'^(\d{1,2}:\d{2}),(\d)$', r'\1.\2', t)
    return t if TIME.match(t) or re.fullmatch(r'\d{2}', t) else None


FIELD = {'Long Jump', 'Triple Jump', 'High Jump', 'Pole Vault', 'Shot Put', 'Discus', 'Javelin'}
THROW = {'Shot Put', 'Discus', 'Javelin'}
MARK_IN = re.compile(r"""(\d{1,3}\s*['`]\s*(?:\d{0,2}\.\d{1,2}|\d{0,2})\s*(?:"|'')?|\d{1,3}-\d{1,2}(?:\.\d{1,2})?"""
                     r"""|[!]?\d{1,3}(?:[:";]\d{2})?(?:[.,]\d{1,2})|\d{1,2}:\d{2}|\b\d{2}\b)""")
FRAC = {'1/2': '.5', '1/4': '.25', '3/4': '.75'}


FIELD_MIN_FT = {'Long Jump': 8, 'Triple Jump': 15, 'High Jump': 3, 'Pole Vault': 4, 'Shot Put': 10, 'Discus': 25,
                'Javelin': 25}


def plausible(ev, mk):
    """False for a mark no high-schooler makes in the event, i.e. a typing slip the sheet left
    ('BE 1.2' in a 110 hurdles, 'BE 5:32.6' in a 3200, "M 1' 10" in a long jump): no row rather than a wrong one."""
    if ev in FIELD_MIN_FT:
        return int(mk.split('-')[0]) >= FIELD_MIN_FT[ev]
    m = re.match(r'(?:4x)?(\d+) Meter', ev)
    if not m:
        return True
    dist = int(m.group(1)) * (4 if ev.startswith('4x') else 1)
    p = [float(x) for x in mk.split(':')]
    secs = p[0] * 60 + p[1] if len(p) == 2 else p[0]
    return secs >= dist / 10.2 if dist <= 400 else secs >= dist / 8.5


def split_cell(cell, field):
    """'D. Belanger B 19' 5' -> (who='D. Belanger B', mark='19-05', rest=''); the mark is the last mark-shaped run."""
    cell = re.sub(r'(?<!\w)!(?=\d)', '1', cell)                         # "!29' 6" (shift-1)
    cell = re.sub(r'''(\d)\s+([13]/[24])\s*(?=["']|$|\s)''', lambda m: m.group(1) + FRAC.get(m.group(2), ''), cell)
    if field:
        cell = re.sub(r"(\d{1,3});\s*(?=\d)", r"\1' ", cell)      # "19; 3" (shifted ' key)
        cell = re.sub(r'(\d)=(\d)', r'\1-\2', cell)                 # '107=10.5'
        cell = re.sub(r'(\d{2,3}),\s?(?=(?:\d{1,2})?(?:\.\d{1,2})?\s*$)(?=[\d.])', r"\1' ", cell)   # '38,8.5', '35,.5', '108,7' (Thornton 5/12/2004)
        cell = re.sub(r'(\d)\s+\.(\d)', r'\1.\2', cell)             # "40' 5 .75"
        cell = re.sub(r"(?<![\d'.])(\d{2,3})\s+(\d{1,2}(?:\.\d{1,2})?)\s*$", r"\1' \2", cell)   # 'Bennett K 32 1.25' (no foot mark)
    cell = re.sub(r'\s?\b([13])/4(?=\s*"?\s*$)', lambda m: '.25' if m.group(1) == '1' else '.75', cell)   # "37'1/4\"", "35'7 3/4 \""
    cell = re.sub(r'\s?\b1/2(?=\s*"?\s*$)', '.5', cell)
    cell = re.sub(r"([-'])\.(\d)", r'\g<1>0.\2', cell)    # 'Giddinge C 96-3/4' -> 96-.75 -> 96-0.75 (Noble girls 5/4/2009)
    cell = re.sub(r'(\d)\.\s+(\d)(?![\d:.])', r'\1.\2', cell)          # '5:18. 3', "28'10. 5" (wrapped cell)
    cell = re.sub(r'(:\d\d)\s+\.(\d)', r'\1.\2', cell)             # '11:07 .9'
    cell = re.sub(r'(\d:\d)\s(\d)(?![\d.:])', r'\1\2', cell)          # 'Shanessy-W 11:3 5' (wrapped cell)
    cell = re.sub(r'\b(\d{1,2}:\d{2}):(\d)\b', r'\1.\2', cell)        # '6:29:0'
    if not field:   # a time typed without its colon: 'SP-107.9' = 1:07.9, '515.7' = 5:15.7 (seconds part under 60)
        cell = re.sub(r'(?<![\d.:])(\d{1,2})([0-5]\d\.\d{1,2})(?![\d.:])', r'\1:\2', cell)
    cell = re.sub(r'\b(\d{2,3})\.(?=\s*$)', r'\1', cell)              # '55.'
    best = None
    for m in MARK_IN.finditer(cell):
        mk = fix_mark(m.group(1), field)
        if mk:
            best = (m, mk)
    if not best:
        return None
    m, mk = best
    who, post = cell[:m.start()].strip(), cell[m.end():].strip()
    if re.search(r'\d', who + ' ' + post):
        return None          # a mark the sheet mistyped beyond reading ('2:2.9'): no row rather than a guessed one
    return who, mk, post


def is_team(tok, codes):
    """A 'Surname, X' tail is a team when it fits one of the sheet's own team columns ('Mass.' ~ 'Ma', 'S' ~ 'Sc',
    'TA'); otherwise it is the first-name cut ('Barankvich, Ly', 'Coyne, La.')."""
    t = tok.rstrip('.').lower()
    if not t or not codes:
        return False
    return any(t == c or (len(t) >= 2 and (t.startswith(c) or c.startswith(t))) or (len(t) == 1 and c.startswith(t))
               for c in codes)


def who_list(who, codes=()):
    """'Moravick B/Mason TA' -> [('Moravick','B'),('Mason','TA')]; 'Tangney/tie' -> [('Tangney','')].
    codes: the sheet's team-column headers, lower-cased, to read 'Ibekilo, TA' / 'Smith, Mass' as name + team."""
    out = []
    mc = re.fullmatch(r"\s*([^,/&]+?),\s*([A-Z][A-Za-z.]{0,4})\s*,\s*", who)
    if mc:
        return [(mc.group(1).strip(), mc.group(2).rstrip('.'))]        # 'Polichronopolous, MW, 55.'
    who = re.sub(r'\s+-\s+|:', ' ', who).strip()                      # 'Cook - Y:' / 'Vogel: Y:' -> 'Cook Y'
    who = re.sub(r'([a-z])([A-Z]{1,3})$', r'\1 \2', who.strip())     # 'SchroeterTA' -> 'Schroeter TA'
    who = re.sub(r"([a-z.'])-([A-Z][A-Za-z]{0,2})$", r'\1 \2', who)    # 'Ciez-W', 'J.Pooler-N' (Windham 5/7/2007)
    for part in re.split(r'\s*(?:/|&|\band\b|(?<=\w)\s+tie\s+(?=\w))\s*', who):
        part = re.sub(r'-(?=\s|$)', ' ', TIE.sub(' ', part).replace('*', ' ')).strip(' ,;-')   # 'Bass- CE', '22.6*' record mark
        part = re.sub(r'([A-Za-z]{5,}) ([a-z]{1,2})\b', r'\1\2', part)   # a name wrapped in its cell: 'Chamberlai n', 'Foehrenba ch'
        if not part:
            continue
        toks = part.split()
        if ',' in part:
            mt = re.fullmatch(r'(.+?),\s*([A-Za-z][A-Za-z.]{0,5})', part.rstrip(', '))
            if mt and is_team(mt.group(2), codes):
                out.append((mt.group(1).strip(), mt.group(2).rstrip('.')))   # 'Ibekilo, TA', 'Smith, Mass'
                continue
            if len(toks) >= 3 and re.fullmatch(r'[A-Z]{2,3}', toks[-1]):
                out.append((' '.join(toks[:-1]), toks[-1]))   # 'Pierpont, J TA'
                continue
            out.append((part.rstrip(', '), ''))  # 'Barankvich, Ly' / 'Fisher, J': surname, first-name cut
            continue
        if len(toks) == 2 and re.fullmatch(r'[A-Z]\.', toks[0]):
            out.append((part, ''))      # 'E. Fisk': an initial and a surname, no code
            continue
        if len(toks) >= 2 and toks[-1].rstrip('.').lower() in codes:
            out.append((' '.join(toks[:-1]), toks[-1].rstrip('.')))   # 'Rich - Wells: 11.1' (a team column 'Wells')
            continue
        if len(toks) >= 2 and re.fullmatch(r'[A-Z][A-Za-z]{0,3}\.?', toks[-1]) and toks[-1] not in ('Jr', 'Jr.', 'II', 'III'):
            out.append((' '.join(toks[:-1]), toks[-1].rstrip('.')))
        else:
            out.append((part, ''))
    # 'Pendleton/Fitzgerald TA': one code after the last name of a tie covers every name without its own
    if len(out) > 1 and out[-1][1] and all(not c for _, c in out[:-1]):
        out = [(n, out[-1][1]) for n, _ in out]
    return out


class ExcelGridParser(BaseParser):

    @staticmethod
    def rows_of(text):
        rows = []
        for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', text, re.S | re.I):
            cells = [_clean(c) for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', tr, re.S | re.I)]
            rows.append(cells)
        return rows

    @classmethod
    def header_at(cls, rows):
        for i, r in enumerate(rows):
            if len(r) >= 4 and PLACE.match(r[1] or '') and PLACE.match(r[2] or '') and PLACE.match(r[3] or ''):
                return i
        return None

    @classmethod
    def matches(cls, text):
        if '<tr' not in text[:200000].lower():
            return False
        rows = cls.rows_of(text)
        h = cls.header_at(rows)
        if h is None:
            return False
        evrows = [r for r in rows[h + 1:] if r and event_of(r[0])]
        if len(evrows) < 5:
            return False
        labels = ' | '.join((r[0] or '') for r in rows[h + 1:] if r)
        head = ' '.join(' '.join(r) for r in rows[:h + 1])
        if re.search(r'\b(dmr|shuttle|4\s*x\s*1600|medley|\d+\s*mr)\b', labels, re.I):
            return False    # relay carnival: field events are team sums
        if re.search(r'\brelays\b', head, re.I):
            # 'Relays' over a points column ('6-4-2', So. Portland 5/4/2009) is a dual meet when its field events print
            # names over a mark row; a relay carnival prints 'Scar 44' 7' team sums
            field = [r for r in evrows if event_of(r[0]) in FIELD | THROW]
            if not field or sum(1 for r in field if any(re.search(r'\d', c or '') for c in r[1:4])) > len(field) / 2:
                return False
        # a relay carnival prints team codes only, even in the field events (team totals): not this layout
        named = total = 0
        for r in evrows:
            if 'Relay' in event_of(r[0]):
                continue
            for c in r[1:7]:
                if (c or '').strip():
                    total += 1
                    named += bool(re.search(r'[A-Za-z][a-z]{2,}', re.sub(r'\b(tie|and)\b', '', c)))
        return total > 0 and named >= 0.6 * total

    def parse(self, text, meet_url, season_type):
        rows = self.rows_of(text)
        h = self.header_at(rows)
        empty = {'events': [], 'date': None, 'meet_name': None, 'team_rankings': []}
        if h is None:
            return empty
        hdr = rows[h]
        nplace = 1 + max(i for i, c in enumerate(hdr) if PLACE.match(c or ''))
        teamcols = tuple(c.strip().lower().rstrip('.') for c in hdr[nplace:]
                         if c and re.fullmatch(r'[A-Za-z][A-Za-z.]{0,19}', c.strip()))
        # and a comma tail the sheet prints three times or more ('Perruzzi, Cape', 'Stanley, Cape') is a team too
        tails = collections.Counter(t.lower() for r in rows[h + 1:] for c in r[1:nplace]
                                    for t in re.findall(r',\s*([A-Z][A-Za-z]{2,})\b', c or ''))
        teamcols += tuple(t for t, n in tails.items() if n >= 3 and t not in teamcols)
        flat =' '.join(' '.join(r) for r in rows)
        low = (meet_url or '').lower()
        labels = ' | '.join((r[0] or '').lower() for r in rows[h + 1:] if r)
        b_, g_ = re.search(r'\bboys?\b', flat, re.I), re.search(r'\bgirls?\b', flat, re.I)
        if bool(b_) != bool(g_):
            gender = 'Boys' if b_ else 'Girls'      # the sheet says which (a boys' sheet may label '100 Hurdles')
        elif re.search(r'girls', low) != re.search(r'boys', low) and re.search(r'girls|boys', low):
            gender = 'Girls' if 'girls' in low else 'Boys'   # 'noblegirls_may4' labels its hurdles '110 HH'
        elif re.search(r'(^| \| )100\s*m?\s*(hh|h\b|hurdles)', labels) and not re.search(r'(^| \| )110', labels):
            gender = 'Girls'      # 100 m hurdles: a girls' sheet
        elif re.search(r'(^| \| )110', labels):
            gender = 'Boys'
        elif re.search(r'\bgirls?\b', flat[:3000], re.I) and not re.search(r'\bboys?\b', flat[:3000], re.I):
            gender = 'Girls'
        elif re.search(r'\bboys?\b', flat, re.I) and not re.search(r'\bgirls?\b', flat, re.I):
            gender = 'Boys'
        elif re.search(r'girl|\dg\b|g\.htm|_g\b', low):
            gender = 'Girls'
        elif re.search(r'boy|\db\b|b\.htm|_b\b', low):
            gender = 'Boys'
        else:
            gender = 'Girls' if re.search(r'\bgirls?\b', flat, re.I) else 'Boys'
        # a sheet with both halves: the boys' events, then a row 'Girls', then the same events again (or the reverse)
        GDIV = re.compile(r'\s*(boys?|girls?)\s*', re.I)
        divs = [r[0] for r in rows[h + 1:] if r and GDIV.fullmatch(r[0] or '')]
        if divs:
            gender = 'Boys' if divs[0].lower().startswith('g') else 'Girls'
        events = []
        i = h + 1
        while i < len(rows):
            r = rows[i]
            if r and GDIV.fullmatch(r[0] or ''):
                gender = 'Boys' if r[0].strip().lower().startswith('b') else 'Girls'
                i += 1
                continue
            ev = event_of(r[0]) if r else None
            if not ev:
                i += 1
                continue
            if ev == 'HH':
                ev = '100 Meter Hurdles' if gender == 'Girls' else '110 Meter Hurdles'
            amb = re.fullmatch(r'\s*(3200|1600|800|400)\s*r\s*', (r[0] or '').lower())
            if amb:
                # 'N R' is a relay on TAACI sheets ('Manchester 3:36.1') but a run on others ('1600 R | Rice TA 5:22')
                pres = [split_cell(c, False) for c in r[1:nplace] if c]
                multi = sum(1 for p in pres if p and len(p[0].split()) >= 2)
                if pres and multi >= len([p for p in pres if p]) / 2:
                    ev = {'3200': '3200 Meter Run', '1600': '1600 Meter Run', '800': '800 Meter Run',
                          '400': '400 Meter Dash'}[amb.group(1)]
            field = 'throw' if ev in THROW else ev in FIELD
            relay = 'Relay' in ev
            cells = (r + [''] * nplace)[1:nplace]
            for k in range(len(cells) - 1):
                # a 'tie' typed across two cells: 'Clemmer/t' | 'ie/Aubert' (Windham 5/13/2009)
                a, b = cells[k] or '', cells[k + 1] or ''
                if re.search(r'/\s*t$', a, re.I) and re.match(r'ie\s*/', b, re.I):
                    cells[k], cells[k + 1] = re.sub(r'/\s*t$', '', a, flags=re.I), 'tie/' + b.split('/', 1)[1]
            nxt = rows[i + 1] if i + 1 < len(rows) else []
            two_row = bool(nxt) and (MARKROW.match(nxt[0] or '') or (not (nxt[0] or '').strip() and not event_of(nxt[0] or '')
                                     and not any(split_cell(c, field) for c in cells if c)
                                     and any(split_cell(c, field) for c in nxt[1:nplace] if c)))
            results = []
            if two_row:
                mcells = (nxt + [''] * nplace)[1:nplace]
                for k, (who, mc) in enumerate(zip(cells, mcells)):
                    sp = split_cell(mc, field) if mc else None
                    if not sp:
                        continue
                    pre, mk, post = sp
                    codes = [c.strip('-') for c in re.split(r'[\s/]+', (pre + ' ' + post).strip()) if c.strip('-') and not TIE.fullmatch(c.strip('-'))]
                    if relay:
                        team = who.strip() or (codes[0] if codes else '')
                        if team:
                            results.append({'place': k + 1, 'school': team, 'result': mk, 'athletes': [], 'type': 'Finals'})
                        continue
                    # the team sits in the mark row ('M 17' 0' under 'Smith, M') or, with a bare mark row, in the
                    # name cell ('Lu, Fal' over '15.9')
                    wl = who_list(who) if codes else who_list(who, teamcols)
                    # with the teams in the mark row, a short last word in the name cell is part of the name ('Vam Damm')
                    low = [c.lower().rstrip('.') for c in codes]
                    people = [f'{n} {c}' if c and codes and c.lower() not in low else n for n, c in wl]
                    if codes and len(people) == 1 and not is_team(who.split(',')[-1].strip(), teamcols) and re.fullmatch(r'\s*[A-Z][A-Za-z ]{2,},[A-Z][A-Za-z ]{2,}', who):
                        # a tie typed 'Broder,Soul e' over 'Mca 14.5 SP' (So. Portland 5/2/2007)
                        people = [re.sub(r'\s+', '', p) for p in who.split(',')]
                    for j, name in enumerate(people):
                        code = codes[j] if j < len(codes) else (codes[-1] if codes else (wl[j][1] if j < len(wl) else ''))
                        results.append({'place': k + 1, 'athlete': name, 'school': code or 'Unknown', 'result': mk,
                                        'grade': '', 'type': 'Finals'})
                i += 2
            else:
                subcells = []
                for k, c0 in enumerate(cells):
                    # a tie printed as two entries in one cell: '(t) Sorrell N- 11.3, Amerman N- 11.3' (Noble 5/13/2009)
                    if c0 and len(MARK_IN.findall(c0)) >= 2 and re.search(r'\d\s*,\s*\D', c0):
                        subcells += [(k, p) for p in re.split(r'(?<=\d)\s*,\s*(?=\D)', c0)]
                    else:
                        subcells.append((k, c0))
                for k, c in subcells:
                    sp = split_cell(c, field) if c else None
                    if not sp:
                        continue
                    who, mk, post = sp
                    who = (who + ' ' + post).strip() if post and not TIE.fullmatch(post) else who
                    if relay:
                        team = re.sub(r'\s*[-:]+\s*$', '', TIE.sub(' ', who)).strip()
                        if team:
                            results.append({'place': k + 1, 'school': team, 'result': mk, 'athletes': [], 'type': 'Finals'})
                        continue
                    bare = TIE.sub(' ', who).strip(' .-:')
                    if re.fullmatch(r'[A-Z][A-Za-z]{0,2}', bare):
                        # the sheet prints only the team ('C 2:53.0'): an unnamed placer, kept nameless
                        results.append({'place': k + 1, 'athlete': '', 'school': bare, 'result': mk,
                                        'grade': '', 'type': 'Finals'})
                        continue
                    for name, code in who_list(who, teamcols):
                        results.append({'place': k + 1, 'athlete': name, 'school': code or 'Unknown', 'result': mk,
                                        'grade': '', 'type': 'Finals'})
                i += 1
            results = [r for r in results if plausible(ev, r['result'])]
            if results:
                prev = next((e for e in events if e['event'] == ev and e['gender'] == gender), None)
                if prev:
                    prev['results'].extend(results)
                else:
                    events.append({'event': ev, 'gender': gender, 'is_relay': relay, 'results': results})
        date = None
        m = re.search(r'\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b', flat)
        if m:
            mm, dd, yy = m.groups()
            yy = yy if len(yy) == 4 else '20' + yy
            date = f'{yy}-{int(mm):02d}-{int(dd):02d}'
        return {'events': events, 'date': date, 'meet_name': None, 'team_rankings': []}
