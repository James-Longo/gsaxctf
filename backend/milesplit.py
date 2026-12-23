"""MileSplit meet reader for meets missing from sub5 (docs/agents/missing-meets.md).

usage: python3 -m backend.milesplit list <year> <Indoor|Outdoor|XC>
       python3 -m backend.milesplit info <slug>
       python3 -m backend.milesplit write <slug> <year> <Indoor|Outdoor|XC>

<slug> is the meet's MileSplit id-name ("209365-pvc-hampden-..."). One request
at a time with a 3 s pause; pages are cached in backend/data/milesplit_cache.
`write` makes parsed_results/<year>/<season>/ms-<name>.json (parser
milesplit-manual). `list` reads the season's meet list (every page) into
backend/data/meet_listings/milesplit-<year>-<season>.json for the meet
ledger (backend/meet_ledger.py); `kind` is a first guess from the name
(hs, ms, youth, college, open) for the reader to correct.
Env: MS_STAGE=<dir> writes under <dir>/<year>/<season>/ (staging), MSHOST=ny.milesplit.com for meets hosted on another state subdomain, EXCLUDE=<result file ids> skips files (a meet page listing another meet's file), CANON=1 expands school abbreviations/mascots, MASC="Tigers=Biddeford High
School;..." maps a meet's mascots, CLASSFILES=1 tags events by class file.
Cross country (season XC) goes through parse_xc_any: Meet Manager "NAME YR TEAM MARK H#" sheets, Hy-Tek
"Event n" sheets, RaceTab, Run In A Race, tab sheets (Calais, Machias, Mount Abram, ELHS); team scores read with
scorer places, team_place filled from printed points or rebuilt from the scores; ABBR="YARM=Yarmouth High School;..."
maps team abbreviations; truncated school names are completed from the school catalog.
Also read: tab sheets that indent every row or leave empty cells between columns (SMAA Relays, Mt. Blue Relays), Place/Score/Team Name tables without a "Team Scores" title (Run In A Race, no grade column), Pine Tree / Five K Sport "TmPl" sheets with or without a gender column, Hy-Tek team blocks printed under the next header or split across pages. A second meet with the same name gets "-<date>" in its file name.
Oct 2026 queue pass: race titles with level/class/division prefixes and typed slips ("Junior High Boys",
"Division 1  Varsity Boys", "Class B Boys", "Varsrity", "Boyss", "Mens 3,000 Meters"), titles without a
distance and Hy-Tek "Mixed" events split under "Results - Women/Men" (read only when the strict read finds
nothing), RunScore / Five K Sport / SparkFlashGap sheets under an "=====" ruler (rows cut at the ruler when a
name fills its column), Run In A Race "Time [Pace] Year|Grade|Age Team", loose tab sheets, Andy Valley
"Individual Results" and "PLACE SCORE FINISHER" sheets, "1 Name (School) 22:57" lists; tight columns (a
school one space before the time, a name one space before the year), record flags ("14:24.01R"), RaceTab
2008 "24:02:00" (mm:ss:hh), "14.55" for 14:55; relay events, all-classes "Combined" lists, class re-rankings
of a race posted in another file, a list merging two races by place, and team blocks of another meet are
not stored as races / scores. Per-meet school codes come from backend/data/milesplit_codes.json.
A sheet dated another year than MileSplit's listing is flagged (date_conflict).
Nov 2026: a raw page whose sheet sits straight in the results div (no <pre>, or an unclosed "<pre") is read from that
div; such pages were once noted "no text" though plain requests return them; team rows ending in "-" (a team
without a sixth/seventh runner) are kept.
Reads Hy-Tek fixed-width, tab-delimited, RaceTab and "Last, First" layouts; a
new layout prints NO EVENTS or ROW? on stderr.
"""
import sys, re, json, html, time, subprocess, os
import datetime as dt
from backend import milesplit_news
from collections import defaultdict


def same_runner(a, b):
    """Two lowercased, sorted-word names are one runner when each word is a word or the
    cut-off start of a word of the other and they share a whole word of 3+ letters (the
    Hy-Tek file of a meet prints "Gerding-Shaw, Dam" where MileSplit's sheet has Damion)."""
    if a == b: return True
    wa, wb = a.split(), b.split()
    return bool(wa and wb and any(w in wb and len(w) >= 3 for w in wa)
                and all(any(v.startswith(w) or w.startswith(v) for v in wb) for w in wa)
                and all(any(v.startswith(w) or w.startswith(v) for v in wa) for w in wb))
BASE = os.path.dirname(os.path.abspath(__file__))
SP = os.path.join(BASE, 'data', 'milesplit_cache') + '/'
os.makedirs(SP, exist_ok=True)
UA = 'Mozilla/5.0'
HOST = os.environ.get('MSHOST', 'me.milesplit.com')
UNP=[]
def note(tag,ln):
    print(tag,repr(ln),file=sys.stderr)
    if re.match(r'\s*(\d+|--+)[\s\t]',ln): UNP.append(ln.strip())
def get(url, cache):
    p = SP + cache
    if os.path.exists(p): return open(p).read()
    if os.environ.get('MS_OFFLINE'): raise SystemExit('not cached (MS_OFFLINE): %s' % url)   # re-reads of cached meets never fetch
    time.sleep(3)
    r = subprocess.run(['curl','-s','-L','--max-redirs','2','-m','40','-A',UA,'-w','\n%{http_code}',url],capture_output=True)   # -L: a renamed meet's slug redirects
    try: out = r.stdout.decode('utf-8')
    except UnicodeDecodeError: out = r.stdout.decode('cp1252', errors='replace')   # old pages saved from Word
    body, code = out.rsplit('\n',1)
    if code != '200': raise SystemExit('HTTP %s for %s' % (code,url))
    open(p,'w').write(body); return body
def meetinfo(slug):
    h = get('https://%s/meets/%s/results' % (HOST, slug), slug+'.html')
    date = re.search(r'"startDate": "([\d-]+)"', h)
    files = re.search(r'meetResultFiles = (\[.*?\]);', h)
    title = re.search(r'<title>(.*?)</title>', h, re.S).group(1).strip()
    if not files:
        ids=sorted(set(re.findall(r'results/(\d+)(?:/raw|\?type=formatted)',h)))   # older pages list the other files only in the results dropdown
        nm={i:html.unescape(n).strip() for i,n in re.findall(r'results/(\d+)\?type=formatted"[^>]*>\s*([^<]+?)\s*</option>',h)}
        files=[{'id':int(i),'name':nm.get(i,'Results'),'isMeetPro':0} for i in ids]
    return (date.group(1) if date else None), (json.loads(files.group(1)) if hasattr(files,'group') else files), html.unescape(title), h
MARK = r"[xXjJ]?(?:\d+:)?\d+(?:\.\d+)?[a-zA-Z]?|[xXjJ]?\d+-\d+(?:\.\d+)?[a-zA-Z]?|[xX]?(?:DQ|DNF|DNS|NH|FOUL|FAIL|ND|NT|SCR|DNQ|FS)"
STAT = {'DQ','DNF','NH','FOUL','FAIL','ND','NT','DNQ','FS'}   # (FS: a false start; the mark before it is the seed)
HMS = r'(\d{1,2}):(\d\d):(\d\d)'   # a track time typed h:mm:ss for mm:ss.hh ("11:22:00" = 11:22.00, "1:03:00" in a 400 = 1:03.00)
FIELD_EV = re.compile(r'(?i)jump|vault|put|throw|shot|discus|javelin|hammer|weight')

def clean_mark(m):
    m = re.sub(r'^[xXjJ](?=\d)','',m)
    m = re.sub(r'(?<=\d)[FR]$', '', m)   # meet/facility record flag
    m = re.sub(r'(?<=\d\.\d)[hH]$', '', m)   # hand time "5.4h" (Triple C festival 2016)
    m = re.sub(r'^[xX](?=[A-Z]{2})','',m)
    if m in STAT: return m
    if re.fullmatch(r'.*\d[qQ]', m): m = m[:-1]
    return m
def norm_event(name):
    name = re.sub(r'\s+',' ',name).strip()
    name = re.sub(r'(\d)\s*[mM]\b',r'\1 Meter',name)
    name = re.sub(r'\bMeters\b','Meter',name)
    name = re.sub(r'^(Discus|Javelin)$',r'\1 Throw',name)
    name = re.sub(r'\b(Hurdles) HURDLES$',r'\1',name)
    name = re.sub(r'((?:High|Long|Triple) Jump|Pole Vault|Shot Put|(?:Discus|Javelin) Throw) Relay$',r'\1',name)  # individual marks in a relays carnival
    name = re.sub(r'\s*(Finals?|Prelims?|Final|Timed Finals)$','',name)
    return name
def parse(text):
    text = re.sub(r'\A(\s*)irls (?=\S.*\n\s*=+\s*\n)', r'\1Girls ', text)   # a paste that lost its first letter (Lisbon 2017): the whole first race went unread
    if not re.search(r'(?m)^\s*(?:=+\s*$|Event\s+\d)', text):
        # Meet Manager's plain print (MVC 2003): no "Event n" and no rulers, the title right above its column header
        text, plain = re.subn(r'(?m)^((?:Boys|Girls|Men|Women) \S.*)\n(?:[ \t]*\n)*(?=[ \t]+(?:Name|School|Team)[ \t].*(?:Finals|Prelims))', r'\1\n====\n', text)
        if plain:   # its rows without a place: " --- Lincoln, Corey    Wiscasset High School    DQ"
            text = re.sub(r'(?m)^( +)---(?= \S)', r'\1 --', text)
    lines = text.split('\n')
    events = []; rankings = []
    cur = None; sec = 'Finals'; mode = None; hdr = None; i = 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r'\s*Event\s+\d+\s+(.*?)\s*$', ln)
        nx = i+1
        while nx < len(lines) and nx < i+3 and not lines[nx].strip(): nx += 1   # a blank line before the ruler (2014 Almquist, Southern Maine MS)
        if nx < len(lines) and re.fullmatch(r'\s*(Finals|Prelims|Preliminaries)\s*', lines[nx]) and nx+1 < len(lines) and re.match(r'\s*=+\s*$', lines[nx+1]):
            nx += 1   # MileSplit's own sheet: "Girls 55 meter Hurdles" / "Finals" / ruler / "NAME  YR  TEAM  MARK  H#  WIND"
        if not m and nx < len(lines) and re.match(r'\s*=+\s*$',lines[nx]) and re.match(r'\s*(Varsity\s+|Middle School\s+|[5-8]th Grade\s+(?=(?:Boys|Girls)\s)|(?:Junior|Senior|Intermediate|Open|Jr|Int|Sr|JUNIOR|SENIOR|INTERMEDIATE|OPEN|JR|INT|SR)\.?\s+(?=(?:Boys|Girls)\s))?(Boys|Girls|Men|Women|Mixed)\s+\S',ln) and 'Team Rank' not in ln and 'Team Scores' not in ln and not re.match(r'\s*JV\s',ln): m = re.match(r'\s*(?:Varsity\s+|Middle School\s+)?(.*?)\s*$', ln)
        if not m and nx < len(lines) and re.match(r'\s*=+\s*$', lines[nx]):
            # a combined-event leg: "Indoor Pentathlon: #5 Boys 1000 Meter Run Indoor Pentathlon"
            # (USM Relays 2014) -> "Boys Indoor Pentathlon: 1000 Meter Run"
            ml = re.match(r'\s*((?:Indoor\s+|Outdoor\s+)?(?:Triathlon|Pentathlon|Heptathlon|Decathlon)\s*:\s*#\s*\d+\s+.*?)\s*$', ln, re.I)
            gl = ml and re.search(r'\b(Boys|Girls|Men|Women)\b', ml.group(1))
            if gl:
                from backend.parser import multi_event_name
                mn = multi_event_name(ml.group(1))
                if mn and not mn[1]:
                    m = re.match(r'(.*)', f'{gl.group(1)} {mn[0]}')
        if m:
            nm = m.group(1)
            # RaceTab MS sheets lead with the division: "Senior Girls 40 Yard Dash", "Junior Boys 40 Yard Dash
            # Prelims" (Triple C 2018) -> "Girls 40 Yard Dash Senior Division", prelim rows typed Prelims
            # SMMSAC 2017 abbreviates: "Jr Girls 600 Yard Run", "Int Boys 440 Yard Dash"; 2012 adds a period: "Jr. Girls 600 Yard Run"
            # SMMSAC 2011 divides by grade: "8th Grade Boys 300 Yard Dash Finals", "6th Grade Girls 40 Yard Dash Semis"
            dv = re.fullmatch(r'(Junior|Senior|Intermediate|Open|Jr|Int|Sr|JUNIOR|SENIOR|INTERMEDIATE|OPEN|JR|INT|SR|[5-8]th Grade)\.?\s+(Boys|Girls)\s+(.*?)(?:\s+(Prelims|Semis|Finals))?', nm.strip())
            if dv:
                d1 = {'Jr': 'Junior', 'Int': 'Intermediate', 'Sr': 'Senior'}.get(dv.group(1).title(), dv.group(1).title())   # SMMSAC 2013 prints 'SR Boys Shot Put'
                if 'Grade' in dv.group(1): d1 = dv.group(1)
                nm = f'{dv.group(2)} {dv.group(3)} {d1} Division'
            g = re.match(r'(Boys|Girls|Men|Women|Mixed)\s+(.*)', nm)
            gender = {'Boys':'Boys','Men':'Boys','Girls':'Girls','Women':'Girls','Mixed':'Mixed'}[g.group(1)] if g else ''
            ev = g.group(2) if g else nm
            ev = re.sub(r'\bRace Walk\b','Race Walk',ev)
            ud = re.fullmatch(r'(JR|INT|SR|OPEN)\s+(BOYS|GIRLS)', ev.strip())
            if ud:   # "Girls  JR GIRLS": an event with no name (GPC/SMMSAC MS relays, 2024 and 2026)
                if ud.group(1) == 'OPEN':
                    note('UNTITLED', ln); cur = None; i += 1; continue
                # the same sheets name them when they do: JR and INT run the 4x140yd, SR the 4x210yd
                # ("Girls  JR 4x140yd Relay GIRLS", 2025); kept only if every row is a team with a time
                # in that relay's range (checked at the end)
                leg = '4x210yd' if ud.group(1) == 'SR' else '4x140yd'
                cur = {'event': f'{gender} {leg} Relay {ud.group(1)} {ud.group(2)}', 'gender': gender,
                       'is_relay': False, 'results': [], '_untitled': leg}   # read as individual rows: the NAME column must be blank
                events.append(cur); sec = 'Finals'; hdr = None; i += 1; continue
            cur = {'event': (gender+' '+norm_event(ev)).strip(), 'gender': gender,
                   'is_relay': bool(re.search(r'Relay|Medley|Shuttle|Carousel|\dx\d',ev)), 'results': []}
            events.append(cur); sec='Prelims' if dv and dv.group(4) in ('Prelims', 'Semis') else 'Finals'; hdr=None; i+=1; continue
        if re.match(r'\s*Mixed Team Scores\s*$',ln): cur=None; i+=1; continue   # a mixed relay's team points (Kennebunk 2024): not a race, not stored
        mts=re.match(r'\s*(?:[5-8]th Grade\s+|Middle School\s+|Varsity\s+|Open\s+)?(Female|Male|Women|Men|Girls|Boys)\s+(?:[A-Za-z]+\s+(?:DIVISION|BOYS|GIRLS|Division)\s+|[5-8]th\s+[Gg]rade\s+)?Team Scores',ln)   # "Girls JR DIVISION  Team Scores" (WMC 2026), "Boys JR BOYS  Team Scores" (GPC/SMMSAC MS 2026), "Men 6th grade Team Scores" (SMAA MS 2024-26)
        if mts:
            g='Girls' if mts.group(1) in ('Female','Women','Girls') else 'Boys'
            teams=[]; i+=1
            while i<len(lines) and not re.match(r'\s*(?:[5-8]th Grade\s+|Middle School\s+|Varsity\s+|Open\s+|JV\s+)?(Female|Male|Women|Men|Girls|Boys)\s',lines[i]):
                tm=re.match(r'\s*(\d+)\s+(\S.*?)\s{2,}(\d+(?:\.\d+)?)(?:\s+\d+(?:\.\d+)?){7}\s*$',lines[i])   # "Pts Spr Dst Hrd Rel Thr Jmp Oth": the points, then their split by event group (CAL 2016)
                if not tm: tm=re.match(r'\s*(\d+)\s+(.*?)\s+[A-Z&]{2,5}\s+(\d+(?:\s*\.\s*\d+)?)\s*$',lines[i])
                if tm:
                    sc=float(tm.group(3).replace(' ','')); teams.append({'rank':int(tm.group(1)),'team':tm.group(2).strip(),'score':int(sc) if sc==int(sc) else sc}); i+=1; continue
                tm=re.match(r'\s*(\d+)\s+(.+?)(?:\s{2,}[A-Z&. -]{2,12})?\s{2,}(\d+(?:\.\d+)?)\s*$',lines[i])
                if tm:
                    sc=float(tm.group(3)); teams.append({'rank':int(tm.group(1)),'team':tm.group(2).strip(),'score':int(sc) if sc==int(sc) else sc})
                i+=1
            rankings.append({'gender':g,'teams':teams}); cur=None; continue
        if re.search(r'Team Rankings', ln):
            g = 'Boys' if re.search(r'\bMen\b|Boys',ln) else ('Girls' if re.search(r'Women|Girls',ln) else '')
            teams=[]; i+=1
            while i < len(lines) and (not lines[i].strip() or re.match(r'\s*=+\s*$',lines[i]) or re.search(r'\d+\)',lines[i])):
                for mm in re.finditer(r'(\d+)\)\s+(.*?)\s+(\d+(?:\.\d+)?)(?=\s{2,}\d+\)|\s*$)', lines[i]):
                    sc=float(mm.group(3)); teams.append({'rank':int(mm.group(1)),'team':mm.group(2).strip(),'score':int(sc) if sc==int(sc) else sc})
                i+=1
            rankings.append({'gender':g,'teams':teams}); cur=None; continue
        if re.match(r'\s*Place\s+School\s+Points',ln):
            g=cur['gender'] if cur else ''
            teams=[]; i+=1
            while i<len(lines) and (not lines[i].strip() or re.match(r'\s*=+\s*$',lines[i]) or re.match(r'\s*\d+\s',lines[i])):
                tm=re.match(r'\s*(\d+)\s+(.+?)(?:\s{2,}[A-Za-z&. -]{1,12})?\s{2,}(\d+(?:\.\d+)?)\s*$',lines[i])
                if tm:
                    sc=float(tm.group(3)); teams.append({'rank':int(tm.group(1)),'team':tm.group(2).strip(),'score':int(sc) if sc==int(sc) else sc})
                i+=1
            rankings.append({'gender':g,'teams':teams}); cur=None; continue
        if cur is None: i+=1; continue
        if re.match(r'\s*=+\s*$', ln): i+=1; continue
        s = ln.strip()
        if re.fullmatch(r'(Preliminaries|Prelims?|Finals|Semi-?finals?|Final|Timed Finals.*|Section.*|Flight.*|Heat.*)', s, re.I) and not re.match(r'\s*\d',ln):
            sec = 'Prelims' if re.match(r'Prelim',s,re.I) else ('Finals' if re.match(r'(Final|Timed|Section|Flight|Heat)',s,re.I) else sec); i+=1; continue
        ms_own = bool(re.match(r'\s*NAME\s+(?:YR\s+)?TEAM\s+MARK', ln))   # one header for every event, relays included (no YR: 2025 Lewiston-EL javelin)
        if ms_own:
            ln = ln.replace('NAME', 'Name').replace('YR', 'Yr').replace('TEAM', 'Team').replace('MARK', 'Mark')
        # (a bib column heads the table: "Comp#  Name  Year School  Finals", 2019 New England Indoor)
        # (a place and bib column ahead: "Pl     Bib   Name   Yr   Team   Mark   Score", KVAC 2021 Brunswick)
        # ("Athlete  Yr Team  Mark  H#": a MileSplit-typed varsity sheet, Wells/York/Traip 2026)
        if re.match(r'\s*(?:Pl\s+(?:Bib\s+)?)?(?:Comp#\s+)?(Name|Athlete|School|Team)\s', ln) and re.search(r'Finals|Prelims|Mark|Time|Result|Points',ln):   # relay tables headed "Team ... Finals" (2014-15 MS meets)
            hdr = ln; cur['is_relay']=(cur['is_relay'] and ms_own) or not re.match(r'\s*(?:Pl\s+(?:Bib\s+)?)?(?:Comp#\s+)?(?:Name|Athlete)',ln); i+=1
            if 'Prelim' in ln and 'Finals' not in ln: sec='Prelims'
            continue
        rm = re.match(r'\s*(\d+|--)\s+(\S.*)$', ln)
        if rm and re.match(r'\s*\d{4}\s.* - \d+/\d+/\d{4}\s*$', ln): i+=1; continue  # page header "2014 Lewiston KVAC Meet 1 - 4/18/2014"
        if not rm and hdr is not None and not cur['is_relay'] and re.match(r"\s+[A-Z][A-Za-z'.-]*,?\s+[A-Za-z]", ln) \
                and not re.match(r'\s*(Wind|Heat|Flight|Section|Records?|Meet|Facility|State|Team|Event|Licensed|Page)\b', ln, re.I) \
                and not re.search(r"Meet Manager|\d{1,2}/\d{1,2}/\d{2}", ln) and re.search(r'\d[.:]\d|\d-\d', ln):   # never a page header ("HY-TEK's Meet Manager", "Week 1 - 12/13/2014")
            rm = re.match(r'(\s*)(\S.*)$', ln)   # a row printed without a place (Triple C 2010 prelims, an unscored heat): no place
        if not rm or hdr is None: i+=1; continue
        place = None if rm.group(1).strip() in ('', '--') else int(rm.group(1))
        mb = re.match(r'(\s*(?:\d+|--)\s+)(#\s*\d+\s)', ln)
        if mb: ln = mb.group(1) + ' ' * len(mb.group(2)) + ln[mb.end():]   # a bib column ("  1 #   76 Diallo, Jacquelin"), columns kept
        if cur['is_relay']:
            fe=max(hdr.find('Finals')+6, hdr.find('Prelims')+7, hdr.find('Time')+4, hdr.find('Mark')+4)
            ms=[(mt.start(),mt.end(),mt.group(0)) for mt in re.finditer(r'(?<![\w.:-])(%s)(?![\w.:-])'%MARK, ln)]
            ms=[x for x in ms if x[0]>12]
            if not ms: note('RELAY?',ln); i+=1; continue
            best=min(ms,key=lambda x:abs(x[1]-fe))
            first=ms[0] if 'Seed' not in hdr else ms[0]
            pieces=re.split(r'\s{2,}',re.sub(r'^\s*(\d+|--)\s+','',ln).strip())
            school=re.sub(r"\s+'[A-Za-z0-9]+'\s*$",'',pieces[0]).strip()
            pre_mark=re.sub(r"\s+'[A-Za-z0-9]+'\s*$",'',re.sub(r'^\s*(\d+|--)\s+','',ln[:ms[0][0]]).strip())
            if pre_mark and len(pre_mark)>len(school): school=re.sub(r'\s+',' ',pre_mark)  # school names printed with a double space (Mt.  Desert Island)
            class _M:
                def __init__(s,t): s.t=t
                def group(s,n): return s.t
            mm=_M(best[2])
            ath=[]; j=i+1; buf=''
            while j<len(lines) and re.match(r'\s*\d\)',lines[j]): buf+=' '+lines[j]; j+=1
            for a in re.split(r'\d\)',buf)[1:]:
                a=re.sub(r'\s+(FR|SO|JR|SR|\d{1,2})\s*$','',a.strip()); 
                if a: ath.append(a)
            ex=mm.group(2).startswith(('x','X')); mk=clean_mark(mm.group(2))
            rr={'place':place if mk not in STAT else None,'school':school,'result':mk,'athletes':ath,'type':sec}
            if ex: rr['exhibition']=True
            cur['results'].append(rr)
            i=j; continue
        yc=hdr.find('Year'); sc=hdr.find('School')
        if sc<0: sc=hdr.find('Team')
        if yc<0 and hdr.find('Yr')>=0 and hdr.find('Yr')<sc: yc=hdr.find('Yr')
        ac=re.search(r'\bAge\b',hdr[:sc]) if yc<0 and sc>0 else None   # an age column, not a grade ("Roy, Ben  17 Lake Region", WMC 2014)
        if ac: yc=ac.start()
        if yc<0: yc=sc
        if yc<sc:   # a grade printed one character left of its header ("Nyagoa Bayak       SR Westbrook" under "Year", 2019 NE Indoor)
            j=yc
            while j>0 and ln[j-1:j].strip() and ln[j:j+1].strip(): j-=1
            if j<yc and re.fullmatch(r'(FR|SO|JR|SR|\d{1,2})', (ln[j:].split() or [''])[0]): yc=j
        k=sc
        while k>0 and ln[k-1:k].strip() and ln[k:k+1].strip(): k-=1
        if k<sc and not re.fullmatch(r'(FR|SO|JR|SR|\d{1,2})',ln[k:sc]) and (yc==sc or k>yc):   # school printed left of its header column ("enter Drive Sch", "ng" for King: 2014 Piscataquis, SMMSAC)
            yc=k if yc==sc else yc; sc=k
        name=ln[:yc]; name=re.sub(r'^\s*(\d+|--)\s+','',name).strip()
        yr=ln[yc:sc].strip() if yc<sc else ''
        rest=ln[sc:]
        mm_=re.fullmatch(r'(?:(FR|SO|JR|SR|\d{1,2})\s+)?([A-Z])',yr)
        if mm_: yr=mm_.group(1) or ''; rest=mm_.group(2)+rest  # school column printed one character left of the header
        if ac and re.fullmatch(r'\d{1,2}',yr): yr=''   # an age is not a grade
        fe=max(hdr.find('Finals')+6, hdr.find('Prelims')+7, hdr.find('Mark')+4, hdr.find('Time')+4)
        ms=[(mt.start()+sc,mt.end()+sc,mt.group(0)) for mt in re.finditer(r'(?<![\w.:-])(%s)(?![\w.:-])'%MARK, rest)]
        if not ms:
            sg=re.split(r'\s{2,}',re.sub(r'^\s*(?:\d+|--)\s+','',ln).strip())
            if len(sg) in (2,3) and re.fullmatch(MARK,sg[1]) and len(sg[0].split())>=3 and not re.search(r'(?i)\b(school|academy|high|ms|middle|hs)$',sg[0]) and not re.fullmatch(r'\d+',sg[1]):   # the glued-team row below, its mark left of the Team column
                nm_,sch_=sg[0].rsplit(' ',1); mk=clean_mark(sg[1])
                cur['results'].append({'place':place if mk not in STAT else None,'athlete':nm_,'school':sch_,'grade':'','result':mk,'type':sec}); i+=1; continue
            note('ROW?',ln); i+=1; continue
        best=min(ms,key=lambda x:abs(x[1]-fe))
        if re.fullmatch(r'\d{1,2}',best[2]):   # a heat or points number nearer the header's Time than the time itself
            real=[x for x in ms if re.search(r'[.:]',x[2])]   # (SMMSAC 2017 "Time         H#": header 10 columns right)
            if real: best=min(real,key=lambda x:abs(x[1]-fe))
        pieces=re.split(r'\s{2,}',rest.strip())
        school=pieces[0].strip() if len(pieces)>1 else rest[:best[0]-sc].strip()
        if best[0]-sc < len(school): school=rest[:best[0]-sc].strip()
        raw_mk=best[2]; ex=raw_mk.startswith(('x','X')); mk=clean_mark(raw_mk)
        if not re.fullmatch(r'(FR|SO|JR|SR|\d{0,2})',yr) or re.match(r'(FR|SO|JR|SR)\b',school) or len(school)<3 or school[:1].islower():
            m2=re.match(r'\s*(?:\d+|--)\s+(?:\d+\s+)?(.+?)\s+(FR|SO|JR|SR)\s+(\S.*?)\s{2,}\S',ln)   # columns shifted against the header (bib numbers)
            if m2: name,yr,school=m2.group(1).strip(),m2.group(2),m2.group(3).strip()
        sg=re.split(r'\s{2,}',re.sub(r'^\s*(?:\d+|--)\s+','',ln).strip())
        if len(sg) in (2,3) and re.fullmatch(MARK,sg[1]) and len(sg[0].split())>=3 and not re.search(r'(?i)\b(school|academy|high|ms|middle|hs)$',sg[0]) and not re.fullmatch(r'\d+',sg[1]) and (not school or not re.match(r'[A-Za-z]',school)):
            # no grade printed and the team run into the name column: "3      Sarah Gray Eagles        15.58" (KVAC 2021 Leavitt)
            name,school=sg[0].rsplit(' ',1); yr=''; raw_mk=sg[1]; ex=raw_mk.startswith(('x','X')); mk=clean_mark(raw_mk)
        r={'place':place if mk not in STAT else None,'athlete':name,'school':school,'grade':yr,'result':mk,'type':sec}
        if ex: r['exhibition']=True
        cur['results'].append(r); i+=1; continue
    def _secs(mk):
        p = mk.split(':')
        try: return sum(float(x) * 60 ** k for k, x in enumerate(reversed(p)))
        except ValueError: return None
    span = {'4x140yd': (65, 130), '4x210yd': (100, 190)}
    for e in events:
        leg = e.pop('_untitled', None)
        if leg and e['results']:
            lo, hi = span[leg]
            if all(not (x.get('athlete') or '').strip() and (x['result'] in STAT or lo <= (_secs(x['result']) or 0) <= hi)
                   for x in e['results']):
                e['is_relay'] = True
                e['results'] = [{'place': x['place'], 'school': x['school'], 'result': x['result'],
                                 'athletes': [], 'type': x['type']} for x in e['results']]
            else:
                note('UNTITLED', e['event']); e['results'] = []
    return [e for e in events if e['results']], rankings
