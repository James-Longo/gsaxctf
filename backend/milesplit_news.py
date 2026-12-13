"""Newspaper summaries posted on MileSplit as a meet's results: one event per line,

    Yarmouth 37, Deering 65, Gray-New Gloucester 96
    High jump 1. Nguyen (D) 5-8; 2. Davis (Y) 5-8; 3. Saucier (D) 5-6.
    3,200 relay 1. Yarmouth, 9:04; 2. Deering, 9:08.

Schools are codes read off the score line. The race walk prints no distance: at a
high-school outdoor meet it is the 1600 m walk (event_canon), elsewhere it is not stored; a mark that cannot be read, or that beats the winner's by a tenth, is left out and noted.
"""
import re

from backend.event_canon import canonical_event

EVENT = re.compile(r"(?i)^\s*(?P<ev>(?:[348],?[02]00|1,?600|[148]00|200|100|110|300|long|high|triple|pole|shot|discus|javelin|race ?walk)"
                   r"(?:[ -]*(?:relay|hurdles|jump|vault|put|walk))?)\s*:?\s+1[.,]\s*(?P<rest>\S.*)$")
NAMES = {'100': '100 Meter Dash', '200': '200 Meter Dash', '400': '400 Meter Dash', '800': '800 Meter Run', '1600': '1600 Meter Run',
         '3200': '3200 Meter Run', '100 hurdles': None, '110 hurdles': None, '300 hurdles': '300 Meter Hurdles', '400 relay': '4x100 Meter Relay',
         '1600 relay': '4x400 Meter Relay', '3200 relay': '4x800 Meter Relay', 'long jump': 'Long Jump', 'high jump': 'High Jump',
         'triple jump': 'Triple Jump', 'pole vault': 'Pole Vault', 'shot put': 'Shot Put', 'shot': 'Shot Put', 'discus': 'Discus Throw', 'javelin': 'Javelin Throw'}


def is_news(t):
    return sum(1 for l in t.split('\n') if EVENT.match(l) and ';' in l) >= 6


def _event(raw, gender):
    k = re.sub(r'\s+', ' ', raw.lower().replace(',', '').replace('-', ' ')).strip()
    if k in ('100 hurdles', '110 hurdles'): return '110 Meter Hurdles' if gender == 'Boys' else '100 Meter Hurdles'
    return NAMES.get(k)


def _mark(s, ev):
    """The printed mark as a time or distance, or None when it cannot be read."""
    s = s.strip().rstrip('.').replace('"', ':').replace(';', ':')
    if re.search('Jump|Vault|Put|Throw', ev):
        m = re.fullmatch(r"(\d{1,3})-(\d{1,2}(?:\.\d+)?)(?: (\d)/(\d))?", s)
        if not m or float(m.group(2)) >= 12: return None
        inch = float(m.group(2)) + (int(m.group(3)) / int(m.group(4)) if m.group(3) else 0)
        return '%s-%05.2f' % (m.group(1), inch)
    if re.match('(100|110|200|300) ', ev): s = re.sub(r'^(\d\d)[-:](\d{1,2})$', r'\1.\2', s)
    elif ev.startswith('400 '): s = re.sub(r'^1(\d\d\.\d+)$', r'1:\1', s)
    elif not ev.startswith('4x1'): s = re.sub(r'^(\d{1,2})\.(\d\d)$', r'\1:\2', s)
    if not re.fullmatch(r'(?:\d{1,2}:)?\d\d(?:\.\d{1,2})?', s): return None
    if re.match('(800|1600|3200|4x4|4x8)', ev) and ':' not in s: return None
    return s


def _val(m):
    if '-' in m: a, b = m.split('-'); return -(int(a) * 12 + float(b))   # (so that less is better, as for times)
    x = 0.0
    for p in m.split(':'): x = x * 60 + float(p)
    return x