HDR = re.compile(r'^\s*(?:Event\s+\d+\s+)?(Varsity\s+|JV\s+|Open\s+)?(Boys|Girls|Men|Women)\s+([A-Za-z0-9 ./-]+?)\s*(?:\(.*\))?\s*$')
def hdr_gender(ln):
    ln=ln.rstrip()
    if re.search(r'Team (Rank|Scores)|Results\s*$|Scores',ln): return None
    if ln.count(chr(9))>2 or re.match(r'\s*\d',ln): return None
    m=HDR.match(ln.rstrip())
    return m
def read_racetab_or_hytek(t):
    """A track sheet's (events, rankings). RaceTab sheets go to parse_race, but parse() reads them when
    parse_race finds no race (2014 SMMSAC) or fewer races than parse(): parse_race reads no
    'Junior Boys ...' division header and runs those sections into the race before (WMC 2010)."""
    # "South  Portland", "Mount  View": two spaces inside a school's name read as a column break, and the runners went
    # to Portland (Gorham 2019). Only at the start of the school column; the space moves behind the name.
    t = re.sub(r'(?:(?<=  )|(?<=[\dRO] ))(South(?=  Portland)|Mount(?=  (?:Ararat|View|Desert Island)))  (\S+(?: \S+)*)', r'\1 \2 ', t)
    if 'RaceTab' in t[:200]:
        a = parse_race(t)
        if a[0]:
            b = parse(t)
            return a if len(a[0]) >= len(b[0]) else b
    return parse(t)
BIB_HEAD = re.compile(r'(?m)^\s*#\s+Athlete\s+Yr\s+Team\s+Mark\b')
def parse_bib(text):
    """MileSplit Live's 'Completed' text with a bib column (EMITL Meet 1B 2027):
    'Girls 55 meter Hurdles [Prelim]', a ===== ruler, '#  Athlete  Yr Team  Mark  H#', then rows
    '   1 11499  Caitlin Jenkins           10 Ellsworth High School      8.87       1'.
    Columns move between sections, so a row is split on runs of 2+ spaces. No team scores are printed."""
    events = []; cur = None; typ = 'Finals'
    row = re.compile(r'^\s*(\d+|--)\s+\d+\s+(\S.*?)\s{2,}(?:(\d{1,2})\s+)?(\S.*?)\s{2,}(%s)(?:\s+\d+)?\s*$' % MARK)
    for ln in text.split('\n'):
        m = re.match(r'^(Girls|Boys|Women|Men) (\S.*?)( Prelims?)?\s*$', ln)
        if m and '  ' not in ln.strip():
            gender = {'Women': 'Girls', 'Men': 'Boys'}.get(m.group(1), m.group(1))
            name = gender + ' ' + m.group(2).strip()
            typ = 'Prelims' if m.group(3) else 'Finals'
            cur = next((e for e in events if e['event'] == name), None)
            if cur is None:
                cur = {'event': name, 'gender': gender, 'is_relay': bool(re.search(r'Relay|Medley|Shuttle|\dx\d', name)), 'results': []}
                events.append(cur)
            continue
        if cur is None or not re.match(r'^\s*(\d+|--)\s+\d+\s', ln): continue
        r = row.match(ln)
        if not r or cur['is_relay']: note('BIB?', ln); continue
        mk = clean_mark(r.group(5)); ex = r.group(5).startswith(('x', 'X'))
        pl = None if (r.group(1) == '--' or mk in STAT) else int(r.group(1))
        x = {'place': pl, 'athlete': r.group(2).strip(), 'school': r.group(4).strip(), 'grade': r.group(3) or '', 'result': mk, 'type': typ}
        if ex: x['exhibition'] = True
        cur['results'].append(x)
    for e in events:   # finals first, then prelims, each by place
        e['results'].sort(key=lambda x: (x['type'] != 'Finals', x['place'] is None, x['place'] or 0))
    return [e for e in events if e['results']], []
def parse_race(text):
    events=[]; rankings=[]; cur=None; skip=False; teamsec=None; teamtot=False
    for ln in text.split(chr(10)):
        if re.search(r'Team Scores',ln):
            g='Boys' if re.search(r'Boys|Men',ln) else 'Girls'; teamsec={'gender':g,'teams':[]}; rankings.append(teamsec); cur=None; continue
        m=hdr_gender(ln)
        if m:
            teamsec=None; teamtot=False
            skip=bool(m.group(1) and m.group(1).strip()=='JV')
            gender={'Boys':'Boys','Men':'Boys','Girls':'Girls','Women':'Girls'}[m.group(2)]
            ev=norm_event(m.group(3))
            cur={'event':gender+' '+ev,'gender':gender,'is_relay':bool(re.search(r'Relay|Medley|Shuttle|Carousel|\dx\d',ev)),'results':[]}
            if not skip: events.append(cur)
            continue
        if re.match(r'\s*Team\s{2,}Mark',ln): teamtot=True; continue  # team totals for a field event, not individual marks
        rm=re.match(r'\s*(\d+|--)\s+(\S.*?)\s*$',ln)
        if not rm: continue
        pieces=re.split(r'\s{2,}',rm.group(2).strip())
        if teamsec is not None:
            if len(pieces)>=2 and pieces[1].replace('.','').isdigit():
                sc=float(pieces[1]); teamsec['teams'].append({'rank':int(rm.group(1)),'team':pieces[0],'score':int(sc) if sc==int(sc) else sc})
            continue
        if cur is None or skip or teamtot: continue
        k=None
        for idx in range(1,len(pieces)):   # a school cut at its column's width, one space before the mark: "Scarborough High Sch 41-08.00      8" (Gorham 2016: the points were read as the mark)
            glued=re.fullmatch(r'(\S.*?[A-Za-z.)])\s((?:\d+:)?\d+\.\d+|\d+-\d+(?:\.\d+)?)',pieces[idx])
            if glued: pieces[idx:idx+1]=[glued.group(1),glued.group(2)]; break
        for idx in range(1,len(pieces)):
            if re.fullmatch(r'(%s)\s+\d+\.\d+'%MARK,pieces[idx]): pieces[idx]=pieces[idx].split()[0]   # mark and a fractional points value (tie split) one space apart
            if re.fullmatch(MARK,pieces[idx]): k=idx; break
        if k is None: note('RACE?',ln); continue
        raw_mk=pieces[k]; ex=raw_mk.startswith(('x','X')); mk=clean_mark(raw_mk)
        pl=None if (rm.group(1)=='--' or mk in STAT) else int(rm.group(1))
        pre=pieces[:k]
        if cur['is_relay'] or len(pre)==1:
            r={'place':pl,'school':pre[-1],'result':mk,'athletes':[],'type':'Finals'}
        else:
            nm=pre[0]; yr=''
            ym=re.match(r'(.*?)\s+(FR|SO|JR|SR|\d{1,2})$',nm)
            if len(pre)>=3 and re.fullmatch(r'FR|SO|JR|SR|\d{1,2}',pre[1]): yr=pre[1]
            gs=re.fullmatch(r'(FR|SO|JR|SR|[5-9]|1[0-2]) ([A-Z]\S*[a-z].*)',pre[-1])   # year and school one space apart: "12 Sacopee Valley High" (Sacopee 2018)
            if gs and not yr: yr=gs.group(1); pre[-1]=gs.group(2)
            r={'place':pl,'athlete':nm,'school':pre[-1],'grade':yr,'result':mk,'type':'Finals'}
        if ex: r['exhibition']=True
        cur['results'].append(r)
    return [e for e in events if e['results']],[x for x in rankings if x['teams']]
def parse_tab(text):
    events=[]; rankings=[]; cur=None; sec='Finals'; cols=None
    for ln in text.split(chr(10)):
        m=re.match(r'\s*Event\s+\d+\s+(.*?)\s*$',ln)
        if m:
            nm=m.group(1).strip(); g=re.match(r'(Boys|Girls|Men|Women)\s+(.*)',nm)
            gender={'Boys':'Boys','Men':'Boys','Girls':'Girls','Women':'Girls'}[g.group(1)] if g else ''
            ev=g.group(2) if g else nm
            cur={'event':(gender+' '+norm_event(ev)).strip(),'gender':gender,'is_relay':bool(re.search(r'Relay|Medley|Shuttle|Carousel|\dx\d',ev)),'results':[]}
            events.append(cur); sec='Finals'; continue
        mh=hdr_gender(ln)
        if mh and 'Varsity'!=None:
            gender={'Boys':'Boys','Men':'Boys','Girls':'Girls','Women':'Girls'}[mh.group(2)]
            ev=norm_event(mh.group(3))
            cur={'event':gender+' '+ev,'gender':gender,'is_relay':bool(re.search(r'Relay|Medley|Shuttle|Carousel|\dx\d',ev)),'results':[]}
            if not (mh.group(1) and mh.group(1).strip()=='JV'): events.append(cur)
            sec='Finals'; continue
        if cur is None or not ln.strip(): continue
        f=[x.strip() for x in ln.split(chr(9))]
        f=[re.sub(r'''^(\d{1,3})['’]\s*(\d{1,2}(?:\.\d+)?)["”]?$''', r'\1-\2', x) for x in f]   # feet and inches typed 52'2 (2011 WMC at Greely)
        if not FIELD_EV.search(cur['event']): f=[re.sub('^%s$'%HMS, r'\1:\2.\3', x) for x in f]   # a time typed h:mm:ss for mm:ss.hh: "5:04:00" in a 1600, "3:55:00" in a 4x400 (2013 Greely, Sacopee; 2010 SMAA/WMC)
        if re.match(r'\d\)',f[0]) and cur['results'] and cur['is_relay']:   # relay legs "1) Last, First <tab> 2) ..."
            cur['results'][-1]['athletes']+=[re.sub(r'^\d\)\s*','',x) for x in f if re.match(r'\d\)',x)]; continue
        if re.match(r'(pl|place|rank)$',f[0],re.I):   # "PLACE NAME GRADE GENDER TEAM MARK HEAT WIND": read rows by these columns
            h=[{'YEAR':'GRADE','FINALS':'MARK'}.get(x.upper(),x.upper()) for x in f]   # ("Rank Name Year Team Finals", 2024 GNG throws meet: the year was read as the mark)
            cols={k:h.index(k) for k in ('NAME','GRADE','TEAM','MARK') if k in h} if {'TEAM','MARK'}<=set(h) else None
            continue
        if re.match(r'\d{4}$',f[0]): continue
        if cols and len(f)>cols['MARK'] and (f[0].isdigit() or f[0] in ('---','--')) and not (len(f)>2 and re.match(r'J\d',f[cols['MARK']])):
            mk_raw=f[cols['MARK']].split()[0] if f[cols['MARK']].split() else ''
            if re.fullmatch(MARK,mk_raw):
                mk=clean_mark(mk_raw); place=int(f[0]) if f[0].isdigit() else None
                nm=f[cols['NAME']] if 'NAME' in cols else ''
                if cur['is_relay'] or not nm:
                    r={'place':place if mk not in STAT else None,'school':f[cols['TEAM']],'result':mk,'athletes':[],'type':sec}
                else:
                    r={'place':place if mk not in STAT else None,'athlete':nm,'school':f[cols['TEAM']],
                       'grade':f[cols['GRADE']] if 'GRADE' in cols and f[cols['GRADE']].isdigit() else '','result':mk,'type':sec}
                if mk_raw.startswith(('x','X')): r['exhibition']=True
                cur['results'].append(r); continue
        g=[x for x in f if x]   # ("Judge, Richard", "", "Greely", "2:47.7": an unplaced row keeps its empty cells, 2011 WMC at Greely)
        if len(f)>3 and len(g)==3 and re.search('[A-Za-z]{2}',g[1]) and not g[1].isdigit(): f=g
        if not cur['is_relay'] and 2<=len(f)<=3 and re.match(r"[A-Z][\w'.-]+,? ",f[0]) and f[-1] and re.fullmatch(MARK,f[-1].split()[0]):
            # a row printed without its place (MAISAD 2021 boys 800): unplaced, as printed; "Forest Pelletier Heb" name and code in one cell
            gl=re.fullmatch(r"(.+) ([A-Z][A-Za-z]{1,3})",f[0]) if len(f)==2 else None
            if len(f)==3 or gl:
                nm,sch=(f[0],f[1]) if len(f)==3 else (gl.group(1),gl.group(2))
                mk=clean_mark(f[-1].split()[0])
                cur['results'].append({'place':None,'athlete':nm,'school':sch,'grade':'','result':mk,'type':sec}); continue
        if len(f)<3 or (len(f)==3 and not (f[0].isdigit() or f[0] in ('---','--'))):
            if re.match(r'\s*(Prelim|Preliminaries)',ln,re.I): sec='Prelims'
            elif re.match(r'\s*Finals?\s*$',ln,re.I): sec='Finals'
            elif ln.strip(): print('TABLINE?',repr(ln),file=sys.stderr)
            continue
        pl=f[0]; 
        if not (pl.isdigit() or pl=='---' or pl=='--'): note('TABROW?',ln); continue
        place=int(pl) if pl.isdigit() else None
        f=[re.sub(r'(?<=\d)\.$','',x) for x in f]
        if any(x.split() and re.match(r'J\d',x.split()[0]) for x in f[2:]): note('TABMARK?',ln); continue
        k=None; comb=None
        for idx in range(2,len(f)):
            tk=f[idx].split()[:1]
            if tk and re.fullmatch(MARK,tk[0]): k=idx; break
            tt=f[idx].split()
            if len(tt)>=2 and re.fullmatch(MARK,tt[-1]) and not f[idx-1]: k=idx; comb=' '.join(tt[:-1]); break
        if k is None: note('TABMARK?',ln); continue
        raw_mk=f[k].split()[-1] if comb else f[k].split()[0]
        ex=raw_mk.startswith(('x','X')); mk=clean_mark(raw_mk)
        pre=[x for x in f[1:k] if x]+([comb] if comb else [])
        gl=re.fullmatch(r"([A-Z][\w'.-]+(?: [\w'.-]+)+) ([A-Z][A-Za-z]{1,3})",pre[0]) if len(pre)==1 and not cur['is_relay'] else None
        if gl: pre=[gl.group(1),gl.group(2)]   # a name and its school code in one cell: "Alanna Bachelder KH" (MAISAD 2021)
        if len(pre)==1 or cur['is_relay']:
            r={'place':place if mk not in STAT else None,'school':pre[-1],'result':mk,'athletes':[],'type':sec}
        elif len(pre)>=2:
            nm=re.sub(r'^\d+\s+','',pre[-2])
            r={'place':place if mk not in STAT else None,'athlete':nm,'school':pre[-1],'grade':'','result':mk,'type':sec}
        else:
            note('TABPRE?',ln); continue
        if ex: r['exhibition']=True
        cur['results'].append(r)
    return [e for e in events if e['results']],rankings


# ---- cross country (individual race rows, team scores) -------------------------------------
XC_TIME = r'(?:\d+:)?\d{1,2}:\d{2}(?:\.\d+)?'
XC_STATUS = {'DNF', 'DQ', 'DNS', 'NT'}
XC_LOOSE_REST = r'(?i)(?:(?:varsity|junior[ -]varsity|jv|freshm[ae]n|middle school|junior high|open|reserve|novice|race|results?|run|cc|xc|overall|individual)\s*)*'
def xc_header(ln, loose=False):
    """(gender, distance, division) of a race title line ("Girls 2.9 Mile Run Junior Varsity",
    "Event 4  Boys 5k Run CC Varsity", "Boys 5k varsity", "6th Grade Boys 1 Mile Run", "boys 1.5 mile"), else None."""
    # RaceTab titles lead with the level: "Varsity Boys 5000 Meter Run", "Middle School Girls Two Mile Run",
    # "Junior High Boys 1.5 Mile Run", "Division 1   Varsity Boys 5000 Meter Run", "Class B Boys 5K Run";
    # typed slips seen: "Varsrity", "Varisty", "Boyss", "Boyd"
    ln = re.sub(r'(?i)\bVar(?:srity|isty|sity)\b', 'Varsity', ln)
    ln = re.sub(r'(?i)\b(?:Boyss|Boyd|Boy)\b', 'Boys', ln); ln = re.sub(r'(?i)\bGirl\b', 'Girls', ln)
    ln = re.sub(r"(?i)\b(Boys|Girls)'", r'\1', ln)   # "Boys' 5K"
    cls = re.match(r'\s*(?:Event\s+\d+\s+)?(?:Division|Class)\s+([1-4A-D])\s+(?=\S)', ln, re.I)
    if cls: ln = ln[cls.end():]
    m = re.match(r'\s*(?:\.+)?(?:Event\s+\d+\s+)?(?:(\d\w*(?: (?:and|&) \d\w*)? Grade)\s+)?'
                 r'(?:(Varsity|Junior Varsity|JV|Middle School|Junior High|Freshman|Open|Reserve|Novice|Senior|Junior)\s+)?(Boys|Girls|Men|Women)(?:s\b)?(?:\s+(\S.*?))?\s*$', ln, re.I)   # "Mens 3,000 Meters Middle School Results"
    if not m or (not m.group(4) and not loose): return None
    if re.search(r'Team|Score', m.group(4) or '') or re.search(r'Results(?!\s*$)', m.group(4) or ''): return None
    if re.search(r'(?i)combin|qualif', m.group(4) or ''): return None   # an all-classes re-ranking, not a race
    if re.search(r'(?i)\d\s*x\s*\d|\brelay\b', m.group(4) or ''): return None   # "Girls 3 x 1.7 Mile Relay": team times, not runners
    lvl = m.group(2)
    rest = re.sub(r'(?i)\b(one|two|three|four|five)\b(?= mile)', lambda w: {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5'}[w.group(1).lower()], m.group(4) or '')
    d = re.search(r'(\d+(?:\.\d+)?)\s*(k|km|miles?|meters?|yards?|m)\b', rest.replace(',', ''), re.I)
    if not d:   # loose: a title with no distance ("Boys Freshmen Race", "Event 2  Boys JV") when nothing else reads the sheet
        if not loose or not re.fullmatch(XC_LOOSE_REST, rest): return None
        dist = ''
    else:
        unit = d.group(2).lower()
        if unit.startswith(('m', 'y')) and not unit.startswith('mile'): dist = '%gk' % (float(d.group(1)) / 1000)
        else: dist = d.group(1) + ('k' if unit.startswith('k') else ' Mile')
    gdiv = re.sub(r'(?<=\d)(?= (?:and|&))','th',m.group(1).replace('&','and')) if m.group(1) else None
    ge = re.search(r'(?i)\b(\d)(?:th|st|nd|rd) grade\s*$', rest)
    if ge and not gdiv: gdiv = ge.group(1) + 'th Grade'   # "Boys 1.5 Mile Run CC 6TH GRADE"
    lv = (lvl or '') + ' ' + rest
    div = gdiv or ('JV' if re.search(r'junior[ -]varsity|\bJV\b|reserve', lv, re.I) else 'Freshman' if re.search(r'freshm[ae]n', lv, re.I)
                   else 'Middle School' if re.search(r'middle school|junior high', lv, re.I)
                   else 'Junior' if re.search(r'\bjr\.?\s*div\b|\bjunior\s+div|\bJR\b.*\bJUNIOR\b|^Junior\s', lv, re.I)   # "3k Run jr div", "JR GIRLS JUNIOR"
                   else 'Senior' if re.search(r'\bsr\.?\s*div\b|\bsenior\s+div|\bSR\b.*\bSENIOR\b|^Senior\s', lv, re.I) else 'Varsity')   # SMMSAC 2026 "Senior Boys 1.5 Mile Run"
    if cls and div == 'Varsity': div = ('Division ' if cls.group(1).isdigit() else 'Class ') + cls.group(1).upper()
    return {'men': 'Boys', 'women': 'Girls'}.get(m.group(3).lower(), m.group(3).capitalize()), dist, div   # Meet Manager prints "Men 5k Run"
def xc_name(n):
    n = re.sub(r'\s+', ' ', n).strip()
    n = re.sub(r',(\s*,)+', ',', n)   # 'Lutters,, Eliana'
    m = re.match(r'^([^,]+),\s*(.+)$', n)
    if m: n = m.group(2) + ' ' + m.group(1)
    if n.isupper() or n.islower():
        n = n.title()
        n = re.sub(r"\bMc([a-z])", lambda x: 'Mc' + x.group(1).upper(), n)
    return n
def xc_finish(raw_events, raw_rankings):
    """Named events and team_rankings from [(gender, dist, div, rows)] and [(gender, div, header, teams)]."""
    merged = []   # one race split over pages (places run on) is one race
    for g, dist, div, rows in raw_events:
        prev = next((m for m in reversed(merged) if m[:3] == (g, dist, div)), None)
        if prev and rows and prev[3] and (rows[0].get('place') or 0) > (prev[3][-1].get('place') or 0):
            prev[3].extend(rows); continue
        merged.append((g, dist, div, rows))
    raw_events = merged
    divs = {}
    for g, dist, div, rows in raw_events: divs.setdefault(g, set()).add(div)
    events, labels = [], {}
    for g, dist, div, rows in raw_events:
        if not rows: continue
        lab = (dist + ' ' if dist else '') + 'Run CC' + (' ' + div if len(divs[g]) > 1 or div != 'Varsity' else '')
        labels[(g, div)] = lab
        events.append({'event': lab, 'gender': g, 'is_relay': False, 'results': rows})
    rank = []
    for g, div, hdr, teams in raw_rankings:
        if not teams: continue
        if (g, div) not in labels and len(divs.get(g, ())) == 1: div = next(iter(divs[g]))
        seen_ = []
        for t in teams:   # a block printed twice in one list ("1 Kennebunk ... 1 Kennebunk ..." again): once
            if t not in seen_: seen_.append(t)
        teams[:] = seen_
        blk = {'kind': 'xc', 'gender': g, 'event_header': labels.get((g, div), hdr), 'teams': teams}
        if not any(t.get('places') for t in teams): blk['totals_only'] = True   # "1  Lincolnville Central  35": totals only
        rank.append(blk)
    return events, rank
def xc_team_places(events, rankings):
    """Team-score places (what Hy-Tek prints in its Points column) for rows of files that do not print them:
    runners of the teams in the printed team scores count in finishing order; kept only if the first five of
    each team add up to the printed score."""
    for r in rankings:
        ev = next((e for e in events if e['gender'] == r['gender'] and e['event'] == r['event_header']), None)
        if not ev or any('team_place' in x for x in ev['results']): continue
        names = {t['team'] for t in r['teams']}
        tp = 0; got = {}; per = {}
        for x in ev['results']:
            if x['school'] in names and x.get('place') and len(per.get(x['school'], [])) < 7:
                tp += 1; got[id(x)] = tp; per.setdefault(x['school'], []).append(tp)
        ok = all(sum(per.get(t['team'], [])[:5]) == t['score'] for t in r['teams'] if len(per.get(t['team'], [])) >= 5)
        if ok and got:
            for x in ev['results']:
                if id(x) in got: x['team_place'] = got[id(x)]
        else:
            print('XC team places not reproduced for', r['event_header'], r['gender'], file=sys.stderr)
        for t in r['teams']:
            if 'places' not in t:
                t['places'] = [x['place'] for x in ev['results'] if x['school'] == t['team'] and x.get('place')][:7]
def parse_xc(text, loose=False):
    """Fixed-width XC sheets: "NAME YR TEAM MARK H# WIND" (Meet Manager exports) and Hy-Tek "Event n" sheets
    (Name Year School [Avg Mile] Finals Points). Team scores follow the races.
    loose (when the strict read finds nothing): race titles without a distance ("Event 2  Boys JV"), and
    Hy-Tek "Mixed" events printed by sex under "Results - Women 2.6 Mile Run" / "CLASS A Results - Men"
    (a mixed event with no such split is a Mixed race: first names decide later)."""
    raw_events = []; raw_rank = []; cur = None; heat = False; pend = None; teamsec = None; bib = False; mixt = None
    lines = text.replace('\t', '  ').split('\n')
    def _teamrow(i_):   # a team-score row (rank, team, score, places) followed by its "Total Time:" line
        return i_ + 1 < len(lines) and re.match(r'\s*\d+\s+\S.*?\s{2,}\d+(?:\.\d+)?(?:\s+\d+)+\s*$', lines[i_]) and re.match(r'\s*Total Time', lines[i_ + 1])
    for li, ln in enumerate(lines):
        mrw = re.match(r'\s*Results - (Men|Women)\s*$', ln)
        hh = xc_header(ln)
        if (mrw or hh) and _teamrow(li + 1) and not any('Team Scores' in x for x in lines[max(0, li - 6):li]):   # Hy-Tek prints the team block under the next header with no "Team Scores" title
            g_ = {'Men': 'Boys', 'Women': 'Girls'}[mrw.group(1)] if mrw else hh[0]
            fr = int(re.match(r'\s*(\d+)', lines[li + 1]).group(1))
            prev_ = [b for b in raw_rank if b[0] == g_ and b[3] and b[3][-1]['rank'] == fr - 1]
            if prev_ and raw_rank[-1] is prev_[0]:   # same block continued after a page break
                teamsec = {'g': g_, 'div': prev_[0][1], 'hdr': 'Team Scores', 'teams': prev_[0][3]}
            else:
                teamsec = {'g': g_, 'div': hh[2] if hh else 'Varsity', 'hdr': 'Team Scores', 'teams': []}
                raw_rank.append((g_, teamsec['div'], 'Team Scores', teamsec['teams']))
            cur = None; continue
        mts = re.match(r'(.*\S)\s+Team Scores\s*$', ln)
        if mts and xc_header(mts.group(1)):   # RaceTab: "Varsity Boys 5000 Meter Run Team Scores"
            hh_ = xc_header(mts.group(1))
            teamsec = {'g': hh_[0], 'div': hh_[2], 'hdr': 'Team Scores', 'teams': []}
            raw_rank.append((hh_[0], hh_[2], 'Team Scores', teamsec['teams'])); cur = None; continue
        if re.match(r'\s*(Girls|Boys|[MF])?\s*(Varsity|Junior Varsity|JV)?\s*(Girls|Boys)?\s*Team Scores', ln):
            g = re.search(r'Girls|Boys', ln)
            mf = re.match(r'\s*([MF])\s+Team Scores', ln)
            if mf and not g: g = re.match(r'(Boys|Girls)', {'M': 'Boys', 'F': 'Girls'}[mf.group(1)])
            dv = 'JV' if re.search(r'Junior Varsity|JV', ln) else 'Varsity'
            teamsec = {'g': g.group(0) if g else (cur[0] if cur else None), 'div': dv if g else (cur[2] if cur else 'Varsity'), 'hdr': 'Team Scores', 'teams': [], 'guess': not g}
            raw_rank.append((teamsec['g'], teamsec['div'], 'Team Scores', teamsec['teams'])); cur = None; continue
        h = xc_header(ln, loose)
        if loose and not h and re.match(r'\s*Individual Results\s*$', ln) and not cur:   # Andy Valley League sheets: the race named only in the heading
            head_ = ' '.join(lines[max(0, li - 8):li])
            dm_ = re.search(r'(?i)(\d+(?:\.\d+)?)\s*(k|km|miles?|meters?|m)\b', head_)
            dist_ = (('%gk' % (float(dm_.group(1)) / 1000) if dm_.group(2).lower().startswith('m') and not dm_.group(2).lower().startswith('mile')
                      else dm_.group(1) + ('k' if dm_.group(2).lower().startswith('k') else ' Mile')) if dm_ else '')
            gw_ = re.search(r'(?i)\b(boys|girls)\b', head_)
            h = ((gw_.group(1).capitalize() if gw_ else XC_HINT or 'Mixed'), dist_, 'Varsity')
        if loose and not h and re.match(r'\s*Team Results\s*$', ln) and cur:
            teamsec = {'g': cur[0], 'div': cur[2], 'hdr': 'Team Scores', 'teams': [], 'loose': True}
            raw_rank.append((teamsec['g'], teamsec['div'], 'Team Scores', teamsec['teams'])); cur = None; continue
        if loose and not h:
            mx = re.match(r'\s*(?:Event\s+\d+\s+)?(?:(?:Open|Varsity|JV|Junior Varsity)\s+)?Mixed\s+(\S.*?)\s*$', ln)
            hx = xc_header('Boys ' + mx.group(1), True) if mx else None
            if hx:   # "Event 8 Mixed 2.6 Mile Run Race # 8", "Event 3  Mixed 5k Run CC JV RACE"
                rn = re.search(r'(?i)race\s*#\s*(\d+)', mx.group(1))
                mixt = (hx[1], ('JV' if hx[2] == 'JV' else '') + (' Race %s' % rn.group(1) if rn else ''))
                h = ('Mixed', hx[1], mixt[1].strip() or 'Varsity')
            ms_ = re.match(r'\s*(?:CLASS ([A-D])\s+)?Results - (Men|Women)\b', ln) if mixt and teamsec is None else None
            if ms_:
                dv = (mixt[1] + (' Class ' + ms_.group(1) if ms_.group(1) else '')).strip() or 'Varsity'
                h = ({'Men': 'Boys', 'Women': 'Girls'}[ms_.group(2)], mixt[0], dv)
                if cur and cur[0] == 'Mixed' and not cur[3]: raw_events.pop()   # the mixed title held no rows of its own
        if not h and re.match(r'\s*Event\s+\d+\s+\S', ln) and not re.search(r'(?i)team', ln):
            cur = None; continue   # an event this reader does not take (a relay, a field event): its rows are no runners of the race above
        if h:
            if cur and tuple(cur[:3]) == h and (ln.strip().startswith('.') or not teamsec):
                teamsec = None; continue   # "....Event 2 Boys 3k Run CC": the race continued on the next page
            cur = [h[0], h[1], h[2], []]; raw_events.append(tuple(cur[:3]) + (cur[3],)); teamsec = None; heat = False; continue
        if re.match(r'\s*NAME\s+YR\s+TEAM', ln): heat = True; continue
        if re.match(r'\s*Name\s+Year\s+School.*\bH#', ln): heat = True; continue   # Hy-Tek with a heat column: the last number is not points
        if re.match(r'\s*#\s+Athlete\s+Yr\s+Team', ln): heat = True; bib = True; continue
        if re.match(r'\s*Comp#\s+Name\s', ln): bib = True; continue   # "Comp#  Name  School  Time Points": a bib before the name
        if teamsec is not None:
            mr = re.match(r'\s*Results - (Men|Women)', ln)
            if mr and (teamsec['g'] is None or teamsec.get('guess') and not teamsec['teams']):   # the block's own sex line outranks the race above
                teamsec['g'] = 'Boys' if mr.group(1) == 'Men' else 'Girls'; teamsec['guess'] = False
                raw_rank[-1] = (teamsec['g'], teamsec['div'], ln.strip(), teamsec['teams'])
            elif mr and teamsec['teams'] and teamsec['g'] != ('Boys' if mr.group(1) == 'Men' else 'Girls') and mixt:   # a mixed event's scores, one sex after the other
                teamsec = {'g': 'Boys' if mr.group(1) == 'Men' else 'Girls', 'div': teamsec['div'], 'hdr': 'Team Scores', 'teams': []}
                raw_rank.append((teamsec['g'], teamsec['div'], ln.strip(), teamsec['teams']))
            ln = re.sub(r'(?:\s+-+)+\s*$', '', ln)   # RaceTab prints "-" for a team's missing sixth/seventh runner
            tm = re.match(r'\s*(\d+)\s+(\S.*?)\s+(\d+)((?:\s+\d+){3,})\s*$', ln) if teamsec.get('loose') else None   # "1 Brunswick Middle S 15     1    2 ..." (team cut to its column)
            tm = tm or re.match(r'\s*(\d+)\s+(\S.*?)\s{2,}(\d+(?:\.\d+)?)((?:\s+\d+)*)\s*$', ln)
            if tm:
                if teamsec['teams'] and int(tm.group(1)) < teamsec['teams'][-1]['rank']:   # page break lost the other race's title: ranks restart; continue the other gender's block
                    og = 'Boys' if teamsec['g'] == 'Girls' else 'Girls'
                    nxt = [b for b in raw_rank if b[0] == og and b[3] and b[3][-1]['rank'] == int(tm.group(1)) - 1]
                    if nxt: teamsec = {'g': og, 'div': teamsec['div'], 'hdr': 'Team Scores', 'teams': nxt[0][3]}
                sc = float(tm.group(3)); t = {'rank': int(tm.group(1)), 'team': tm.group(2).strip(), 'score': int(sc) if sc == int(sc) else sc}
                pl = [int(x) for x in tm.group(4).split()]
                mg_ = re.fullmatch(r'(.*\D)\s(\d+)', t['team'])
                if mg_ and sum(([int(sc)] + pl)[:5]) == int(mg_.group(2)):   # "Presque Isle Middle Schoo 102    9   21 ...": the score one space after a cut name
                    t['team'] = mg_.group(1).strip(); t['score'] = int(mg_.group(2)); pl = [int(sc)] + pl
                while len(pl) > 1 and pl[-1] < pl[-2]: pl.pop()   # last number clipped at the line end ("24 2" for 24 25)
                if pl: t['places'] = pl
                teamsec['teams'].append(t)
            continue
        if cur is None: continue
        rm = re.match(r'\s*(\d+|--)\.?\s+(\S.*?)\s*$', ln)
        if not rm: continue
        body_ = re.sub(r'(?<=\S) (?=(?:\d+:)?\d{1,2}:\d{2}(?:\.\d+)?(?:\s|$))', '  ', rm.group(2))   # a school cut to its column width and the time one space apart ("Edward Little High S 41:54.00")
        f = re.split(r'\s{2,}', re.sub(r'^\d+\s+', '', body_) if bib else re.sub(r'^#\s+\d*\s*', '', body_))   # "1 #  486 Mathews, Ophelia": bib number before the name
        pts = None
        while len(f) > 2 and f[-1].strip() in ('--', '-'): f.pop()   # RaceTab prints "--" for a non-scoring runner
        while len(f) > 2 and re.fullmatch(r'[a-z]?\d{1,3}', f[-1]):   # RaceTab flags some points ("z7")
            v = f.pop()
            if pts is None and not heat: pts = int(re.sub(r'^[a-z]', '', v))
        if len(f) > 3 and re.fullmatch(r'[A-Za-z][A-Za-z .\'-]*', f[-1]) and any(re.fullmatch(XC_TIME, x) for x in f[-4:-1]):
            f.pop()   # a trailing team or division column ("... 18:40.88  3   All Aroostook")
            while len(f) > 2 and re.fullmatch(r'[a-z]?\d{1,3}', f[-1]):
                v = f.pop()
                if pts is None and not heat: pts = int(re.sub(r'^[a-z]', '', v))
        mk = re.sub(r'(?<=\d)[RrFfM#*]$', '', f.pop().strip())   # "14:24.01R": a course-record flag on the time
        md = re.fullmatch(r'(\d{1,2})\.(\d{2})', mk)
        if md and 5 <= int(md.group(1)) and int(md.group(2)) < 60: mk = md.group(1) + ':' + md.group(2)   # "14.55" typed for 14:55 (no XC race is run in 15 seconds)
        mh = re.fullmatch(r'(\d{1,2}):(\d{2}):(\d{2})\.?', mk)
        if mh and int(mh.group(1)) >= 2: mk = '%s:%s.%s' % mh.groups()   # RaceTab 2008 "24:02:00": minutes, seconds, hundredths (no XC race takes 2 hours)
        if not (re.fullmatch(XC_TIME, mk) or mk in XC_STATUS): note('XCROW?', ln); continue
        if f and re.fullmatch(XC_TIME, f[-1]) and len(f) > 2: f.pop()   # average mile column
        if len(f) == 1:   # a name filling its column, one space before the year ("Maquila Dimasrantonio 11 Massabesic High Scho")
            mo = re.match(r'(.*?\S)\s+(\d{1,2}|FR|SO|JR|SR)\s+([A-Za-z].*)$', f[0])
            if mo: f = [mo.group(1), mo.group(2), mo.group(3)]
        if len(f) < 2: note('XCROW?', ln); continue
        if len(f) >= 3 and re.fullmatch(r'(?i)High School|Academy|Middle School|School|H\.?S\.?', f[-1]) and not re.fullmatch(r'\d{1,2}|FR|SO|JR|SR', f[-2]) and f[-2] != f[0]:
            f = f[:-2] + [f[-2] + ' ' + f[-1]]   # "Wells  High School": a school printed with a double space
        if len(f) == 2:   # "Name      12 School": year and school one space apart
            my = re.match(r'(\d{1,2}|FR|SO|JR|SR|-)\s+(\S.*)$', f[1])
            if my: f = [f[0], my.group(1) if my.group(1) != '-' else '', my.group(2)]
        name, grade = f[0], ''
        if len(f) >= 3 and re.fullmatch(r'\d{1,2}|FR|SO|JR|SR', f[1]): grade = f[1]; school = f[2]
        else: school = f[-1]
        r = {'place': int(rm.group(1)) if rm.group(1) != '--' and mk not in XC_STATUS else None,
             'athlete': xc_name(name), 'school': school, 'grade': grade, 'result': mk, 'type': 'Finals'}
        if pts is not None: r['team_place'] = pts
        cur[3].append(r)
    ev, rk = xc_finish([e for e in raw_events], [(a, b, c, d) for a, b, c, d in raw_rank])
    return ev, rk
XC_HINT = None   # the gender MileSplit's file name gives ("Boys", "Girls Results"), for sheets that print none
def parse_xc_tab(text, loose=False):
    """Tab sheets: Calais "Place Bib First name Last name Team Category Time Team_Points" and Machias
    "Place Name Team Time" with "Boys Team Scores:" lines ("Calais 30 Places 1,3,4,9,13").
    loose (when the strict read finds nothing): every leading tab stripped, titles without a distance
    ("Boys Freshmen Race"), a header whose first cell is the race ("Boys Freshman <tab> Name <tab> School"),
    header cells cleaned ("Place`"), an untitled race (gender from the file name, else Mixed: first names
    decide later), "9.26" typed for 9:26."""
    raw_events = []; raw_rank = []; cur = None; cols = None; teamsec = None; squeeze = False; pidx = 0
    for ln in text.split('\n'):
        if loose: ln = ln.lstrip('\t')
        elif ln.startswith('\t'): ln = ln[1:]   # sheets that indent every row ("\tPlace\tName\tTeam\tTime")
        ln = re.sub(r'(?<=[a-z])(Mt\. [A-Z][a-z]+)\t', r'\t\t\1\t', ln)   # school glued to the name ("RodriguezMt. Blue")
        f = [x.strip() for x in ln.split('\t')]
        h = xc_header(f[0], loose) if f[0] and len([x for x in f if x]) == 1 else None
        if h:
            cur = [h[0], h[1], h[2], []]; raw_events.append(cur); teamsec = None; continue
        if loose:
            f = [re.sub(r'[^\w ]+$', '', x) if i_ == 0 or not re.search(r'\d', x) else x for i_, x in enumerate(f)]   # "Place`"
            hf = xc_header(f[0], True) if len(f) > 2 and not f[0].isdigit() else None
            if hf and any(x.lower() in ('name', 'athlete') for x in f[1:]):
                if not (cur and not cur[3] and cur[0] == hf[0] and cur[1]):   # the title above already named the race (with its distance)
                    cur = [hf[0], hf[1], hf[2], []]; raw_events.append(cur)
                teamsec = None; f = ['Place'] + f[1:]
        lo_ = [x.lower() for x in f]
        if 'place' in lo_[1:] and any(x in lo_ for x in ('name', 'athlete', 'first name', 'full name')):
            pidx = lo_.index('place')   # "BIB ATHLETE SCHOOL PLACE TIME", "SCORING PLACE FIRST NAME LAST NAME TEAM TIME"
        elif lo_[0] in ('place', 'plc'): pidx = 0
        if pidx and len(f) > pidx: f = [f[pidx]] + f[:pidx] + f[pidx + 1:]
        if f[0].lower() in ('place', 'plc'):   # "PLC BIB PTS NAME [GRADE] TEAM TIME" (2024 MVC, Brunswick)
            cols = [{'plc': 'place', 'pts': 'points'}.get(x.lower(), x.lower()) for x in f]; squeeze = '' in cols[1:-1] or cols[-1] == ''
            if squeeze: cols = [x for x in cols if x]
            continue
        if f[0] == 'Team Scores' or f[0].startswith('AWARDS'):   # relay-style score tables ("1 Mt. Blue A 1:00:16"): not individual rows
            cur = None; teamsec = {'g': None, 'teams': []}; continue
        mt = re.match(r'(Boys|Girls)\s+.*?Team Scores', f[0])
        if mt:
            teamsec = {'g': mt.group(1), 'teams': []}
            raw_rank.append((mt.group(1), 'Varsity', 'Team Scores', teamsec['teams'])); cur = None; continue
        if teamsec is not None:
            if f[0].isdigit() and len(f) > 4 and f[3].isdigit():   # "1 <tab> <tab> Team <tab> Pts <tab> 2 <tab> 3 ... <tab> (22)"
                pl = []
                for x in f[4:]:
                    mp = re.fullmatch(r'\(?(\d+)\)?', x)
                    if not mp: break
                    pl.append(int(mp.group(1)))
                teamsec['teams'].append({'rank': int(f[0]), 'team': f[2], 'score': int(f[3]), 'places': pl}); continue
            tm = re.match(r'(.+?)\s+(\d+)\s+Places\s+([\d,\s]+)', f[0])
            if tm:
                pl = [int(x) for x in re.findall(r'\d+', tm.group(3))]
                teamsec['teams'].append({'rank': len(teamsec['teams']) + 1, 'team': tm.group(1).strip(), 'score': int(tm.group(2)), 'places': pl})
            continue
        if loose and cur is None and cols is not None and f[0].isdigit() and teamsec is None and \
                any(c in cols for c in ('name', 'athlete', 'first name', 'last name', 'full name')):   # (a "Place Team Time" relay-total table is no race)
            cur = [XC_HINT or 'Mixed', '', 'Varsity', []]; raw_events.append(cur)
        if cur is not None and cols is None and len(f) >= 5 and f[0].isdigit() and re.fullmatch(XC_TIME, f[3]) and \
                not re.search(r'\d', f[1] + f[2] + f[4]):
            cols = ['place', 'first name', 'last name', 'time', 'school']   # a race with no header row ("1  Bryanna  Hagopian  21:59.5  Madison")
        if cur is None or cols is None or not f[0].isdigit(): continue
        if squeeze: f = [f[0]] + [x for x in f[1:] if x]
        row = dict(zip(cols, f))
        if 'full name' in row: row['name'] = row['full name']   # "PLACE Time Full Name School" (KVAC 2023)
        if 'athlete' in row: name = row['athlete']
        elif 'first name' in row: name = (row['first name'] + ' ' + row.get('last name', '')).strip()   # a row cut short before its last-name cell
        else: name = row.get('name', '')
        name = re.sub(r'\s*-\s+', '-', name)
        gr = ''
        mg = re.match(r'^(.*\S)\s+(FR|SO|JR|SR)$', name)
        if row.get('grade', '').isdigit(): gr = row['grade']
        if mg: name = mg.group(1); gr = {'FR': '9', 'SO': '10', 'JR': '11', 'SR': '12'}[mg.group(2)]
        tm_ = row.get('time') or row.get('mark') or row.get('finals', '')
        mm = re.fullmatch(r'(\d+:\d{2}(?:\.\d+)?):00', tm_)   # "28:05:00" printed for 28:05
        if mm: tm_ = mm.group(1)
        mh = re.fullmatch(r'(\d{1,2}):(\d{2}):(\d{2})\.?', tm_)
        if mh and int(mh.group(1)) >= 2: tm_ = '%s:%s.%s' % mh.groups()   # "12:48:18": minutes, seconds, hundredths (Spruce Mountain MS 2026)
        md = re.fullmatch(r'(\d{1,2})\.(\d{2})', tm_) if loose else None
        if md and int(md.group(1)) >= 5 and int(md.group(2)) < 60: tm_ = md.group(1) + ':' + md.group(2)   # "9.26" typed for 9:26
        if not (re.fullmatch(XC_TIME, tm_) or tm_ in XC_STATUS): note('XCTAB?', ln); continue
        if (row.get('team') or row.get('school', '')) in ('??', ''): note('XCTAB?', ln); continue   # school unknown in the source
        sch_ = row.get('team') or row.get('school', '')
        mgs = re.fullmatch(r'(\S.*?)\s+([5-9]|1[0-2])', sch_)
        if mgs and not gr: sch_, gr = mgs.group(1), mgs.group(2)   # "NYA 9": the grade typed after the school
        r = {'place': int(f[0]), 'athlete': xc_name(name), 'school': sch_, 'grade': gr, 'result': tm_, 'type': 'Finals'}
        for k_ in ('team_points', 'points', 'score', 'scoring'):
            if row.get(k_, '').isdigit() and int(row[k_]) > 0: r['team_place'] = int(row[k_])   # 0: a runner who does not score
        cur[3].append(r)
    return xc_finish([tuple(e) for e in raw_events], raw_rank)
def parse_xc_ria(text):
    """Run In A Race sheets: "Place Bib # Name Time Pace Grade Team Name" (or "... Grade School"), then "Team Scores / Place Score Team Name"."""
    evs = []; rk = []; cur = None; ts = None
    for ln in text.split('\n'):
        h = xc_header(ln)
        if h: cur = (h[0], h[1], h[2], []); evs.append(cur); ts = None; continue
        if (re.match(r'\s*Team Scores', ln) or re.match(r'\s*Place\s+Score\s+Team Name', ln)) and cur:
            ts = []; rk.append((cur[0], cur[2], 'Team Scores', ts)); continue
        if ts is not None:
            m = re.match(r'\s*(\d+)\s+(\d+)\s+(\S.*?)\s*$', ln)
            if m: ts.append({'rank': int(m.group(1)), 'team': m.group(3), 'score': int(m.group(2))})
            continue
        m = re.match(r'\s*(\d+)\s+\d+\s+(\S.*?)\s+(%s)\s+(?:\d+:\d\d\s+)?(?:(\d{1,2})\s+)?([A-Za-z].*?)\s*$' % XC_TIME, ln)   # pace and grade (or year, age) columns optional; a team scorer's line ends in a number
        if m and cur: cur[3].append({'place': int(m.group(1)), 'athlete': xc_name(m.group(2)), 'school': m.group(5), 'grade': m.group(4) or '', 'result': m.group(3), 'type': 'Finals'})
    return xc_finish(evs, rk)
def _ruler_cut(ln, cols):
    """A Five K Sport / Pine Tree row whose name fills its column ("Clifford Robbins-S South Portland  18:32"):
    place, team place and bib before the ruler's name column, the school after it (the ruler may stop there)."""
    nc = next((c for c in cols if c[2] == 'name'), None)
    if not nc:   # a header typed off its ruler ("Place TmPl    Name" over "===== ==== ===="): the name is the widest column before the school
        si = next((i for i, c in enumerate(cols) if c[2] in ('school', 'team')), len(cols))
        nc = max(cols[2:si] or [None], key=lambda c: (c[1] - c[0]) if c else 0)
    if not nc: return None
    a, b = nc[0], nc[1]
    pre = re.match(r'\s*(\d+)\s+(?:(\d+)\s+)?(\d+)\s*$', ln[:a])
    m = re.match(r'(.*?)\s+(?:[MFmf]\s+)?(?:(?:\d{1,2}|FR|SO|JR|SR)\s+)?([A-Za-z\'].*?)\s+(?:\d\s+)?(%s)\s*$' % XC_TIME, ln[b:])
    if not pre or not m or not ln[a:b].strip(): return None
    name = ln[a:b].strip() + m.group(1).strip()   # (a name run past its column: "Leggat-Ba|rr")
    r = {'place': int(pre.group(1)), 'athlete': xc_name(name), 'school': m.group(2).strip(), 'grade': '', 'result': m.group(3), 'type': 'Finals'}
    if pre.group(2): r['team_place'] = int(pre.group(2))
    return r
def parse_xc_ruler(text):
    """RunScore-style sheets laid out under an "=====" ruler (Pine Tree Race Services, 5K Sports,
    SparkFlashGap, Granite State): rows cut at the ruler's columns by backend/parsers/rulertable.py (a sex
    column splits a co-ed race in two, both halves sharing a mixed_race id); each race's "TEAM SCORE"
    block ("1. Ellsworth / 4 5 10 13 14 (20) (27) = 46") is read with it. A race whose header repeats
    after a page break with places running on is one race."""
    from backend.parsers.rulertable import RulerTableParser, _RULER
    import backend.fiveksport as fk
    text = re.sub(r'(?i)\bBoyss\b', 'Boys', text.replace('\xa0', ' '))
    lines = text.split('\n')
    hdrs = [i for i in range(len(lines) - 1) if _RULER.match(lines[i + 1]) and re.search(r'\bName\b', lines[i], re.I)]
    groups = []
    for k, i in enumerate(hdrs):
        tl = []; j = i; lo = hdrs[k - 1] + 2 if k else -1
        while j - 1 > lo:   # the race's titles: lines above its header, back to the last row or team-score line
            j -= 1; s_ = lines[j].strip()
            if not s_ or _RULER.match(lines[j]) or re.match(r'(?i)page\s+\d+$', s_): continue
            prev_ = next((lines[x].strip() for x in range(j - 1, lo, -1) if lines[x].strip()), '')
            if (re.match(r'\d+\.?\s', s_) and re.search(r'\d:\d\d', s_)) or re.match(r'\d+\.\s+[A-Za-z]', s_) or re.search(r'=\s*\d+\s*$', s_) \
                    or s_.startswith('*') or prev_.endswith(','): break   # a row, a team-score line, a team's runners
            tl.insert(0, s_)
            if len(tl) >= 8: break
        body = lines[i:hdrs[k + 1] if k + 1 < len(hdrs) else len(lines)]
        pl = [int(m.group(1)) for m in (re.match(r'\s*(\d+)\s+\S', x) for x in body[2:]) if m]
        g_ = groups[-1] if groups else None
        if g_ and pl and g_['last'] and pl[0] == g_['last'] + 1 and (not tl or set(tl) <= set(g_['titles']) or
                                                                     not re.search(r'(?i)\b(girls?|boys?|women|men)\b', ' '.join(tl))):
            g_['body'] += body; g_['last'] = pl[-1]; continue
        groups.append({'titles': tl, 'body': body, 'last': pl[-1] if pl else None})
    events, rank = [], []
    mixed = 0
    for g_ in groups:
        tl = [re.sub(r'(\d) (\d)/(\d)', lambda x: '%g' % (int(x.group(1)) + int(x.group(2)) / int(x.group(3))), x) for x in g_['titles']]   # "1 1/2 Miles"
        txt = '\n'.join(tl + g_['body'])
        evs = RulerTableParser().parse(txt, '', 'XC')['events']
        if not evs: continue
        tt = ' '.join(tl)
        from backend.parsers.rulertable import _spans
        labs = [c[2] for c in RulerTableParser._columns(g_['body'][0], _spans(g_['body'][1]))]
        if not re.search(r'(?i)\b(girls?|boys?|women|men)\b', tt) and not any(l in ('g', 'sex', 'gen', 's', 'm/f') for l in labs):
            for e in evs: e['gender'] = 'Mixed'   # a co-ed race with no sex column: split by first names in main()
        div = ('JV' if re.search(r'(?i)junior[ -]varsity|\bJV\b|reserve', tt) else 'Freshman' if re.search(r'(?i)freshm', tt)
               else 'Middle School' if re.search(r'(?i)middle school|junior high', tt) and not re.search(r'(?i)middle school (xc|cross|home|meet|invit)', tt) else '')
        gr = re.search(r'(?i)\b(\d)(?:th|st|nd|rd)?(?: (?:and|&) (\d)(?:th|st|nd|rd)?)? grade', tt)
        if gr: div = gr.group(1) + 'th' + (' and ' + gr.group(2) + 'th' if gr.group(2) else '') + ' Grade'
        mid = None
        if any(e.get('mixed_race') is not None for e in evs): mid = mixed; mixed += 1
        first = len(events)
        for e in evs:
            e['event'] = e['event'] + (' ' + div if div else '')
            if mid is not None: e['mixed_race'] = mid
            events.append(e)
        tb = fk.read_team_scores(txt, evs[0]['gender'])
        if tb:
            m_ = re.search(r'\*+\s*(BOYS|GIRLS|MEN|WOMEN)\b', txt, re.I)
            gg = ({'boys': 'Boys', 'men': 'Boys'}.get(m_.group(1).lower(), 'Girls')) if m_ else evs[0]['gender']
            e_ = next((e for e in events[first:] if e['gender'] == gg), events[first])
            for t in tb['teams']: t['score'] = int(t['score']) if t['score'] == int(t['score']) else t['score']
            rank.append({'kind': 'xc', 'gender': e_['gender'], 'event_header': e_['event'], 'teams': tb['teams']})
    return events, rank
def parse_xc_lists(text):
    """Two plain layouts no other reader takes: "PLACE SCORE FINISHER TIME PACE TEAM" sheets (Andy Valley
    League 2009-10) with their "PLACE TEAM POINTS PLACES OF FINISHERS" block, and typed lists
    "1 Alexa Johnson (Narraguagus) 22:57" under "Girls" / "Boys" lines. A race the sheet does not name
    takes the file name's gender, else Mixed (first names decide later)."""
    evs = []; rk = []; cur = None; ts = None
    for ln in text.split('\n'):
        s_ = ln.strip()
        if re.fullmatch(r'(?i)(boys|girls)(?: results)?', s_):
            cur = (s_.split()[0].capitalize(), '', 'Varsity', []); evs.append(cur); ts = None; continue
        if re.match(r'\s*PLACE\s+TEAM\s+POINTS\s+PLACES', ln):
            ts = []; rk.append((cur[0] if cur else XC_HINT or 'Mixed', 'Varsity', 'Team Scores', ts)); continue
        if ts is not None:
            m = re.match(r'\s*(\d+)\s+(\S.*?)\s{2,}(\d+)((?:\s+\d+)+)\s+\d+:\d\d\s+\d+:\d\d\s*$', ln)
            if m: ts.append({'rank': int(m.group(1)), 'team': m.group(2), 'score': int(m.group(3)), 'places': [int(x) for x in m.group(4).split()]})
            continue
        m = re.match(r'\s*(\d+)\s+(?:(\d+)\s+)?([A-Za-z][^\d]*?)\s{2,}(%s)\s+\d+:\d\d\s+([A-Za-z].*?)\s*$' % XC_TIME, ln)
        p = re.match(r'\s*(\d+)\.?\s+(\S.*?)\s*\(([^)]+)\)\s*(%s)\s*$' % XC_TIME, ln) if not m else None
        if not (m or p): continue
        if cur is None: cur = (XC_HINT or 'Mixed', '', 'Varsity', []); evs.append(cur)
        if m:
            r = {'place': int(m.group(1)), 'athlete': xc_name(m.group(3)), 'school': m.group(5), 'grade': '', 'result': m.group(4), 'type': 'Finals'}
            if m.group(2): r['team_place'] = int(m.group(2))
        else:
            r = {'place': int(p.group(1)), 'athlete': xc_name(p.group(2)), 'school': p.group(3).strip(), 'grade': '', 'result': p.group(4), 'type': 'Finals'}
        cur[3].append(r)
    return xc_finish(evs, rk)
def xc_misread(events):
    """A third of the runners are numbers, or their schools are a sex and grade ("F 6 Windham") or a runner's name: the sheet's columns were misread."""
    R = [r for e in events for r in e['results']]
    bad = sum(1 for r in R if re.match(r'\d+(?:\s|$)', r.get('athlete') or '') or re.match(r'(?:[MF] \d+ |\d+(?:[:\s]|$)|HSB$)', r.get('school') or '') or ' Div ' in (r.get('school') or ''))
    return bool(R) and bad >= len(R) / 3
def xc_numbered_rows(t):
    """A sheet whose rows carry a bib and team place before the name ("1  95  1  NAME  0  LISBON  17:29  5:38": MVC and
    KVAC 2015-20), a sex and grade before the school ("F 6 Windham", Southern Maine MS Festival) or a division after it
    (WMC 2017, 2021), rewritten as "place  name  grade  school  time" rows parse_xc reads."""
    div = bool(re.search(r'(?i)School\s+Div\s+Time', t)); out = []; seen = False
    g = re.search(r'(?i)\b(boys|girls)\b', '\n'.join(t.split('\n')[:14])); g = g.group(1).capitalize() if g else XC_HINT
    dead = False
    at = [m.start(1) for m in re.finditer(r'(?m)^ *\d+ +(?:\d+ +){1,2}[^\W\d].*?\S {2,}([^\W\d].*) +\d +\d+:\d\d', t)] if div else []
    at = [x - t.rfind('\n', 0, x) - 1 for x in at]; sc0 = max(set(at), key=at.count) if at else 10 ** 6   # the column the schools start in
    jv = div and re.search(r'(?i)\bJV\b|Junior Varsity', '\n'.join(t.split('\n')[:10]))
    for ln in t.split('\n'):
        m = div and len(ln) > sc0 and re.match(r'(\s*\d+)\s+(?:\d+\s+){1,2}([^\W\d].*)$', ln[:sc0])   # an 18-letter name fills its column, one space from the school
        tm = m and re.match(r'([^\W\d].*?)\s+\d\s+(\d+:\d\d(?:\.\d+)?)', ln[sc0:])
        if tm: ln = '%s  %s  %s  %s' % (m.group(1), m.group(2).strip(), tm.group(1), tm.group(2))
        if jv and re.match(r'\s*(Boys|Girls) 5k Run\s*$', ln, re.I): ln = re.sub(r'(?i) 5k', ' JV 5k', ln)
        if seen and re.match(r'\s*Place\s+TEAM\s+Points', ln, re.I): dead = True   # the team scores, then each team's runners over again (MVC 2016)
        elif dead and xc_header(ln): dead = False
        if dead: continue
        if '\t' in ln.strip():   # "1 <tab> 47 <tab> 3.58 <tab> Name <tab> CAR <tab> 00:30.0 ... <tab> 0:16:56.46" (Caribou 2020: the last time is the runner's)
            c = [x.strip() for x in ln.split('\t') if x.strip()]
            nm = [x for x in c[1:] if re.search(r'[A-Za-z]{2}', x)]; tm = [x for x in c if re.fullmatch(r'(?:\d+:)?\d+:\d\d(?:\.\d+)?', x)]
            if c and c[0].isdigit() and len(nm) >= 2 and tm: ln = '%4s  %s  %s  %s' % (c[0], nm[0], nm[1], re.sub(r'^0:', '', tm[-1]))
        m = re.match(r"\s*(\d+)\s+(?:\d+\s+){0,2}(?:HSB\s+)?([^\W\d].*?)(?:\s{2,}|\s(?=[MFmf]\s+\d))(?:([MFmf])\s+)?(?:(\d{1,2})\s+)?([^\W\d].*?)\s+(?:([1-3])\s+)?(\d{1,2}:\d\d(?:\.\d+)?)(?:\s.*)?$", re.sub(r'(?<=\w)  (?=\w+ +[MF] \d)', ' ', ln).replace('\u2010', '-'))
        if m and not (m.group(6) and not div):
            if not seen and g and not any(xc_header(x) for x in out): out.append(g + ' 5k Run' if not re.search(r'(?i)1\.5 mile', t) else g + ' 1.5 Mile Run')
            seen = True; gr = m.group(4) if m.group(4) and 4 <= int(m.group(4)) <= 12 else ''
            out.append('  '.join(['%4s' % m.group(1), m.group(2).strip()] + ([gr] if gr else []) + [m.group(5).strip(), m.group(7)])); continue
        if not re.match(r'\s*(?:PLC|PL|Place)\b.*\bName\b', ln, re.I): out.append(ln)
    return '\n'.join(out)
def parse_xc_any(t):
    t = re.sub(r'(?m)^(\s*\d+\s.*\d:\d\d(?:\.\d)?)\s+\d+\.00\s*$', r'\1', t)   # a team place as "1.00" under PACE was read as the time (St. Dom's 2017)
    t = re.sub(r'(?m)^(\s*)Boya\b', r'\1Boys', t)   # Freeport MS 2024's typo: the whole boys race was lost
    ev_, rk_ = parse_xc_any0(t)
    if xc_misread(ev_) or re.search(r'(?i)School\s+Div\s+Time', t):
        e2, r2 = parse_xc_any0(xc_numbered_rows(t))
        if sum(len(e['results']) for e in e2) >= 0.4 * sum(len(e['results']) for e in ev_) and not xc_misread(e2): return e2, r2
    return ev_, rk_
def parse_xc_any0(t):
    ev_, rk_ = _parse_xc_any(t)
    if not any(e['results'] for e in ev_):   # (a fallback's read replaces the strict one only when it found runners:
        from backend.parsers.rulertable import RulerTableParser   # a file of team scores alone keeps its blocks)
        for fb in ([parse_xc_ruler] if RulerTableParser.matches(t.replace('\xa0', ' ')) else []) + [parse_xc_lists, parse_xc_columns, parse_xc_freetext]:
            e2, r2 = fb(t)
            if any(e['results'] for e in e2): return e2, r2
    return ev_, rk_
def _xc_dist(text):
    """'2.0 MILES', 'Distance: 2.75 miles', '5K' -> the race label's distance ('2 Mile', '2.75 Mile', '5k'), else ''."""
    d = re.search(r'(?i)(\d+(?:\.\d+)?)\s*(k|km|miles?|mi)\b', text)
    if not d: return ''
    return ('%g' % float(d.group(1))) + ('k' if d.group(2).lower().startswith('k') else ' Mile')
def parse_xc_columns(t):
    """Tab tables read by their header row (sheets typed into a spreadsheet: 'Name School Place Time',
    'First Last PLACE TEAM BIB # Finish Time'), or, with no header, rows of exactly name / school / time
    in finishing order. Gender from a BOYS/GIRLS word in the header, the lines above it or the file's
    title; distance from 'N MILES' / 'Distance: N miles' near the header (else none)."""
    lines = t.split('\n'); evs = []; cur = None; cols = None
    hint = 'Boys' if re.search(r'(?i)\bboys?\b|\bmen\b', lines[0] if lines else '') else 'Girls' if re.search(r'(?i)\bgirls?\b|\bwomen\b', lines[0] if lines else '') else (XC_HINT or '')
    for li, ln in enumerate(lines):
        cells = [c.strip() for c in ln.split('\t')]
        low = [c.lower() for c in cells]
        if len([c for c in cells if c]) == 1 and re.fullmatch(r'(?i)(boys?|girls?|men|women)(\s.*)?', next(c for c in cells if c)):
            hint = 'Girls' if re.match(r'(?i)girl|women', next(c for c in cells if c)) else 'Boys'; continue
        name_c = next((i for i, c in enumerate(low) if c in ('name', 'athlete', 'runner', 'athlete name')), None)
        first_c = next((i for i, c in enumerate(low) if c in ('first', 'first name')), None); last_c = next((i for i, c in enumerate(low) if c in ('last', 'last name')), None)
        time_c = next((i for i, c in enumerate(low) if c in ('time', 'finish time', 'final time', 'finals', 'mark', 'finish')), None)
        if time_c is not None and (name_c is not None or (first_c is not None and last_c is not None)):
            g = 'Boys' if re.search(r'(?i)\bboys?\b', ln) else 'Girls' if re.search(r'(?i)\bgirls?\b', ln) else ''
            near = ' '.join(lines[max(0, li - 6):li + 2])
            if not g:
                gm = re.findall(r'(?i)\b(boys?|girls?)\b', ' '.join(lines[max(0, li - 6):li]))
                g = ('Girls' if gm[-1].lower().startswith('g') else 'Boys') if gm else hint
            cols = dict(name=name_c, first=first_c, last=last_c, time=time_c,
                        place=next((i for i, c in enumerate(low) if c in ('place', 'pl', 'plc')), None),
                        school=next((i for i, c in enumerate(low) if c in ('school', 'team', 'team name')), None),
                        grade=next((i for i, c in enumerate(low) if c in ('grade', 'gr', 'yr', 'year')), None))
            cur = [g, _xc_dist(near), 'Varsity', []]; evs.append(cur); continue
        if cur is None or cols is None: continue
        get = lambda k: cells[cols[k]] if cols.get(k) is not None and cols[k] < len(cells) else ''
        tm = get('time'); mm = re.fullmatch(r'0:(\d{1,2}:\d{2}(?:\.\d+)?)', tm)
        if mm: tm = mm.group(1)
        name = get('name') or (get('first') + ' ' + get('last')).strip()
        if not name or not re.fullmatch(XC_TIME, tm): continue
        pl = get('place'); place = int(pl) if pl.isdigit() else len(cur[3]) + 1
        r = {'place': place, 'athlete': xc_name(name), 'school': get('school'), 'grade': get('grade') if get('grade').isdigit() else '', 'result': tm, 'type': 'Finals'}
        cur[3].append(r)
    if not any(e[3] for e in evs):   # no header: [place, (team place), name, school, time], [name, school, time] or [name, time, school], in finishing order
        rows = []
        for ln in lines:
            cells = [c.strip() for c in ln.split('\t') if c.strip()]
            pl = None
            while cells and cells[0].isdigit(): pl = int(cells[0]) if pl is None else pl; cells = cells[1:]
            tix = [i for i, c in enumerate(cells) if re.fullmatch(XC_TIME, c)]
            txt = [c for c in cells if not re.fullmatch(XC_TIME, c)]
            if len(cells) == 3 and len(tix) == 1 and len(txt) == 2 and all(re.search(r'[A-Za-z]', c) and not re.search(r'\d', c) for c in txt):
                rows.append({'place': pl or len(rows) + 1, 'athlete': xc_name(txt[0]), 'school': txt[1], 'grade': '', 'result': cells[tix[0]], 'type': 'Finals'})
        if len(rows) >= 5:
            evs = [[hint, _xc_dist(' '.join(lines[:4])), 'Varsity', rows]]
    evs = [e for e in evs if e[3] and e[0]]
    return xc_finish([tuple(e) for e in evs], [])
def _split_school(words, year):
    """'Charlie Jones North Haven' -> ('Charlie Jones', 'North Haven'): the longest run of trailing words
    the school catalog places for the season, leaving at least two words of name; else None."""
    from backend import school_catalog as sc
    for k in range(min(5, len(words) - 2), 0, -1):
        cand = ' '.join(words[-k:])
        try:
            if sc.resolve(cand, year=str(year), season='XC'):
                return ' '.join(words[:-k]), cand
        except Exception:  # noqa: BLE001
            return None
    return None
def parse_xc_freetext(t):
    """Typed lists: '1. Charlie Jones North Haven 15:00', '1. Finn Miller- Hebron' with the time on the next
    line, or Kents Hill's three-line records ('1. 60' / 'Name' / '00:17:30.8 00:00:00.0 Boys KH'). A school
    is split off only where the catalog knows it."""
    year = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3].isdigit() else '2000'
    L = [l.strip() for l in t.split('\n')]
    by = {}
    i = 0
    while i < len(L):
        ln = L[i]
        m = re.match(r'^(\d+)\.\s+(\S.*?)\s+(%s)$' % XC_TIME, ln)
        if m:
            sp = _split_school(m.group(2).split(), year)
            if sp: by.setdefault(XC_HINT or 'Mixed', []).append({'place': int(m.group(1)), 'athlete': xc_name(sp[0]), 'school': sp[1], 'grade': '', 'result': m.group(3), 'type': 'Finals'})
            i += 1; continue
        m = re.match(r'^(\d+)\.\s+(\S.*?)\s*-\s+(\S.*)$', ln)
        if m and i + 1 < len(L) and re.fullmatch(XC_TIME, L[i + 1]):
            by.setdefault(XC_HINT or 'Mixed', []).append({'place': int(m.group(1)), 'athlete': xc_name(m.group(2)), 'school': m.group(3).strip(), 'grade': '', 'result': L[i + 1], 'type': 'Finals'})
            i += 2; continue
        m = re.match(r'^(\d+)\s+(?:(\d+)\s+)?\d+\s+([A-Za-z][^\d]*?)\s{2,}([A-Za-z][^\d]*?)\s{2,}(%s)$' % XC_TIME, ln)
        if m:   # Five K Sport sheet without its 'TmPl' header: place, team place, bib, NAME, SCHOOL, time
            hd = ' '.join(L[:12])
            g = 'Girls' if re.search(r'(?i)\bgirls?\b|\bwomen\b', hd) else 'Boys' if re.search(r'(?i)\bboys?\b|\bmen\b', hd) else (XC_HINT or 'Mixed')
            r_ = {'place': int(m.group(1)), 'athlete': xc_name(m.group(3)), 'school': m.group(4).strip(), 'grade': '', 'result': m.group(5), 'type': 'Finals'}
            if m.group(2): r_['team_place'] = int(m.group(2))
            by.setdefault(g, []).append(r_)
            i += 1; continue
        m = re.match(r'^(\d+)\.\s+\d*$', ln)
        if m and i + 2 < len(L):
            m3 = re.match(r'^(?:00:)?(%s)\s+\S+\s+(Boys|Girls|Men|Women)\s+(\S.*)$' % XC_TIME, L[i + 2].replace('\t', ' '))
            if m3 and re.search(r'[A-Za-z]', L[i + 1]):
                g = 'Girls' if m3.group(2) in ('Girls', 'Women') else 'Boys'
                by.setdefault(g, []).append({'place': int(m.group(1)), 'athlete': xc_name(L[i + 1]), 'school': m3.group(3).strip(), 'grade': '', 'result': m3.group(1), 'type': 'Finals'})
                i += 3; continue
        i += 1
    evs = []
    for g, rows in by.items():
        if len(rows) >= 5 and g != 'Mixed':
            rows.sort(key=lambda r: r['place'])
            evs.append((g, _xc_dist(' '.join(L[:8])), 'Varsity', rows))
    return xc_finish(evs, [])
def _parse_xc_any(t):
    if re.search(r'Pace\s+(?:(?:Grade|Year|Age)\s+)?(?:Team Name|School|Team)\b', t) or re.search(r'Bib #\s+Name\s+Time\s+(?:Pace\s+)?(?:Grade|Year|Age)\s+Team\b', t):
        return parse_xc_ria(t)   # Freeport sheets print "Grade  School"; others "Pace  Year  Team", "Time  Grade Team"
    lines_ = [l for l in t.split('\n') if l.strip()]
    if '\tFirst name\t' in t or (t.count('\t') > 5 and sum(1 for l in lines_ if '\t' in l.rstrip(' \t')) >= 0.3 * len(lines_)):   # a fixed-width sheet with a tabbed team block (or tab-padded line ends) is not a tab sheet
        ev_, rk_ = parse_xc_tab(t)
        if any(e['results'] for e in ev_): return ev_, rk_
        e2, r2 = parse_xc_tab(t, loose=True)
        if any(e['results'] for e in e2): return e2, r2
        e2, r2 = parse_xc(t)   # a fixed-width sheet with tabs between its columns
        if not any(e['results'] for e in e2): e2, r2 = parse_xc(t, loose=True)
        return (e2, r2) if any(e['results'] for e in e2) else (ev_, rk_)
    if re.search(r'^=+ =+ =+', t, re.M) and 'TmPl' in t:
        import backend.fiveksport as fk
        g = None; evs = []; rk = []
        parts = re.split(r'\n(?=(?:\d\w*(?: (?:and|&) \d\w*)? Grade )?(?:Girls|Boys|girls|boys) (?:(?:Varsity|JV|Junior Varsity) )?\d)', '\n' + t)
        for part in parts:
            h = xc_header(part.strip().split('\n')[0]) if part.strip() else None
            if not h: continue
            rows = []
            pl_ = part.split('\n'); cols_ = None
            for li_, ln in enumerate(pl_):
                if li_ + 1 < len(pl_) and re.search(r'\bName\b', ln) and re.match(r'\s*=+(?: +=+){3,}\s*$', pl_[li_ + 1]):
                    from backend.parsers.rulertable import RulerTableParser, _spans
                    cols_ = RulerTableParser._columns(ln, _spans(pl_[li_ + 1]))
                m = re.match(r'\s*(\d+)\s+(?:(\d+)\s+)?(\d+)\s+(\S.*?)\s+[MFmf]\s+(?:\d{1,2}\s+)?([A-Za-z\'].*?)\s+(%s)\s*$' % XC_TIME, ln)
                if not m:   # no gender column (Poland): name, optional year, school, time split by runs of spaces
                    m2 = re.match(r'\s*(\d+)\s+(?:(\d+)\s+)?(\d+)\s+(\S.*?)\s{2,}(?:\d{1,2}\s+)?([A-Za-z]\S*(?: \S+)*?)\s{2,}(%s)\s*$' % XC_TIME, ln)
                    m = m2
                if m:
                    r = {'place': int(m.group(1)), 'athlete': xc_name(m.group(4)), 'school': m.group(5), 'grade': '', 'result': m.group(6), 'type': 'Finals'}
                    if m.group(2): r['team_place'] = int(m.group(2))
                    rows.append(r)
                elif cols_ and re.match(r'\s*\d+\s+(?:\d+\s+)?\d+\s+\S', ln):   # a name filling its column, one space before the school: cut at the ruler's name column
                    r = _ruler_cut(ln, cols_)
                    if r: rows.append(r)
            evs.append((h[0], h[1], h[2], rows))
            tb = fk.read_team_scores(part, h[0])
            if tb:
                for t in tb['teams']: t['score'] = int(t['score']) if t['score'] == int(t['score']) else t['score']
                rk.append((h[0], h[2], 'Team Score', tb['teams']))
        if not any(e[3] for e in evs):
            # no "Boys 5k" title line: Five K Sport / Pine Tree sheets put the race in the heading block
            # ("Boys Invitational Meet", "3.1 Miles", "DISTANCE: 5K"): read gender and distance there
            evs, rk = [], []
            lines = t.split('\n')
            starts = [i for i, ln in enumerate(lines) if 'TmPl' in ln]
            for si, st in enumerate(starts):
                head = ' '.join(lines[max(0, st - 12):st])
                g = re.search(r'(?i)\b(boys|girls|men|women)\b', head)
                d = re.search(r'(?i)(\d+(?:\.\d+)?|\d,\d{3})\s*(k|km|miles?|meters?)\b', re.sub(r'(?i)(\d) (\d)/(\d)', lambda x: str(int(x.group(1)) + int(x.group(2)) / int(x.group(3))), head))
                if not g: continue
                gender = 'Girls' if g.group(1).lower() in ('girls', 'women') else 'Boys'
                if d:
                    num = float(d.group(1).replace(',', '')); unit = d.group(2).lower()
                    dist = '%gk' % (num / 1000) if unit.startswith('m') and not unit.startswith('mile') else ('%g' % num) + ('k' if unit.startswith('k') else ' Mile')
                else:
                    dist = '5k'
                div = 'JV' if re.search(r'(?i)junior varsity|\bJV\b', head) else 'Middle School' if re.search(r'(?i)middle school', head) else 'Varsity'
                body = lines[st:starts[si + 1] if si + 1 < len(starts) else len(lines)]
                rows = []; cols_ = None
                for li_, ln in enumerate(body):
                    if li_ + 1 < len(body) and re.search(r'\bName\b', ln) and re.match(r'\s*=+(?: +=+){3,}\s*$', body[li_ + 1]):
                        from backend.parsers.rulertable import RulerTableParser, _spans
                        cols_ = RulerTableParser._columns(ln, _spans(body[li_ + 1]))
                    m = re.match(r'\s*(\d+)\s+(?:(\d+)\s+)?(\d+)\s+(\S.*?)\s+[MFmf]\s+(?:\d{1,2}\s+)?([A-Za-z\'].*?)\s+(%s)\s*$' % XC_TIME, ln) or \
                        re.match(r'\s*(\d+)\s+(?:(\d+)\s+)?(\d+)\s+(\S.*?)\s{2,}(?:\d{1,2}\s+)?([A-Za-z]\S*(?: \S+)*?)\s{2,}(%s)\s*$' % XC_TIME, ln)
                    if m:
                        r = {'place': int(m.group(1)), 'athlete': xc_name(m.group(4)), 'school': m.group(5), 'grade': '', 'result': m.group(6), 'type': 'Finals'}
                        if m.group(2): r['team_place'] = int(m.group(2))
                        rows.append(r)
                    elif cols_ and re.match(r'\s*\d+\s+(?:\d+\s+)?\d+\s+\S', ln):   # a name filling its column, one space before the school: cut at the ruler's name column
                        r = _ruler_cut(ln, cols_)
                        if r: rows.append(r)
                if rows:
                    evs.append((gender, dist, div, rows))
                    tb = fk.read_team_scores('\n'.join(body), gender)
                    if tb:
                        for tt in tb['teams']: tt['score'] = int(tt['score']) if tt['score'] == int(tt['score']) else tt['score']
                        rk.append((gender, div, 'Team Score', tb['teams']))
        return xc_finish(evs, rk)
    ev_, rk_ = parse_xc(t)
    if not any(e['results'] for e in ev_):
        e2, r2 = parse_xc(t, loose=True)
        if any(e['results'] for e in e2): return e2, r2
    return ev_, rk_

_XCCAT = {}
def xc_untruncate(sn):
    """A school the sheet cut short ("Camden Hills Regional High Sch", "Ellsworth Hi") -> the catalog's full name."""
    if sn in _XCCAT: return _XCCAT[sn]
    out = sn
    try:
        sys.path.insert(0, os.path.dirname(BASE))
        from backend import school_catalog as sc
        sid = sc.resolve(sn, year=2026, season='XC')
        full = (sc.info(sid) or {}).get('name') if sid else None
        if full and full != sn and len(sn) >= 6 and full.lower().startswith(sn.lower().rstrip('.')): out = full
    except Exception as ex:
        print('catalog?', ex, file=sys.stderr)
    _XCCAT[sn] = out
    return out
ABBR=dict(x.split('=') for x in os.environ.get('ABBR','').split(';') if x)
def _evname(t):
    t=re.sub(r'\s+',' ',t).strip()
    t=' '.join(w[:1].upper()+w[1:] if w[:1].isalpha() else w for w in t.split(' ')).replace('4X','4x')
    return norm_event(t)
def parse_tab5(text):
    """Hand-typed coach sheets: an event title line (or none), a 'Place Athlete Team Event time Points'
    header, rows 'pl <tab> Last, First <tab> Team <tab> event label <tab> mark <tab> points' (the label
    is sometimes missing; points sometimes glued to the mark: 11.9:10). Teams are abbreviations, mapped
    with ABBR="Lis=Lisbon High School;...". Gender is inherited from the previous title."""
    events=[]; cur=None; gender='Boys'; pend=False
    def newev(title):
        nonlocal gender,cur
        g=re.match(r'(boys|girls|men|women)\s+(.*)',title.strip(),re.I)
        if g: gender={'boys':'Boys','men':'Boys','girls':'Girls','women':'Girls'}[g.group(1).lower()]; title=g.group(2)
        ev=_evname(title)
        cur={'event':gender+' '+ev,'gender':gender,'is_relay':bool(re.search(r'Relay|\dx\d',ev)),'results':[]}
        events.append(cur)
    for ln in text.split(chr(10)):
        f=[x.strip() for x in ln.split(chr(9))]
        if not any(f): pend=True; continue
        if re.match(r'(pl|place)$',f[0],re.I):
            if pend: cur=None
            pend=False; continue
        if not f[0].isdigit():
            if len([x for x in f if x])==1 and f[0].lower()!='<pre>': newev(f[0]); pend=False; continue
            note('TAB5?',ln); continue
        pl=int(f[0]); rest=[x for x in f[1:]]
        if cur and cur['is_relay']:
            team=next((x for x in rest[:2] if x),''); tail=rest[2:] if rest[0] else rest[1:]
            tail=[x for x in rest[1:] if x and x!=team] if True else tail
            name=None
        else:
            name=rest[0]; team=rest[1]; tail=[x for x in rest[2:] if x]
        if cur is None:   # untitled event: its name is the label column
            lab=[x for x in tail if re.search(r'[A-Za-z]{3}',x)]
            newev(lab[0] if lab else 'Event')
        if tail and re.search(r'[A-Za-z]{3}',tail[0]): tail=tail[1:]
        mk=None
        if cur['is_relay'] and len(tail)>=2 and re.fullmatch(r'\d',tail[0]) and re.fullmatch(r'\d{1,2}\.\d',tail[1]):
            mk='%s:%s'%(tail[0],tail[1].zfill(4)); print('RELAYFIX',repr(ln),file=sys.stderr)
        elif tail:
            t=tail[0]; m=re.fullmatch(MARK,t)
            if not m:
                g=re.match(r'(\d+:\d+\.\d+|\d+\.\d+)(?=:\d+$)',t)
                if g: mk=g.group(1)
            else: mk=clean_mark(t)
            if mk is None and m: mk=clean_mark(t)
        if not mk: note('TAB5MARK?',ln); continue
        sc=ABBR.get(team,team)
        if cur['is_relay']: r={'place':pl,'school':sc,'result':mk,'athletes':[],'type':'Finals'}
        else: r={'place':pl,'athlete':name,'school':sc,'grade':'','result':mk,'type':'Finals'}
        cur['results'].append(r)
    return [e for e in events if e['results']],[]
CANON=[ # school-name expansions; every rule anchored to the start of the name
    (r'^upper kennebec','Upper Kennebec Valley High School'),(r'^me acad','Maine Academy of Natural Sciences'),(r'^med$','Medomak Valley High School'),(r'^elgo$','Edward Little High School'),
    (r'^hwood$','Marshwood High School'),(r'^br14$|^brhs$|^brun$|^brunswick','Brunswick High School'),(r'^gtr\.? houlton','Houlton High School'),(r'^maine cen','Maine Central Institute'),(r'^maine school of','Maine School of Science and Mathematics'),
    (r'^no\.? ?yarm|^northyarm','North Yarmouth Academy'),(r'^sp red','South Portland High School'),(r'^valley$','Mountain Valley High School'),(r'^saints$','St. Dominic Academy'),
    (r'^poland','Poland Regional High School'),(r'^bangor chr','Bangor Christian School'),(r'^bangor( high|^ h\.?s\.?)?$|^ban$','Bangor High School'),(r'^dexter|^dex$','Dexter Regional High School'),
    (r'^calais','Calais High School'),(r'^old town|^ot$','Old Town High School'),(r'^piscataquis|^pchs$','Piscataquis Community High School'),(r'^penquis|^pen$','Penquis Valley High School'),
    (r'^searsport|^srpt$','Searsport District High School'),(r'^wash(ington)?\.? acad','Washington Academy'),(r'^jonesport','Jonesport-Beals High School'),(r'^f(or)?t\.? ?fairfield|^ffd$','Fort Fairfield High School'),
    (r'^(grtr|^greater)\.? houlton|^houlton','Houlton High School'),(r'^washburn','Washburn District High School'),(r'^katahdin','Katahdin High School'),(r'^f(or)?t\.? ?kent|^ftk$','Fort Kent Community High School'),
    (r'^foxcroft|^fox$','Foxcroft Academy'),(r'^john bapst|^jb$','John Bapst Memorial High School'),(r'^mattanawcook|^mat$','Mattanawcook Academy'),(r'^central( high|^ h\.?s\.?)?$|^cent?$','Central High School'),
    (r'^greenville|^grn$','Greenville High School'),(r'^narraguagus|^nar$','Narraguagus High School'),(r'^caribou|^car$','Caribou High School'),(r'^presque isle|^pi$','Presque Isle High School'),
    (r'^sumner|^sum$','Sumner Memorial High School'),(r'^ellsworth|^ell$','Ellsworth High School'),(r'^bucksport|^buc$','Bucksport High School'),(r'^cal$','Calais High School'),
    (r'^hampden','Hampden Academy'),(r'^orono','Orono High School'),(r'^hermon','Hermon High School'),(r'^bucksport','Bucksport High School'),
    (r'^bangor christian','Bangor Christian School'),(r'^gng$|^gray.?new','Gray-New Gloucester High School'),(r'^khs|^kennebunk','Kennebunk High School'),(r'^madison','Madison High School'),
    (r'^gould','Gould Academy'),(r'^wiscasset','Wiscasset High School'),(r'^nya$|^north yarmouth','North Yarmouth Academy'),(r'^(mount|^mt\.?) abram','Mount Abram High School'),
    (r'^(st\.?|^saint) dom','St. Dominic Academy'),(r'^sacopee','Sacopee Valley High School'),(r'^wells','Wells High School'),(r'^traip','Traip Academy'),
    (r'^york','York High School'),(r'^hebron','Hebron Academy'),(r'^carrabec','Carrabec High School'),(r'^old orchard|^oob$','Old Orchard Beach High School'),
    (r'^prhs$|^poland','Poland Regional High School'),(r'^frpt$|^freeport','Freeport High School'),(r'^dragons$|^brunswick','Brunswick High School'),(r'^lac$','Lincoln Academy'),
    (r'^mess','Messalonskee High School'),(r'^medomak','Medomak Valley High School'),(r'^mcs$','Maranacook Community School'),(r'^kh$','Kents Hill School'),
    (r'^bidd','Biddeford High School'),(r'^bonny|^be$','Bonny Eagle High School'),(r'^chev','Cheverus High School'),(r'^deering|^deer$','Deering High School'),
    (r'^gorh|^gorham','Gorham High School'),(r'^marsh|^mswd|^hawks$','Marshwood High School'),(r'^massab|^mass$','Massabesic High School'),(r'^noble|^nobl','Noble High School'),
    (r'^portland|^ptld','Portland High School'),(r'^scarb|^scar$','Scarborough High School'),(r'^sanf','Sanford High School'),(r'^so(uth)?\.? ?port|^sp$','South Portland High School'),
    (r'^thorn|^ta$','Thornton Academy'),(r'^westb|^west$','Westbrook High School'),(r'^wind','Windham High School'),(r'^mcau','Catherine McAuley High School'),
    (r'^mdi$|^mt\.? desert|^mount desert','Mount Desert Island High School'),(r'^sumner','Sumner Memorial High School'),(r'^george stevens|^gsa$','George Stevens Academy'),(r'^mtb$|^mt\.? blue|^mount blue','Mount Blue High School'),
    (r'^mta|^mt\.? ararat|^mount ararat','Mount Ararat High School'),(r'^gahs$|^gardiner','Gardiner Area High School'),(r'^oshs$|^oceanside','Oceanside High School'),(r'^leavitt','Leavitt Area High School'),
    (r'^edward little|^el$|^elhs','Edward Little High School'),(r'^lawrence','Lawrence High School'),(r'^waterville|^wtvl','Waterville High School'),(r'^mci$|^maine central inst','Maine Central Institute'),
    (r'^lewiston|^lhs$','Lewiston High School'),(r'^oxford hills|^oxhl|^ohhs|^ohs$','Oxford Hills High School'),(r'^morse','Morse High School'),(r'^lisbon','Lisbon High School'),
    (r'^cony','Cony High School'),(r'^skowhegan','Skowhegan Area High School'),(r'^nokomis','Nokomis Regional High School'),(r'^belfast','Belfast Area High School'),
    (r'^mt\.? ?(view|^v)$|^mount view|^mvhs$','Mount View High School'),(r'^winslow|^win$','Winslow High School'),(r'^spruce','Spruce Mountain High School'),(r'^monmouth|^mon$','Monmouth Academy'),
    (r'^hall[- ]?dale','Hall-Dale High School'),(r'^camden','Camden Hills Regional High School'),(r'^erskine','Erskine Academy'),(r'^brewer','Brewer High School'),
    (r'^kents hill','Kents Hill School'),(r'^maranacook|^marancook','Maranacook Community School'),(r'^waterville|^wtvl','Waterville Senior High School'),(r'^north haven','North Haven Community School'),
    (r'^winthrop','Winthrop High School'),(r'^telstar','Telstar High School'),(r'^richmond','Richmond High School'),(r'^oak hill','Oak Hill High School'),
    (r'^st\.? dom','St. Dominic Academy'),(r'^boothbay','Boothbay Region High School'),(r'^dirigo','Dirigo High School'),(r'^mt\.? valley|^mountain valley','Mountain Valley High School'),
    (r'^falmouth','Falmouth High School'),(r'^greely','Greely High School'),(r'^yarmouth','Yarmouth High School'),(r'^cape','Cape Elizabeth High School'),
    (r'^seacoast','Seacoast Christian School'),(r'^lake region','Lake Region High School'),(r'^fryeburg','Fryeburg Academy'),(r'^waynflete','Waynflete School'),
    (r'^sacopee','Sacopee Valley High School'),(r'^nya$|^north yarmouth','North Yarmouth Academy'),(r'^gng$|^gray','Gray-New Gloucester High School'),(r'^york','York High School'),
    (r'^oob|^old orchard','Old Orchard Beach High School'),(r'^wells','Wells High School'),(r'^traip','Traip Academy'),(r'^sacopee','Sacopee Valley High School'),
    (r'^kennebunk','Kennebunk High School'),
]
def canon(sn):
    k=sn.lower().strip()
    # never turn a middle school, elementary or junior high into its high school
    if re.search(r'middle|\bm\.?s\.?$|\bms\b|\bj\.?h\.?$|jr\.? ?high|junior|elementary|\bgrade|\bcs\b|community school|\bk-?8\b', k): return sn
    from backend.school_catalog import shared_codes
    if k in shared_codes(): return sn   # a code two schools print: the catalog places it per meet
    if '/' in k: return sn   # 'Houlton/GHCA', 'Boothbay/Wiscasset': a co-op label, placed by the catalog
    for pat,nm in CANON:
        if re.search(pat,k): return nm
    return sn
CLASSFILES=bool(os.environ.get('CLASSFILES'))
MS_SEASON = {'Indoor': 'indoor', 'Outdoor': 'outdoor', 'XC': 'cc'}
def kind_of(name):
    n = name.lower()
    if re.search(r'middle|\bms\b|jr\.? high|junior high|grade|\b[5-8]th\b|elementary', n): return 'ms'
    if re.search(r'usatf|youth|junior olympic|\bjo\b|group [a-d]\b|age group', n): return 'youth'
    # a Maine high-school league meet held at a college ("KVAC: ... @ Bowdoin", "SMAA makeup
    # @ Colby"), the Bowdoin high-school relays and the USM Relays are high-school meets
    if re.search(r'\b(kvac|smaa|emitl|wmc|pvc|mvc|mpa)\b|high school|usm (new year.s )?relays', n): return 'hs'
    if re.search(r'college|collegiate|university|ncaa|\barmy\b|\bnavy\b|\bair force\b|nescac|\bcolby\b|bates|bowdoin(?! relays)|\bumaine\b|husson|\bume\b|usm\b', n): return 'college'
    if re.search(r'twilight|road race|\b5k\b|masters|open\b', n): return 'open'
    return 'hs'
LIST_ROW = re.compile(r'<li class="meet-row"\s+data-meet-id="(\d+)".*?meet-row__day">([^<]+)<.*?<a class="meet-row__name" href="([^"]+)">([^<]+)</a>(?:\s*<span class="meet-row__venue">([^<]*)</span>)?', re.S)
# MileSplit's own level tag (the list page's Level filter) -> our kind; it outranks the name guess
MS_LEVEL_KIND = {'college': 'college', 'youth': 'youth', 'open': 'open', 'pro': 'open', 'ms': 'ms'}
def list_pages(year, season, level='', fresh=False):
    """[(id, day, href, name, venue)] of every page of one season's meet list (one level, or all).
    fresh: refetch the list pages instead of reading the cache (a season in progress gains meets)."""
    rows = []; seen = set()
    for page in range(1, 30):
        url = 'https://me.milesplit.com/results?year=%s&season=%s&page=%d' % (year, MS_SEASON[season], page) + ('&level=' + level if level else '')
        cache = 'list-%s-%s%s-%d.html' % (year, season, '-' + level if level else '', page)
        if fresh and os.path.exists(SP + cache): os.remove(SP + cache)
        h = get(url, cache)
        new = [r for r in LIST_ROW.findall(h) if r[0] not in seen]
        if not new: break
        seen.update(r[0] for r in new); rows += new
    return rows
def list_month(day):
    """month number of a list row's day ('Dec 5', 'Jan 30-31'), or None."""
    try: return time.strptime(day.strip().split('-')[0].strip().split()[0], '%b').tm_mon
    except (ValueError, IndexError): return None
def list_sources(year, season):
    """[(MileSplit list year, months kept)] that make up our season. MileSplit files meets by
    calendar year, so our Indoor YEAR (winter YEAR-1/YEAR) is that year's Jan-Jun meets plus the
    previous year's Jul-Dec meets (EMITL Meet 1A/1B 2027 were on Dec 4/5 2026, listed under 2026)."""
    year = int(year)
    if season == 'Indoor':
        return [(year, set(range(1, 7))), (year - 1, set(range(7, 13)))]
    return [(year, None)]
def listing(year, season, fresh=False):
    meets = []
    level_of = {}
    every = []   # (id, day, href, name, venue, list year)
    for ly, months in list_sources(year, season):
        rows_all = list_pages(ly, season, fresh=fresh)
        for lv, kind in MS_LEVEL_KIND.items():
            rows = list_pages(ly, season, lv, fresh=fresh)
            if len(rows) >= 0.8 * len(rows_all):
                continue   # a level with no meets returns the whole list (MileSplit's 'pro' for Maine)
            for r in rows:
                level_of[r[0]] = kind
        every += [r + (ly,) for r in rows_all if months is None or list_month(r[1]) in months]
    for mid, day, href, name, venue, ly in every:
        name = html.unescape(name).strip()
        try:
            date = time.strftime('%Y-%m-%d', time.strptime('%s %s' % (day.strip().split('-')[0].strip(), ly), '%b %d %Y'))
        except ValueError:
            date = None
        m = {'id': mid, 'name': name, 'date': date, 'venue': html.unescape(venue or '').strip(),
             'url': href.replace('/results', ''), 'kind': level_of.get(mid) or kind_of(name)}
        if mid in level_of: m['kind_source'] = 'milesplit level'
        meets.append(m)
    out = os.path.join(BASE, 'data', 'meet_listings', 'milesplit-%s-%s.json' % (year, season))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):   # keep readers' verdicts (match, kind, note) across re-listing
        old = {m['id']: m for m in json.load(open(out))['meets']}
        for m in meets:
            for k in ('match', 'note'):
                if k in old.get(m['id'], {}): m[k] = old[m['id']][k]
            if old.get(m['id'], {}).get('kind_checked'): m['kind'] = old[m['id']]['kind']; m['kind_checked'] = True
    json.dump({'site': 'milesplit', 'year': int(year), 'season': season,
               'listed': 'https://me.milesplit.com/results?year=%s&season=%s' % (year, MS_SEASON[season]),
               'meets': meets}, open(out, 'w'), indent=1)
    print('LISTED', len(meets), 'meets ->', out)