def parse(t, gender, season=None, level=None):
    """(events, unread): the summary's events in milesplit.py's form, and what it could not read.
    `season` and `level` ('ms' for a middle-school meet) decide what a walk with no distance is."""
    L = [l.strip() for l in t.split('\n') if l.strip()]
    schools = []
    for l in L[:6]:
        p = re.findall(r"([A-Z][A-Za-z .'-]+?)\s+\d+(?:\.\d+)?(?=\s*(?:,|$))", l)
        if len(p) >= 2 and not EVENT.match(l): schools = p; break

    def look(c):
        k = re.sub(r'[^a-z]', '', c.lower())
        if not k: return []
        out = [s for s in schools if re.sub(r'[^a-z]', '', s.lower()).startswith(k) or ''.join(w[0] for w in re.split(r'[ -]+', s)).lower() == k]
        if not out and len(k) > 3: out = [s for s in schools if re.sub(r'[^a-z]', '', re.split(r'[ -]', s)[0].lower()) == re.sub(r'[^a-z]', '', re.split(r'[ -]', c)[0].lower())]
        return out
    rows, unread = [], []
    for l in L:
        m = EVENT.match(l)
        if not m: continue
        if re.match('(?i)race', m.group('ev')):   # a walk printed with no distance: the 1600 m walk at a high-school outdoor meet (event_canon)
            cw = canonical_event(m.group('ev'), gender, season=season, level=level)
            if not cw: unread.append('race walk (no distance printed)'); continue
            ev = cw[1]
        else: ev = _event(m.group('ev'), gender)
        relay = bool(ev) and 'Relay' in ev
        if not ev: unread.append(l[:60]); continue
        out, place = [], 1
        # ("2;18": a semicolon typed inside a time does not end the entry)
        for n, seg in enumerate(re.split(r'(?<!\d);(?=\s)|(?<=\d);(?=\s)', m.group('rest'))):
            g = re.match(r'\s*(\d)[.,]\s*(.*)$', seg) if n else None
            place, seg = (int(g.group(1)), g.group(2)) if g else (place + 1 if n else 1, seg)
            q = re.search(r"[ ,)]\s*(\d[\d:.;\"-]*(?: \d/\d)?)\.?\s*$", seg)
            mk = _mark(q.group(1), ev) if q else None
            if not mk: unread.append(f'{ev}: {seg.strip()[:50]}'); continue
            who = seg[:q.start(1)].strip(' ,')
            if relay: out.append((place, None, who, mk)); continue
            pairs = re.findall(r"([A-Z][^(),;]*?)\s*\(([^)]*)\)", re.sub(r'\band\b', ',', who)) or [(who, '')]
            out += [(place, a.strip(), c.strip(), mk) for a, c in pairs]
        best = _val(out[0][3]) if out and out[0][0] == 1 else None
        keep = []
        for o in out:
            if best is not None and _val(o[3]) < best * (1.1 if best < 0 else 0.9): unread.append(f'{ev}: {o[1] or o[2]} {o[3]} (better than the winner)')
            elif o[1] and re.match('(?i)unknown', o[1]): unread.append(f'{ev}: {o[1]} {o[3]}')
            else: keep.append(o)
        rows.append((ev, relay, keep))
    known = {}   # surname -> school, where the code is plain: "Little (M)" beside "Little (Mar)" with McAuley and Marshwood both there
    for ev, relay, out in rows:
        for _, a, c, _ in out:
            if a and len(look(c)) == 1: known.setdefault(a.split()[-1], set()).add(look(c)[0])
    events = []
    for ev, relay, out in rows:
        res = []
        for p, a, c, mk in out:
            f = look(c); sc = f[0] if len(f) == 1 else next(iter(known[a.split()[-1]])) if a and len(known.get(a.split()[-1], ())) == 1 else c
            if not sc: unread.append(f'{ev}: {a} {mk} (no school)'); continue
            if relay: res.append({'place': p, 'school': sc, 'result': mk, 'athletes': [], 'type': 'Finals'})
            else: res.append({'place': p, 'athlete': a, 'school': sc, 'grade': '', 'result': mk, 'type': 'Finals'})
        if res: events.append({'event': f'{gender} {ev}', 'gender': gender, 'is_relay': relay, 'results': res})
    return events, unread