def live_gaps(doc):
    """What a MileSplit results text left out that MileSplit Live (milesplit.live/meets/<id>)
    shows: the raw and 'Completed' texts can drop whole events (EMITL Meet 1B 2027: all four
    relays), relay legs (Meet 1A: schools only) and the team scores. A list of gaps for one
    parsed file; read them on Live (docs/agents/missing-meets.md, "MileSplit Live")."""
    evs = doc.get('events', [])
    gaps = []
    if not doc.get('team_rankings'):
        gaps.append('no team scores')
    rel = [e for e in evs if e.get('is_relay')]
    if evs and not rel:
        gaps.append('no relays')
    for g in ('Girls', 'Boys'):
        have = [e for e in rel if e.get('gender') == g]
        if any(e.get('gender') == g for e in evs) and rel and not have:
            gaps.append(f'no {g.lower()} relays')
    for e in rel:
        rows = [r for r in e.get('results', []) if (r.get('result') or '').upper() not in ('DQ', 'DNS', 'DNF', 'NT')]
        if rows and not all(r.get('athletes') for r in rows):
            gaps.append(f"{e['event']}: legs missing")
        if not e.get('results'):
            gaps.append(f"{e['event']}: no rows")
    return gaps


def live_url(stem):
    """The meet's MileSplit Live page, from the cached me.milesplit.com pages (None if it has none)."""
    slug = stem[3:] if stem.startswith('ms-') else stem
    for f in sorted(os.listdir(SP)):
        if f.split('-', 1)[-1].startswith(slug) and f.endswith('.html'):
            m = re.search(r'https?://milesplit\.live/meets/\d+', open(SP + f, errors='replace').read())
            if m:
                return m.group(0).replace('http:', 'https:')
    return None


def leg_without_grade(leg):
    """A relay leg printed with its grade after the name ("Kubwimana, Ian 6t", "Ball, Kelsey 9"):
    the name alone. Grades 4-12, optionally with a 't'/'th' tag."""
    return re.sub(r'\s+(?:[4-9]|1[0-2])(?:t|th)?$', '', leg.strip())


def drop_nickname(name):
    """"Carmen (Scar) Brown" -> "Carmen Brown"; the sheet's name column cuts some short
    ("Abigail (Abb Dorrington"); "Nolan Circo (H)" (a co-op member's home-school mark) -> "Nolan Circo"."""
    out = re.sub(r'\s*\((?:[A-Z][A-Za-z.\'-]{0,11})\)?(?=\s|$)', '', name)
    return re.sub(r'\s+', ' ', out).strip() or name
def superseded(files):
    """Drop a posting that a same-named "Updated"/"Revised"/"Corrected" posting replaces:
    "Results" + "Updated Results 12/15" (2026 Falcon/Patriot Jam) reads only the update,
    which corrects marks; reading both stores a runner's old and new marks side by side."""
    def base(n):
        n = re.sub(r'(?i)\b(updated|revised|corrected)\b|\(\s*\)|\b\d{1,2}/\d{1,2}(/\d{2,4})?\b', ' ', n)
        return re.sub(r'[^a-z]+', ' ', n.lower()).strip()
    upd = {base(f['name']) for f in files if re.search(r'(?i)\b(updated|revised|corrected)\b', f['name'])}
    return [f for f in files if re.search(r'(?i)\b(updated|revised|corrected)\b', f['name']) or base(f['name']) not in upd]
MISSES = re.compile(r'(?i)\s*\(\s*(?:no|\d+)\s+miss(?:es)?\b[^)]*\)')
NOT_RESULTS = re.compile(r'(?i)\bentries\b|\bentry list\b|\bco[n]?verted\b|\bmeet program\b|\bheat sheet\b|\bpsych sheet\b')


def drop_reposted(events, e):
    """One meet posted twice, as MileSplit's own sheet and as the Hy-Tek file (WMC week 5 2026):
    a row an earlier file (events) already holds (same event, runner, mark) is not a second result.
    A race the earlier file holds nearly row for row (2026 So. Portland MS) also loses its rows
    0.01 s off ("16.94" beside "16.95": one posting rounds up, the other cuts). Returns e's races
    that keep any row."""
    def _mv(m):   # a mark by value: "16-05.75" is "16-5.75", "1:02.40" is "1:02.4"
        fm = re.fullmatch(r'(\d+)-(\d+(?:\.\d+)?)', m or '')
        if fm: return round(int(fm.group(1)) * 12 + float(fm.group(2)), 2)
        tm = re.fullmatch(r'(?:(\d+):)?(\d+(?:\.\d+)?)', m or '')
        return round(int(tm.group(1) or 0) * 60 + float(tm.group(2)), 2) if tm else m
    def _ek(name):   # one race under both pages' names: "Boys Varsity 100 Meters" / "Boys 100 Meter Dash", "Girls Middle School
        # 100 Meter" / "Girls 100 Meter Dash", "Boys 6th 100 Meter" / "Boys 100 Meter Dash 6th grade", "Boys Varsity Discus" / "Boys Discus Throw"
        n = re.sub(r'race\s+walk', 'racewalk', re.sub(r'(?<=\d)\s*m\b', ' ', name.lower()))
        return ' '.join(sorted(w for w in re.findall(r'[a-z0-9]+', n) if w not in ('varsity', 'meter', 'meters', 'dash', 'run', 'throw', 'middle', 'school', 'grade', 'division')))
    def _rk(ev, x): return (_ek(ev['event']), ' '.join(sorted(re.sub(r'[^a-z ]', '', (x.get('athlete') or x.get('school') or '').lower().replace(',', ' ')).split())), _mv(x.get('result')))
    held = defaultdict(list)
    for ev in events:
        for x in ev['results']:
            k = _rk(ev, x); held[(k[0], k[2])].append((k[1], (x.get('place'), x.get('type'))))
    def _held(ev, x, near):   # near: a time 0.01 off at the same place in the same round ("16.94" beside "16.95": one posting rounds up, the other cuts; a prelim and its final are two rounds)
        k = _rk(ev, x)
        if any(same_runner(k[1], n) for n, _ in held[(k[0], k[2])]): return True
        return near and isinstance(k[2], float) and '-' not in (x.get('result') or '-') and any(
            same_runner(k[1], n) and p == (x.get('place'), x.get('type')) for m in (round(k[2] - 0.01, 2), round(k[2] + 0.01, 2)) for n, p in held[(k[0], m)])
    # a second sheet of the same race in other units (MAISAD meet 4 2026: Hy-Tek tenths '11.3', '4:34.3' beside
    # '11.31', '4:34.26'; the championship's '103-07.50' beside '103-7', names cut at 18 letters 'Carlos Montes
    # de O'): same place and round, the same runner or a name cut from theirs, a mark within 0.1 s or 1 inch
    rows_ev = defaultdict(list)
    for ev in events:
        for x in ev['results']:
            rows_ev[_rk(ev, x)[0]].append(x)
    def _twin(ev, x):
        k = _rk(ev, x)
        if not isinstance(k[2], float) or x.get('place') is None:
            return None
        tol = 1.0 if '-' in (x.get('result') or '') else 0.1
        nm = (x.get('athlete') or x.get('school') or '').lower()
        for y in rows_ev[k[0]]:
            yk = _rk(ev, y); ym = (y.get('athlete') or y.get('school') or '').lower()
            if (y.get('place'), y.get('type')) == (x.get('place'), x.get('type')) and isinstance(yk[2], float) \
                    and abs(yk[2] - k[2]) <= tol + 1e-9 and ('-' in (y.get('result') or '')) == (tol == 1.0) \
                    and (same_runner(k[1], yk[1]) or (min(len(nm), len(ym)) >= 12 and (nm.startswith(ym) or ym.startswith(nm)))
                         # a relay is its school, printed two ways ('York' / 'York High School', 'Robert W Traip' / 'Traip Academ')
                         or (not x.get('athlete') and not y.get('athlete')
                             and set(re.findall(r'[a-z]{4,}', nm)) & set(re.findall(r'[a-z]{4,}', ym)) - {'high', 'school', 'schoo', 'academy', 'academ', 'regional'})
                         # the same mark at the same place, the name typed two ways ('Lillain' / 'Lillian Courtois')
                         or (yk[2] == k[2] and set(re.findall(r'[a-z]{4,}', nm)) & set(re.findall(r'[a-z]{4,}', ym)))):
                return y
        return None
    _dig = lambda m: len(re.sub(r'\D', '', m or ''))
    for ev in e:   # a race the earlier posting already holds nearly row for row (2026 So. Portland MS): its 0.01-off times are the same marks
        for x in ev['results']:   # the copy that prints grades lends them to the kept row (Wells/York/Traip 2026: the Hy-Tek page has none)
            y = _twin(ev, x) if x.get('grade') else None
            if y is not None and not y.get('grade'):
                y['grade'] = x['grade']
        near = sum(_held(ev, x, True) for x in ev['results']) >= 0.5 * len(ev['results'])   # (one row is enough: the rest of the race was an exact repeat)
        ev['results'] = [x for x in ev['results'] if not _held(ev, x, near)]
        twins = [(x, _twin(ev, x)) for x in ev['results']]
        nt = sum(1 for _, y in twins if y)
        if twins and (nt == len(twins) or (len(twins) >= 3 and nt >= 0.8 * len(twins))):
            for x, y in twins:
                if y and _dig(x.get('result')) > _dig(y.get('result')):
                    y['result'] = x['result']   # the kept row takes the mark printed to more digits
            ev['results'] = [x for x, y in twins if not y]
    return [ev for ev in e if ev['results']]


def cells_to_tab(t):
    """A spreadsheet pasted one cell per line ("1" / "Ashley Baez" / "Hyde" / "13.74", MAISAD 2021) as tab
    lines parse_tab reads; relay legs printed as surnames only are left out."""
    L=[x.strip() for x in t.split('\n')]; out=[]; rel=False; i=0
    while i<len(L):
        x=L[i]
        if re.match(r'(Girls|Boys)\s+\S',x) and not re.fullmatch(MARK,x):
            out.append(x); rel=bool(re.search(r'Relay|\dx\d',x)); i+=1; continue
        if re.fullmatch(r'\d{1,3}',x) and i+3<len(L) and re.fullmatch(MARK,L[i+3]) and L[i+1] and L[i+2]:
            out.append('\t'.join([x,L[i+2],L[i+3]] if rel else [x,L[i+1],L[i+2],L[i+3]])); i+=4; continue
        i+=1
    return '\n'.join(out)


def names_table(lines):
    """A typed table whose names sit in two cells ("Place / First Name / Last Name / [Grade] / Team / Finals",
    WMC and SMAA 2010-13) as "Place / Name / Grade / Team / Mark" lines; a row without a place keeps "--", and
    the empty numbered rows go. Read by position alone the first name was lost and the grade taken for the school."""
    out=[]; h=None; relay=False
    for l in lines:
        c=[x.strip() for x in l.split('\t')]; low=[x.lower() for x in c]; full=[x for x in c if x]
        mk=[i for i,x in enumerate(low) if x in ('finals','final','mark','time','result')]
        col=lambda *k: next((low.index(x) for x in k if x in low),None)
        if mk and 'team' in low and ('last name' in low or 'full name' in low or (low[0]=='place' and 'grade' in low and 'name' not in low)):
            h=dict(f=col('first name','full name'),l=col('last name'),g=col('grade'),t=col('team'),m=mk[0],n=len(low))
            out.append('Place\tName\tGrade\tTeam\tMark'); continue
        ev=next((x for x in full if re.match(r'(?i)(varsity |jv )?(girls|boys)\b.*[a-z\d]',x)),None)
        if ev and len(full)<=2 and not (c[0].isdigit() and h):   # the event's line, its cell not always the first ("Place / Girls Discus")
            h=None; relay=bool(re.search(r'(?i)relay|\dx\d',ev)); out.append(ev); continue
        if h and len(c)<h['n'] and (not c[0] or c[0].isdigit()): c=c+['']*(h['n']-len(c))
        if h and len(c)>=h['n'] and (not c[0] or re.fullmatch(r'\d{1,3}|--+',c[0])):
            at=lambda k: c[h[k]] if h[k] is not None else ''
            m=re.sub(r"""^"?(\d{1,3})['’]\s*(\d{1,2}(?:\.\d+)?)?["”]*$""",lambda x: x.group(1)+'-'+(x.group(2) or '0'),at('m'))   # "51'8""
            m=re.sub(r'(?<=\d)-\.(?=\d)','-0.',m)
            nm,tm=(at('f')+' '+at('l')).strip(),at('t')
            if relay: nm,tm='',tm or nm   # a relay's team typed in the name cell
            if m and (nm or tm): out.append('\t'.join([c[0] or '--',nm,at('g'),tm,m]))
            continue
        if full: h=None
        out.append(l)
    return out


def tab_row(l):
    """A spreadsheet row shown as a table, as a tab line parse_tab reads: the empty row-number column and
    empty trailing cells cut, '1)' places as '1', "Girls' 80 meter hurdles" as a header (MAISAD 2022, CCC 2024)."""
    l=l.strip('\t ')
    l=re.sub(r'^(\d+)\)\s*(?=\t)',r'\1',l)
    l=re.sub(r"^(Girls|Boys)'s?\s",r'\1 ',l)
    c=l.split('\t')
    a=re.fullmatch(r"(\d{1,3}) ([A-Z][\w'.-]+(?: [\w'.-]+)+) ([A-Z][A-Za-z]{0,9}) ((?:%s))"%MARK,l) if len(c)==1 else None
    if a: return '\t'.join(a.groups())   # the whole row in one cell: "1 Rose Jenkins KH 4-10" (MAISAD 2021)
    if len(c)==6 and not c[4]: c=c[:4]+c[5:]
    if len(c)==5 and re.fullmatch(r'\d{1,3}',c[0]) and c[2] and c[3] and not any(re.search(r'\d',x) for x in c[1:4]) and not re.fullmatch(r'(?i)fr|so|jr|sr|[mf]',c[2]) and len(c[1].split())<2 and (re.fullmatch(MARK,re.sub(r' \d/\d$','',c[4])) or re.fullmatch(HMS,c[4])):
        return '\t'.join([c[0],(c[1]+' '+c[2]).strip(),c[3],c[4]])   # first and last name in two cells: "1 / Kate / Hall / Lake Region / 14-3" (WMC, SMAA 2012-13: the surname alone was read)
    if len(c)==2:   # place, name and team, mark run together in two cells: "1 Amanda Morgan" / "Hyde 27-05" (MAISAD 2021)
        a=re.fullmatch(r'(\d{1,3}) (\S.*)',c[0]); b=re.fullmatch(r'(\S.*?) ((?:%s))'%MARK,c[1])
        if a and b: l='\t'.join([a.group(1),a.group(2),b.group(1),b.group(2)])
    return l


def main():
    cmd, slug = sys.argv[1], sys.argv[2]
    if cmd == 'list':
        listing(sys.argv[2], sys.argv[3], fresh='--fresh' in sys.argv); return
    # MS_STAGE=<dir>: write to <dir>/<year>/<season>/ instead of parsed_results (backend/milesplit_bulk.py)
    OUT = os.path.join(os.environ.get('MS_STAGE') or os.path.join(BASE, 'data', 'parsed_results'), sys.argv[3], sys.argv[4]) + '/' if cmd == 'write' else ''
    if OUT: os.makedirs(OUT, exist_ok=True)
    date, files, title, h = meetinfo(slug)
    if cmd=='info':
        print(slug, date, title[:80], [(f['name'],f['id'],f['isMeetPro']) for f in files]); return
    events=[]; rank=[]; urls=[]; paywalled=[]; head=['','']; HEADYEARS=set(); programs=[]; news=[]
    kept=superseded(files)
    # an "Updated" posting that is a fraction of the one it would replace adds an event, it does not replace the
    # meet: 2025 Greely-York @ Poland "POLAND Updated" holds only the pole vault beside the 36-event "POLAND"
    def _text(f):
        q=SP+'%s-%s.html'%(slug,f['id'])
        return sum(len(x) for x in re.findall(r'<pre[^>]*>(.*?)</pre>',open(q,errors='ignore').read(),re.S)) if os.path.exists(q) else None
    upd=sum(_text(f) or 0 for f in kept if re.search(r'(?i)\b(updated|revised|corrected)\b',f['name']))
    files=[f for f in files if f in kept or ((_text(f) or 0) > 2*upd > 0)]
    for f in files:
        if str(f['id']) in os.environ.get('EXCLUDE','').split(','): continue
        u='https://%s/meets/%s/results/%s/raw'%(HOST,slug,f['id'])
        raw=get(u,'%s-%s.html'%(slug,f['id']))
        # not results: an entry list or meet program (seed marks), or a 'Converted' posting (yard-era
        # times turned into metric equivalents: 2011 SMAA Southwesterns, Expo weeks) beside the raw one
        ptitle=html.unescape((re.search(r'<title>(.*?)</title>',raw,re.S) or [None,''])[1] if re.search(r'<title>',raw) else '')
        if NOT_RESULTS.search(f['name'] or '') or NOT_RESULTS.search(ptitle) or re.search(r'^\s*Meet Program\s*$',raw[:4000],re.M):
            print('not results, skipped:',f['name'],'|',ptitle[:80]); continue
        pre=re.findall(r'<pre[^>]*>(.*?)</pre>',raw,re.S)
        if not pre:   # results typed into a spreadsheet are shown as a table, one row per line: read it as a tab sheet
            body=re.search(r'id="meetResultsBody"[^>]*>(.*?)</div>',raw,re.S)
            rows=re.findall(r'<tr[^>]*>(.*?)</tr>',body.group(1),re.S) if body else []
            if rows:
                lines=['\t'.join(html.unescape(re.sub(r'<[^>]+>','',c)).strip() for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>',r_,re.S)) for r_ in rows]
                lines=[tab_row(l) for l in names_table(lines)]
                pre=[html.escape(f['name']+'\n'+'\n'.join(lines))]
            elif body and re.search(r'\n\s*\d+\.?\s*\S.*\d:\d\d', body.group(1)):   # sheet text straight in the results div, no <pre> (2010-2016 RaceTab/Hy-Tek files, "1. Name Br 12:10" lists)
                pre=[re.sub(r'^\s*<pre\b(?:[^>\n]*>)?','',body.group(1))]   # an unclosed "<pre" or "<pre>" (2015, 2016 WMC girls) would eat the sheet up to its first '>' or hide it
        # MileSplit marks many files Pro (isMeetPro) yet shows their results to any visitor in the
        # formatted view, which a script fills in: a raw page without text is read there in a browser
        # (docs/agents/missing-meets.md), never listed as Pro only
        if not pre: print('no <pre> for',f['name'],'- read its formatted view in a browser'); paywalled.append(f['name']+' (no text)'); continue
        t=html.unescape(re.sub(r'<[^>]+>','',pre[0]))
        # a Hy-Tek meet program (entries with seed marks, printed before the meet) is not results: its
        # seeds were stored as marks (2023 Tripp MS, 2024 MVC at Hall-Dale, 2014 Bowdoin Relays)
        if re.search(r'(?m)^\s*(?:Meet Program|Heat Sheet|Psych Sheet)\s*$', '\n'.join(t.splitlines()[:12])):
            print('meet program, not results:', f['name']); programs.append(f['name']); continue
        t=re.sub(r'(?m)(?<=\d-)(\d{1,2}) (1/4|1/2|3/4)(?=\s|$)',lambda x: x.group(1)+{'1/4':'.25','1/2':'.50','3/4':'.75'}[x.group(2)],t)   # '41-6 1/2': a printed fraction of an inch (hand-typed tables, WMC and SMAA 2012)
        t=re.sub(r'(?m)(?<=\d\.\d\d)a(?=[ \t]|$)','',t)   # '11.48a', '1:06.83a': a fully automatic time's flag (Wells/York/Traip 2026 varsity page)
        t=re.sub(r"(?<=[\w.)])((?:Mt\. )?[A-Z][\w.]*(?: [A-Z][\w.]*)* Track Hy-Tek's MEET MANAGER\t)",r'\n\1',t)   # page header glued to the last row/leg before the page break
        if sys.argv[4]!='XC' and re.search(r'(?i)\t(last|full) name\t',t): t='\n'.join(names_table(t.split('\n')))
        if sys.argv[4]!='XC' and '\t' not in t and len(re.findall(r'(?m)^\d{1,3}\s*$',t))>=10 and len(re.findall(r'(?m)^[ \t]*\d{1,3}[ \t]+\S',t))<3: t=cells_to_tab(t)
        if sys.argv[4]!='XC' and milesplit_news.is_news(t):   # a newspaper summary: read after the other pages, and only for a sex they do not give
            news.append((t,'Girls' if re.search(r'(?i)girl|women',f['name']+' '+' '.join(re.findall(r' - ([^-]*)\(Raw\)',ptitle))) else 'Boys' if re.search(r'(?i)\bboy|\bmen\b',f['name']+' '+' '.join(re.findall(r' - ([^-]*)\(Raw\)',ptitle))) else None,u)); continue
        global XC_HINT
        XC_HINT=('Girls' if re.search(r'(?i)girl|women',f['name']) else 'Boys' if re.search(r'(?i)\bboy|\bmen\b',f['name']) else None)
        e,r=(parse_xc_any(t) if sys.argv[4]=='XC' else parse_tab5(t) if '\tEvent\t' in t else parse_tab(t) if t.count('\t')>5 else parse_bib(t) if BIB_HEAD.search(t) else read_racetab_or_hytek(t));
        if sys.argv[4]=='XC': xc_team_places(e,r)
        for ev in e:   # Hy-Tek relay legs with bibs ("Alana #70 Heggeman, Adalyn #71 Irish")
            for x in ev['results']:
                if x.get('athlete') and '#' in x['athlete']: x['athlete'] = re.sub(r'\s*#\s*\d+\b', '', x['athlete']).strip()
                if x.get('athlete') and '(' in x['athlete']: x['athlete'] = drop_nickname(MISSES.sub('', x['athlete']).strip())   # "Elena Owen (1 miss at 4-4)": a high-jump note typed after the name (CCC opener 2024)
                if x.get('athletes'): x['athletes'] = [drop_nickname(re.sub(r'\s*#\s*\d+\b', '', a).strip()) if '(' in a else re.sub(r'\s*#\s*\d+\b', '', a).strip() for a in x['athletes']]
        e = drop_reposted(events, e)
        for x_ in e+r: x_['_pg']=len(urls)
        events+=e; rank+=r; urls.append(u)
        cm=re.search(r'Class ([ABC])\b',f['name'])
        if cm and CLASSFILES:
            for x in e: x['event']+=' Class '+cm.group(1)
            for x in r: x['division']='Class '+cm.group(1)
        gs=[x['gender'] for x in e]
        for x in r:
            if not x['gender'] and gs: x['gender']=max(set(gs),key=gs.count)
        head=[x.strip() for x in t.strip().split('\n') if x.strip() and not re.match(r'(Licensed to|RaceTab|Results\s*$|Brewer High School - ME)',x.strip())][:2]
        _hd='\n'.join(x for x in t.strip().split('\n')[:12] if not re.search(r'(?i)\brec(or)?d?\b|\bcrse\b',x))
        # (a header date within 10 days of the listing confirms it: the other date is the title of a reused
        # meet file, 'MARSHWOOD-NOBLE - 5/19/2021' printed 5/3/2022, or a wrong computer clock)
        _near=False
        for mo,dd,yy in re.findall(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b',_hd):
            try: _near=_near or (date and abs((dt.date(int(yy),int(mo),int(dd))-dt.date.fromisoformat(date[:10])).days)<=10)
            except ValueError: pass
        for hy in re.findall(r'(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+(\d{4})|\b\d{1,2}/\d{1,2}/(\d{4})\b',_hd):
            hy=hy[0] or hy[1]
            if date and hy!=date[:4] and not _near: HEADYEARS.add(hy)   # a sheet dated another year than MileSplit's listing: last year's file posted again?
    for t,g,u in news:
        if not g and re.search(r'(?i)\b(boys|girls)\b',slug): g=re.search(r'(?i)\b(boys|girls)\b',slug).group(1).title()
        if not g and len(news)==2:   # the other summary is named for its sex
            o=[x[1] for x in news if x[2]!=u][0]; g={'Boys':'Girls','Girls':'Boys'}.get(o)
        if not g: print('newspaper summary of unknown sex, not read:',u); continue
        if any(x['gender']==g for x in events): continue
        e,un=milesplit_news.parse(t,g,season=sys.argv[4],level='ms' if os.environ.get('MSMODE') else None)
        for x in e: x['_pg']=len(urls)
        events+=e; urls.append(u); UNP.extend(un)
    names=set(re.sub(r'^Mt\.? ','Mount ',t['team']) for x in rank for t in x['teams'])|set(re.sub(r'^Mt\.? ','Mount ',r['school']) for e in events for r in e['results'])
    names=set(n for n in names if n)
    CODES={'BAN':'Bangor','OT':'Old Town','BRW':'Brewer','PEN':'Penquis','PCHS':'Piscataquis','NAR':'Narraguagus','MDI':'Mount Desert Island','MDIHS':'Mount Desert Island','HAM':'Hampden','CAL':'Calais','SUM':'Sumner','ELL':'Ellsworth','HOUL':'Houlton','GRNV':'Greenville','CAR':'Caribou','PI':'Presque Isle','FK':'Fort Kent','LIM':'Limestone','WSBN':'Woodland','HER':'Hermon','JB':'John Bapst','DEX':'Dexter','CEN':'Central','ORO':'Orono','FOX':'Foxcroft','GSA':'George Stevens','BUC':'Bucksport','MAT':'Mattanawcook','WA':'Washington Academy'}
    MASC=dict(x.split('=') for x in os.environ.get('MASC','').split(';') if x)
    # a meet's own codes, read from that meet (its name, team block, runners' other meets): backend/data/milesplit_codes.json
    _cf=os.path.join(BASE,'data','milesplit_codes.json')
    MEETCODES=(json.load(open(_cf)).get(slug.split('-')[0],{}).get('codes',{}) if os.path.exists(_cf) else {})
    _MC={k.lower():v for k,v in MEETCODES.items()}
    def mcode(x): return _MC.get(re.sub(r'\s+',' ',x).strip().lower())   # (as printed, any case: "SVALLEY")
    def full(sc):
        sc=re.sub(r'^Mt[.:]? ','Mount ',sc)   # ("Mt: Blue")
        stem=CODES.get(sc) if sc.isupper() or sc in ('Mt',) else None
        if sc=='MDI': stem='Mount Desert Island'
        if stem:
            c=sorted([t for t in names if t.lower().startswith(stem.lower()) and len(t)>len(stem)],key=len)
            return c[-1] if c else sc
        c=sorted([t for t in names if t.lower().startswith(sc.lower()) and t.lower()!=sc.lower() and len(t)>len(sc)],key=len)
        fam=set(re.sub(r'\s*(High School|HS|Academy|Memorial|Area)\s*$','',x) for x in c)
        return c[-1] if c and len(fam)==1 else sc
    MSRE=r'middl|\bm\.?s\.?$|\bj\.?h\.?$|junior|jr\.? ?high|elementary|community school|\bcs\b|\bk-?8\b|\(middle'
    allnames=[n for n in names if n]
    MSMODE=bool(os.environ.get('MSMODE')) or (bool(os.environ.get('CANON')) and sys.argv[4]=='XC' and allnames and sum(1 for n in allnames if re.search(MSRE,n,re.I))>=0.4*len(allnames))
    MSBARE={'presque isle':'Presque Isle Middle School','boothbay':'Boothbay Region Elementary School (middle grades)','deer isle':'Deer Isle-Stonington Elementary School','dedham':'Dedham School','brewer cs':'Brewer Community School','berwick academy':'Berwick Academy (middle grades)','berwick acad':'Berwick Academy (middle grades)','mcwm':'Maine Coast Waldorf MS','friends scho':'Friends School of Portland',"st. john's c":"St. John's Catholic School",'mountain view':'Mountain View School','beech hill':'Beech Hill School','cave hill':'Cave Hill School','north haven community':'North Haven Community School','lyman moore':'Lyman Moore Middle School','loranger':'Loranger Memorial School','loranger old orchard beach':'Loranger Memorial School','maine coast waldorf':'Maine Coast Waldorf MS','molly ockett':'Molly Ockett Middle School','gray new glo':'Gray New Gloucester MS','south portla':'South Portland Middle School','bonny eagle':'Bonny Eagle MS','southern mai':'Southern Maine Catholic (combined MS team)','southern maine catholic':'Southern Maine Catholic (combined MS team)','surry elementary':'Surry Elementary School'}
    def msname(x):   # middle-school meets: never a high school name; expand only what the sheet cut short
        sn=re.sub(r'\s+',' ',x).strip()
        if mcode(sn): return mcode(sn)
        if sn.isupper() and len(sn)>5: sn=sn.title()
        if '(' in sn and ')' not in sn: sn=sn[:sn.index('(')].strip()   # cut-off parenthetical
        sn=re.sub(r'\bMs\b','MS',sn); sn=re.sub(r'\bJh\b','JH',sn); sn=re.sub(r'\bCs\b','CS',sn)
        if sn in ABBR: return ABBR[sn]
        def fin(t):
            if '(' in t and ')' not in t: t=t[:t.index('(')].strip()
            t=re.sub(r'\bOf\b','of',t)
            m=re.match(r'^(.*?\S)\s+(?:M|Mi|Mid|Midd|Middl|Middle|Middle S|Middle Sc|Middle Sch|Middle Scho|Middle Schoo)$',t)
            return m.group(1)+' Middle School' if m and not re.search(r'(?i)middle school',t) else t
        sn=fin(sn)
        c=full(sn)
        if c!=sn and re.search(MSRE,c,re.I): sn=fin(c)
        if sn.lower() in MSBARE: return MSBARE[sn.lower()]
        if not re.search(MSRE,sn,re.I):   # a name the sheet cut short: complete it from the catalog, but only to a middle school
            u=xc_untruncate(sn)
            if u!=sn and re.search(MSRE,u,re.I): sn=u
        return sn
    def nsch(x):
        if mcode(x): return mcode(x)
        if MSMODE: return MASC.get(msname(x),msname(x))
        sn=full(x); sn=re.sub(r'\s+',' ',sn).strip()
        if re.match(r'(?i)mta\b',sn) and re.search(r'(?i)abram|^mvc\b',title) and not re.search(r'(?i)ararat',title): sn='Mount Abram High School'   # Mt. Ararat's code, printed for Mt. Abram at MVC meets that name it (Wiscasset 2016 and 2017)
        if sn.isupper() and len(sn)>5: sn=sn.title()
        sn=re.sub(r'High School$','High School',sn,flags=re.I)
        if os.environ.get('CANON'): sn=canon(sn)
        if sys.argv[4]=='XC': sn=xc_untruncate(ABBR.get(sn,sn))
        return MASC.get(sn,sn)
    if MSMODE: print('MS-MODE names (no high-school expansion)',file=sys.stderr)
    for x in rank:
        for t in x['teams']: t['team']=nsch(t['team'])
    for e in events:
        for r in e['results']:
            if sys.argv[4]=='XC':
                mgs=re.fullmatch(r'([A-Za-z][A-Za-z .\'-]*?)\s+([5-9]|1[0-2])',(r.get('school') or '').strip())
                if mgs and not r.get('grade'): r['school'],r['grade']=mgs.group(1),mgs.group(2)   # "NYA 9": the grade typed after the school
            r['school']=nsch(r['school'])
            if 'athlete' in r: r['athlete']=re.sub(r'^\d+\s+','',r['athlete'])
            gm = re.match(r'^(\S+(?: \S+)?)\s{2,}(\d{1,2})\s+(\S.*)$', r.get('athlete') or '')
            if gm:   # "Erin      17 Martin": a layout that prints the grade between the names
                r['athlete'] = gm.group(1) + ' ' + gm.group(3)
                r.setdefault('grade', gm.group(2)) if r.get('grade') else r.__setitem__('grade', gm.group(2))
            gc = re.fullmatch(r'(\S+) ([4-9]|1[0-2]) (\S.*)', r.get('athlete') or '')
            if gc and not r.get('grade'):   # "Liudvinaitis, Elizab 6 Lisbon": a name cut at 20 characters runs into the grade
                r['athlete'], r['grade'] = gc.group(1) + ' ' + gc.group(3), gc.group(2)
            if 'athletes' in r:
                r['athletes']=[re.sub(r'^\d+\s+','',a) for a in r['athletes']]
                r['athletes']=[leg_without_grade(a) for a in r['athletes']]   # "Kubwimana, Ian 6t" (SMMSITCL 2020)
                r['athletes']=[(lambda mm: mm.group(2)+' '+mm.group(1) if mm else a)(re.match(r'^([^,]+),\s+(.+)$',a)) for a in r['athletes']]
            nm=re.match(r'^([^,]+),\s+(.+)$',r.get('athlete',''))
            if nm: r['athlete']=nm.group(2)+' '+nm.group(1)
            for k_ in ('athlete',):
                if k_ in r: r[k_]=r[k_].replace('_','-')
            if 'athletes' in r: r['athletes']=[a.replace('_','-') for a in r['athletes']]
            if r.get('athletes') and all(re.fullmatch(r'(?i)relay team|[A-F]', a.strip()) for a in r['athletes']):
                r['athletes'] = []   # "1) Relay Team", "1) B": the sheet's placeholder, no runners named (Wells/York MS 2026)
    if sys.argv[4]=='XC' and any(e['gender']=='Mixed' for e in events):   # a co-ed race with nothing to tell the sexes apart: first names decide, as for sub5 files
        from backend.scraper_v2 import fix_event_gender_from_names
        mx={'events':[e for e in events if e['gender']=='Mixed']}
        fix_event_gender_from_names(mx)   # names nearly all one sex: that race; both: split, the halves sharing a combined_race id
        events=[e for e in events if e['gender']!='Mixed']+mx['events']
        for x in rank:
            if x['gender']=='Mixed':
                part=next((e for e in mx['events'] if e.get('combined_race') is not None or e['gender']!='Mixed'),None)
                if part: x['gender']=part['gender']; x['event_header']=part['event']
    if sys.argv[4]=='XC':   # one race printed in two files ("Complete" and "updated results"): keep the fuller list,
        def _full(e):       # and of two equal lists the one with grades and whole names (a Hy-Tek copy cuts names at 20 characters)
            rs=e['results']
            return (sum(1 for r in rs if r.get('place')), sum(1 for r in rs if r.get('grade')), sum(len(r.get('athlete') or '') for r in rs), len(rs))
        split_={}   # two races under one title (the sixth grade's and the seventh and eighth's "Boys 1.5 Mile Run", South Portland 2013): different runners, both stay
        for e in sorted(events,key=lambda e:-len(e['results'])):
            g_=split_.setdefault((e['gender'],e['event']),[]); nm_={(r.get('athlete') or '').lower() for r in e['results']}
            if len(nm_)>=5 and not any(len(nm_&o[1])>=0.3*len(nm_) for o in g_): g_.append((e,nm_))
        for (gd_,en_),g_ in split_.items():
            if len(g_)<2: continue
            top_=[max([int(r['grade']) for r in e['results'] if str(r.get('grade') or '').isdigit()] or [0]) for e,_ in g_]
            for n_,(e,_) in enumerate(g_):
                new_=en_+(' Junior' if 0<top_[n_]<=6 and max(top_)>6 else ' Senior' if len(g_)==2 and 0<min(top_)<=6<top_[n_] else ' Race %d'%(n_+1) if n_ else '')
                for x in rank:
                    if x.get('_pg')==e.get('_pg') and x['gender']==gd_ and x.get('event_header')==en_: x['event_header']=new_
                e['event']=new_
        keep={}
        for i_,e in enumerate(events):
            k_=(e['gender'],e['event'])
            if k_ not in keep or _full(e)>=_full(events[keep[k_]]): keep[k_]=i_
        for i_,e in enumerate(events):   # unplaced rows (DNF) only the other copy prints are added to the kept one
            k_=(e['gender'],e['event'])
            if keep[k_]!=i_:
                base=events[keep[k_]]['results']; have={(r.get('athlete') or '').lower() for r in base}
                base+=[r for r in e['results'] if not r.get('place') and (r.get('athlete') or '').lower() not in have]
        events=[e for i_,e in enumerate(events) if keep[(e['gender'],e['event'])]==i_]
    sub_note=''
    if sys.argv[4]=='XC' and len(events)>2:   # two races printed as one list, interleaved by place ("Varsity Girls" in a KVAC "Complete" file:
        def _k(e): return {(r.get('athlete'),r.get('result')) for r in e['results']}   # 1, 1, 2, 2 ...), posted apart too: the parts stay, the merge goes
        gone_=set()
        for i_,e in enumerate(events):
            pl=[r.get('place') for r in e['results'] if r.get('place')]
            if len(pl)<10 or len(pl)-len(set(pl))<0.3*len(pl): continue
            ke=_k(e); parts=[j for j,o in enumerate(events) if j!=i_ and o['gender']==e['gender'] and len(_k(o))<len(ke) and len(_k(o)&ke)>=0.9*len(_k(o))]
            if len(parts)>=2 and len(set().union(*[_k(events[j]) for j in parts])&ke)>=0.9*len(ke): gone_.add(i_)
        if gone_:
            sub_note+=' A list merging two races by place (%s) left out: the races are stored from their own files.'%', '.join(sorted(events[i_]['gender']+' '+events[i_]['event'] for i_ in gone_))
            left_={(events[i_]['gender'],events[i_]['event']) for i_ in gone_}
            events=[e for i_,e in enumerate(events) if i_ not in gone_]
            rank=[x for x in rank if (x['gender'],x.get('event_header')) not in left_ or any((e['gender'],e['event'])==(x['gender'],x.get('event_header')) for e in events)]
    if sys.argv[4]=='XC' and len(events)>1:   # a race re-ranked in its own file ("Class A Boys" out of the varsity race): its runners are stored once, in the full race
        from backend.scraper_v2 import drop_duplicate_events
        tag={'events':sorted([dict(e,_i=i_) for i_,e in enumerate(events)],key=lambda e:e['event'].startswith('Run CC'))}   # of two equal copies the one that names its distance stays
        drop_duplicate_events(tag)
        kept={e['_i'] for e in tag['events']}
        gone=[e for i_,e in enumerate(events) if i_ not in kept]
        if gone:
            events=[e for i_,e in enumerate(events) if i_ in kept]
            left={(e['gender'],e['event']) for e in events}
            rank=[x for x in rank if (x['gender'],x.get('event_header')) in left]
            sub_note+=' Re-rankings of a race printed in another file (%s) not stored twice, nor their team scores.'%', '.join(sorted(set(e['gender']+' '+e['event'] for e in gone)))
    if sys.argv[4]=='XC' and rank:   # a team block none of whose teams ran in this meet is another meet's (a file posted on the wrong page)
        allsch={re.sub(r'[^a-z]','',r['school'].lower()) for e in events for r in e['results']}
        def _ran(t): 
            k=re.sub(r'[^a-z]','',t['team'].lower())
            return any(k and (k in a or a in k) for a in allsch if a)
        foreign=[x for x in rank if x['teams'] and not any(_ran(t) for t in x['teams'])]
        if foreign:
            rank=[x for x in rank if x not in foreign]
            sub_note+=' Team scores of another meet posted with these results left out (%s).'%', '.join(sorted({t['team'] for x in foreign for t in x['teams']})[:6])
    if sys.argv[4]=='XC':   # the same race's team scores printed in two files: the later file's block wins
        last_={}
        for i_,x in enumerate(rank): last_[(x['gender'],x.get('event_header'))]=i_
        rank=[x for i_,x in enumerate(rank) if last_[(x['gender'],x.get('event_header'))]==i_]
    if sys.argv[4]=='XC':   # pair each team block with its race (the QAQC verifier reads event_idx)
        for x in rank:
            ix=[i_ for i_,e in enumerate(events) if e['gender']==x['gender'] and e['event']==x.get('event_header')]
            if len(ix)==1: x['event_idx']=ix[0]
    for x_ in events+rank: x_.pop('_pg',None)
    n=sum(len(e['results']) for e in events)
    mname=re.sub(r'\s+Meet Manager\s*$','',title).strip()
    hd=[x for x in head if not re.search(r'MANAGER|Manager|Licensed',x)]
    edate=None; dnote=''
    for x in hd:
        dm=re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})',x)
        if dm: edate='%s-%02d-%02d'%(dm.group(3),int(dm.group(1)),int(dm.group(2))); break
    if edate and edate!=date and date and edate[:4]==date[:4] and abs((time.mktime(time.strptime(edate,'%Y-%m-%d'))-time.mktime(time.strptime(date,'%Y-%m-%d')))/86400)<=3: dnote=' Date taken from the results header (%s); MileSplit lists %s.'%(edate,date); date=edate
    venue=''
    vm=re.search(r'"location": \{\s*"@type": "Place",\s*"name": "([^"]+)"',h)
    if vm and sys.argv[4]=='XC': venue=html.unescape(vm.group(1))
    if sys.argv[4]!='XC' and (head and re.search(r'HY-TEK|Hy-Tek|Meet Manager',' '.join(head)) or (len(head)>1 and re.search(r' - \d+/\d+/\d{4}',head[0]))): venue=head[1] if len(head)>1 else ''
    out={'meet_name':mname,'date':date,'venue':venue,**({'date_conflict':'result sheet dated %s, MileSplit lists %s'%('/'.join(sorted(HEADYEARS)),date)} if HEADYEARS else {}),
         'meet_level':'hs','parser':'milesplit-manual','source':{'site':'milesplit','url':urls},
         'events':events,'team_rankings':[x for i_,x in enumerate(rank) if x['teams'] and x not in rank[:i_]],
         'notes':'Transcribed from MileSplit raw result text (me.milesplit.com). Schools kept as MileSplit prints them. Prelim/final/heat rows as printed; points column not copied; exhibition marks (x) flagged.'+dnote+(' Result file(s) %s skipped: duplicate of another meet\'s results.'%os.environ['EXCLUDE'] if os.environ.get('EXCLUDE') else '')+(' Abbreviated or mascot school names (LAC, MTB, Dragons ...) expanded to full names.' if os.environ.get('CANON') else '')+(' Schools printed as mascots in the source mapped: %s.'%os.environ['MASC'] if MASC else '')+(' '+os.environ['NOTES'] if os.environ.get('NOTES') else '')+(' School codes of this meet read from the meet itself (backend/data/milesplit_codes.json): %s.'%'; '.join('%s = %s'%kv for kv in sorted(MEETCODES.items())) if MEETCODES else '')+sub_note+(' Raw page without text (read the formatted view): %s.'%paywalled if paywalled else '')+(' Meet program (entries and seed marks, not results) not read: %s.'%'; '.join(programs) if programs else '')+(' Rows not transcribed (unreadable mark or status): %s.'%'; '.join(UNP) if UNP else '')}
    if not events: print('NO EVENTS', paywalled); return
    path=OUT+'ms-%s.json'%re.sub(r'^\d+-','',slug)
    if os.path.exists(path):   # same meet name on another date (two "Portland High School" home meets): keep both
        try: prev=json.load(open(path))['source']['url']
        except Exception: prev=urls
        if prev!=urls: path=path[:-5]+'-%s.json'%date
    json.dump(out,open(path,'w'),indent=1)
    print('WROTE',path,n,'rows',len(events),'events', 'paywalled:',paywalled, 'rankings:',[(x['gender'],len(x['teams'])) for x in rank])
if __name__ == '__main__':
    main()
