# -*- coding: utf-8 -*-
"""Daily job refresh. Re-fetches every company whose hiring system we can read and
updates _build/data/board_data.js (the board) and _build/data/descriptions.json.gz (job pages).

What it does
  * Greenhouse, Lever, Ashby, Personio (XML), SmartRecruiters, Recruitee, softgarden, plus (in ats_more.py)
    Workday, Workable, BambooHR, JOIN, Teamtailor and any careers site whose job pages carry schema.org
    JobPosting data ("crawl"): fetch live jobs, keep German locations (plus remote), drop placeholder ads,
    keep only jobs with an impact on the app (app_roles.py), cap 60 per company (200 for app-first companies).
  * Hiring-system detection: companies without a readable feed are checked for the hiring system behind
    their careers page (up to BAJ_DETECT_MAX per run, each re-checked after 30 days). A find is only used
    after it returned German jobs that fit the board; it is then saved on the company (ats, feed, crawl)
    and refreshed from then on. Results and a log per company: _build/data/ats_detect.json.
  * Jobs we already had keep their labels (discipline, seniority, language); new jobs get labels
    from classify.py. Closed jobs disappear.
  * Companies still without a readable feed (custom career pages): their jobs stay, but links that now
    return 404/410 are removed.
  * Crawled sites: a job we already have counts as closed when its page is gone or no longer carries a
    JobPosting; a page that could not be loaded keeps the job.
  * Published salaries from the APIs (Ashby, Lever, Recruitee, Personio) are added.
  * Manual/driving/warehouse/cleaning roles (MANUAL) and repeat postings (same title + city) are skipped.
  * Only jobs with an impact on the app are listed (app_roles.py, Jop 12 Oct 2026): every office role at an app-first
    company, only digital roles (software, data, product, UX, app/online marketing, e-commerce, CRM) anywhere else. Jobs
    already on the board are checked too; a company left with none is shown as "careers link only" (tier 2) until a fitting
    job appears.
  * Careers pages that also list other employers' ads (EMPLOYER): ads that don't name the company are dropped.

Safety rails (nothing is written if a hard check fails, exit code 1)
  * More than 30% of API companies fail to fetch -> abort.
  * Total job count drops by more than 30% -> abort.
  * A company that fetched fine but suddenly has 0 German jobs (had >= 5) keeps its old jobs.
  * Ashby boards never shrink by more than half in one run.
  * A company whose fetch fails keeps its old jobs and descriptions.
  * A crawled site where no page carries JobPosting data any more counts as a failed fetch.

Usage: python3 _build/refresh_jobs.py [--dry-run] [--no-detect]
Writes a summary to _build/refresh_report.md either way.
"""
import concurrent.futures as cf, datetime, gzip, html, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import DATA, BUILD
from classify import discipline, seniority, language
from regions import REGION
import app_roles as AR

DRY = '--dry-run' in sys.argv
UA = 'Mozilla/5.0 (compatible; BerlinAppJobsBot/1.0; +https://berlinappjobs.com)'
CAP = AR.CAP   # per company: AR.cap_for(name)
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date()

# ---------------------------------------------------------------- http
TRIES = int(os.environ.get('BAJ_TRIES', '3'))
def fetch(url, data=None, headers=None, timeout=40, tries=None):
    tries = tries or TRIES
    h = {'User-Agent': UA, 'Accept': 'application/json, text/xml, */*'}
    h.update(headers or {})
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404, 410): raise
            last = e
            if e.code == 429: time.sleep(15 * (k + 1))
        except Exception as e:
            last = e
        time.sleep(2 * (k + 1))
    raise last
def jfetch(url, **kw): return json.loads(fetch(url, **kw).decode('utf-8'))

# ---------------------------------------------------------------- helpers
def txt(h): return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html.unescape(h or ''))).strip()
def iso_date(s):
    if not s: return ''
    if isinstance(s, (int, float)): return datetime.datetime.fromtimestamp(s / 1000, datetime.timezone.utc).date().isoformat()
    m = re.match(r'(\d{4}-\d{2}-\d{2})', str(s)); return m.group(1) if m else ''
def kfmt(v): return f'€{round(v / 1000)}K'
def sal_str(lo, hi, period='year', cur='EUR'):
    try: lo = float(lo or 0); hi = float(hi or 0)
    except Exception: return ''
    if cur not in ('EUR', '€') or not (lo or hi): return ''
    p = (period or 'year').lower()
    if p.startswith(('year', 'annual', '1 year')) or p in ('yearly', 'per-year-salary'):
        if max(lo, hi) < 15000: return ''
        return f'{kfmt(lo)} – {kfmt(hi)}' if lo and hi and lo != hi else kfmt(lo or hi)
    if p.startswith('month'):
        return f'€{lo:,.0f} – €{hi:,.0f} /Monat'.replace(',', '.') if lo and hi and lo != hi else f'€{(lo or hi):,.0f} /Monat'.replace(',', '.')
    if p.startswith('hour'):
        return f'€{lo:g} – €{hi:g} /h' if lo and hi and lo != hi else f'€{(lo or hi):g} /h'
    return ''

# Manual, driving, warehouse, shop-floor and cleaning roles: not what an app-jobs board is for (Jop + co-CEO, 24 Sep 2026)
MANUAL = re.compile(r'\b(fahrer|fahrerin|fahrer:in|driver|kurier|courier|rider|auslieferung|lokführer|triebfahrzeug|zugchef|zugbegleit|reiniger|reinigung|cleaner|cleaning|fahrzeugpfleg|kassierer|verkäufer|lager|warehouse|kommission|picker|packer|logistikmitarbeiter|mechatroniker|mechaniker|monteur|elektriker|elektroniker|techniker im außendienst|servicetechniker|schichtleit|produktionsmitarbeiter|maschinenführer|anlagenführer|koch|köchin|küche|service ?kraft|gastronomie|aushilfe|minijob|hausmeister|sicherheitsmitarbeiter)', re.I)
OFFICE_ROLE = re.compile(r'manager|engineer|entwickler|developer|analyst|product|designer|scientist|consultant|architect|recruiter|marketing', re.I)
def is_manual(t): return bool(MANUAL.search(t)) and not OFFICE_ROLE.search(t)
PLACEHOLDER = re.compile(r'initiativbewerb|ongoing opportunities|initiative application|open application|unsolicited|talent ?pool|talentpool|general application|spontan|blindbewerbung|kein job, der zu dir passt|dein job ist nicht dabei|nicht das passende dabei|future opportunities|speculative', re.I)
EN_CITY = {'munich': 'München', 'cologne': 'Köln', 'nuremberg': 'Nürnberg', 'frankfurt': 'Frankfurt am Main', 'hanover': 'Hannover',
           'dusseldorf': 'Düsseldorf', 'duesseldorf': 'Düsseldorf', 'muenster': 'Münster', 'wurzburg': 'Würzburg', 'brunswick': 'Braunschweig'}
FOREIGN = re.compile(r'\b(united states|usa|us|americas|apac|latam|u\.s\.|uk\b|united kingdom|london|dublin|ireland|paris|france|madrid|barcelona|spain|lisbon|portugal|milan|milano|rome|italy|amsterdam|netherlands|rotterdam|brussels|belgium|vienna|wien|austria|zurich|zürich|switzerland|warsaw|poland|krakow|prague|czech|budapest|stockholm|sweden|copenhagen|denmark|oslo|norway|helsinki|finland|tallinn|estonia|riga|vilnius|lithuania|bratislava|slovakia|sofia|bucharest|romania|athens|greece|istanbul|turkey|tel aviv|israel|dubai|singapore|tokyo|japan|seoul|korea|beijing|shanghai|china|india|bangalore|toronto|canada|new york|san francisco|austin|texas|california|sydney|australia|mexico|brazil|são paulo|sao paulo|cairo|lagos|nairobi|luxembourg|vietnam|manila)\b', re.I)

# "Remote" without a German city or country (german_loc's last resort) is not a German job when the ad points abroad: the
# title ends with a foreign place ("Public Sector Sales Lead, UK", "… (Remote, West Time Zone - USA)"), the feed names a
# non-German country, or a Workday link files it under a US state ("/job/Remote-TX/…"). 6 Oct: DTN ×4, TeamViewer ×2.
FOREIGN_END = re.compile(FOREIGN.pattern + r'\W*$', re.I)
def abroad(x, loc):
    if loc != 'Remote': return False
    c = (x.get('country') or '').strip().lower()
    return bool(FOREIGN_END.search(x.get('t') or '') or (c and c not in ('de', 'deu', 'germany', 'deutschland'))
                or re.search(r'/job/remote-[a-z]{2}/', x.get('url') or '', re.I))

def load_board():
    s = open(os.path.join(DATA, 'board_data.js'), encoding='utf-8').read()
    i = s.find('const BOARD = '); j = s.find('const CHARTS', i)
    return s, i, j, json.loads(s[i + len('const BOARD = '):j].rstrip().rstrip(';').rstrip())

SRC, I0, J0, B = load_board()

# Hiring systems that moved, checked by hand. A company whose old feed still answers (200) but lists no jobs is never
# re-detected (detection only looks at companies without a readable feed), so the move is written here. The refresh
# then reads the new feed: the old ads close, the new ones get pages, and board_data.js keeps the new feed from then on.
FEED_MOVED = {
    # The Greenhouse board has listed 0 jobs since 7 Nov 2026 and its old job links return 404. careers.getyourguide.com
    # now redirects to getyourguide.careers, which links jobs.ashbyhq.com/GetYourGuide (50 German roles that fit the board on 16 Nov 2026).
    'GetYourGuide': ('ashby', 'https://api.ashbyhq.com/posting-api/job-board/getyourguide'),
}
for c in B['companies']:
    if c['n'] in FEED_MOVED: c['ats'], c['feed'] = FEED_MOVED[c['n']]

GERMAN = set(REGION) | {'Dresden', 'Potsdam', 'Darmstadt', 'Wiesbaden', 'Mainz', 'Dortmund', 'Duisburg', 'Wuppertal', 'Bielefeld', 'Rostock', 'Lübeck',
                        'Regensburg', 'Göttingen', 'Paderborn', 'Osnabrück', 'Kaiserslautern', 'Saarbrücken', 'Chemnitz', 'Halle', 'Erlangen', 'Fürth',
                        'Konstanz', 'Tübingen', 'Esslingen', 'Ludwigsburg', 'Böblingen', 'Sindelfingen', 'Pforzheim', 'Reutlingen', 'Gütersloh', 'Hamm',
                        'Leverkusen', 'Neuss', 'Mönchengladbach', 'Oberhausen', 'Herne', 'Hagen', 'Bottrop', 'Recklinghausen', 'Ratingen', 'Eschborn',
                        'Offenbach', 'Hanau', 'Bad Homburg', 'Neu-Isenburg', 'Unterföhring', 'Garching', 'Eching', 'Hallbergmoos', 'Frankfurt'}
for c in B['companies']:
    for jb in c.get('jobs') or []:
        if jb.get('loc') and len(jb['loc']) < 30 and not re.search(r'remote|/|\(|,', jb['loc'], re.I): GERMAN.add(jb['loc'])
GERMAN_RX = re.compile(r'\b(' + '|'.join(sorted((re.escape(g) for g in GERMAN), key=len, reverse=True)) + r')\b', re.I)

def german_loc(locs, country='', remote=False):
    """Return (normalized location, remote flag) if the job is in Germany (or remote for Germany/Europe), else None."""
    locs = [l for l in locs if l]
    joined = ' | '.join(locs)
    low = joined.lower()
    for en, de in EN_CITY.items():
        low = re.sub(r'\b' + en + r'\b', de.lower(), low)
    m = GERMAN_RX.search(low)
    is_rem = remote or bool(re.search(r'remote|home.?office|homeoffice|bundesweit|deutschlandweit|mobiles arbeiten', low))
    de_country = (country or '').lower() in ('de', 'deu', 'germany', 'deutschland') or bool(re.search(r'germany|deutschland|,\s*de\b|\(de\)|\bdach\b', low))
    if m:
        name = next((g for g in GERMAN if g.lower() == m.group(1).lower()), m.group(1))
        return name, is_rem
    if de_country:
        return ('Remote' if is_rem else 'Deutschland'), is_rem
    if is_rem and not FOREIGN.search(low) and (not low.strip() or re.search(r'remote|europe|emea|cet', low)):
        return 'Remote', True
    return None

# ---------------------------------------------------------------- fetchers -> list of raw jobs
# raw job: dict(id, url, t, locs[list], country, remote, desc(html), pub, et, sal, dept, sen_hint)
def f_greenhouse(feed):
    base = feed.split('?')[0]
    d = jfetch(base + '?content=true')
    out = []
    for x in d.get('jobs', []):
        locs = [(x.get('location') or {}).get('name', '')] + [o.get('name', '') for o in x.get('offices') or []]
        out.append(dict(id=str(x['id']), url=x.get('absolute_url'), t=x.get('title', ''), locs=locs, desc=html.unescape(x.get('content') or ''),
                        pub=x.get('first_published') or x.get('updated_at'), et='', sal='', dept=' '.join(dd.get('name', '') for dd in x.get('departments') or [])))
    return out

def f_lever(feed):
    d = jfetch(feed if 'mode=json' in feed else feed.rstrip('/') + '?mode=json')
    out = []
    for x in d:
        cat = x.get('categories') or {}
        locs = [cat.get('location', '')] + list(cat.get('allLocations') or [])
        desc = (x.get('description') or '') + ''.join(f"<h3>{l.get('text', '')}</h3><ul>{l.get('content', '')}</ul>" for l in x.get('lists') or []) + (x.get('additional') or '')
        sr = x.get('salaryRange') or {}
        out.append(dict(id=x['id'], url=x.get('hostedUrl'), t=x.get('text', ''), locs=locs, country=x.get('country', ''), remote=(x.get('workplaceType') == 'remote'),
                        desc=desc, pub=x.get('createdAt'), et=cat.get('commitment', ''), sal=sal_str(sr.get('min'), sr.get('max'), sr.get('interval', 'year'), sr.get('currency', '')),
                        dept=cat.get('team', '') + ' ' + cat.get('department', '')))
    return out

def f_ashby(feed):
    board = feed.rstrip('/').split('/')[-1] if '/' in feed else feed
    d = jfetch(f'https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true')
    out = []
    for x in d.get('jobs', []):
        if x.get('isListed') is False: continue
        locs = [x.get('location', '')] + [s.get('location', '') for s in x.get('secondaryLocations') or []]
        sal = ''
        comp = x.get('compensation') or {}
        tiers = comp.get('compensationTiers') or []
        pick = [t for t in tiers if re.search(r'german|deutschland|dach|western|northern|europe|berlin', (t.get('title') or ''), re.I)] or (tiers if len(tiers) == 1 else [])
        comps = [k for t in pick for k in t.get('components') or []] or (comp.get('summaryComponents') or [] if not tiers else [])
        for k in comps:
            if k.get('compensationType') == 'Salary' and k.get('currencyCode') == 'EUR':
                sal = sal_str(k.get('minValue'), k.get('maxValue'), 'year' if '1 YEAR' in (k.get('interval') or '') else (k.get('interval') or '')); break
        out.append(dict(id=x['id'], url=x.get('jobUrl'), t=x.get('title', ''), locs=locs, remote=bool(x.get('isRemote')) or x.get('workplaceType') == 'Remote',
                        desc=x.get('descriptionHtml') or '', pub=x.get('publishedAt'), et=x.get('employmentType', ''), sal=sal, dept=x.get('department', '') + ' ' + x.get('team', '')))
    return out

def f_personio(feed):
    base = re.sub(r'/(search\.json|xml.*)$', '', feed.rstrip('/'))
    bases = [base] + ([base.replace('.personio.com', '.personio.de')] if '.personio.com' in base else [])
    last = None
    for b in bases:
        try:
            root = ET.fromstring(fetch(b + '/xml?language=de'))
            break
        except Exception as e:
            last = e
    else:
        # XML feed switched off for this account: the job list still works, just without descriptions
        for b in bases:
            try:
                lst = jfetch(b + '/search.json'); break
            except Exception as e:
                last = e
        else:
            raise last
        return [dict(id=str(x['id']), url=f"{b}/job/{x['id']}", t=x.get('name', ''), locs=[x.get('office', '')] + list(x.get('offices') or []), desc='',
                     pub='', et=x.get('employment_type', ''), sal='', dept=x.get('department', ''), sen_hint=x.get('seniority', ''),
                     country='de' if any(o in GERMAN for o in [x.get('office', '')] + list(x.get('offices') or [])) else '') for x in lst]
    out = []
    for p in root.findall('position'):
        g = lambda k: (p.findtext(k) or '').strip()
        offices = [g('office')] + [o.text or '' for o in p.findall('additionalOffices/office')]
        desc = ''.join(f"<h3>{html.escape((jd.findtext('name') or '').strip())}</h3>{(jd.findtext('value') or '').strip()}" for jd in p.findall('jobDescriptions/jobDescription'))
        si = p.find('salaryInformation'); sal = ''
        if si is not None:
            sal = sal_str(si.findtext('min'), si.findtext('max'), {'yearly': 'year', 'monthly': 'month', 'hourly': 'hour'}.get((si.findtext('type') or '').strip(), ''), (si.findtext('currencyCode') or '').strip())
        out.append(dict(id=g('id'), url=f"{b}/job/{g('id')}", t=g('name'), locs=offices, desc=desc, pub=g('createdAt'), et=g('employmentType'),
                        sal=sal, dept=g('department'), sen_hint=g('seniority'), country='de' if any(o in GERMAN for o in offices) else ''))
    return out

def f_smartrecruiters(feed):
    m = re.search(r'companies/([^/]+)/postings', feed) or re.search(r'smartrecruiters\.com/([^/?]+)', feed)
    co = m.group(1)
    items, off = [], 0
    while True:
        d = jfetch(f'https://api.smartrecruiters.com/v1/companies/{co}/postings?limit=100&offset={off}')
        items += d.get('content', [])
        off += 100
        if off >= d.get('totalFound', 0) or off > 1500: break
    out = []
    de_items = [x for x in items if (x.get('location') or {}).get('country', '').lower() == 'de']
    de_items.sort(key=lambda x: x.get('releasedDate') or '', reverse=True)
    def detail(x):
        try:
            dd = jfetch(f"https://api.smartrecruiters.com/v1/companies/{co}/postings/{x['id']}")
            secs = (dd.get('jobAd') or {}).get('sections') or {}
            desc = ''.join(f"<h3>{s.get('title', '')}</h3>{s.get('text', '')}" for s in secs.values() if isinstance(s, dict))
            url = dd.get('postingUrl')
        except Exception:
            desc, url = '', f"https://jobs.smartrecruiters.com/{co}/{x['id']}"
        loc = x.get('location') or {}
        return dict(id=str(x['id']), url=url, t=x.get('name', ''), locs=[loc.get('city', ''), loc.get('fullLocation', '')], country=loc.get('country', ''),
                    remote=bool(loc.get('remote')), desc=desc, pub=x.get('releasedDate'), et=(x.get('typeOfEmployment') or {}).get('label', ''), sal='',
                    dept=(x.get('department') or {}).get('label', '') + ' ' + (x.get('function') or {}).get('label', ''), sen_hint=(x.get('experienceLevel') or {}).get('id', ''))
    with cf.ThreadPoolExecutor(8) as ex:
        out = list(ex.map(detail, ats_more.prefilter(feed, de_items, lambda x: x.get('name'))))
    return out

def f_recruitee(feed):
    d = jfetch(feed)
    out = []
    for x in d.get('offers', []):
        s = x.get('salary') or {}
        out.append(dict(id=str(x['id']), url=x.get('careers_url'), t=x.get('title', ''), locs=[x.get('location', ''), x.get('city', '')], country=x.get('country_code', ''),
                        remote=bool(x.get('remote')), desc=(x.get('description') or '') + (x.get('requirements') or ''), pub=x.get('published_at') or x.get('created_at'),
                        et=x.get('employment_type_code', ''), sal=sal_str(s.get('min'), s.get('max'), s.get('period', ''), s.get('currency', '')),
                        dept=x.get('department', '') or '', sen_hint=x.get('experience_code', '')))
    return out

def f_softgarden(feed):
    url = feed if feed.endswith('.json') else feed.rstrip('/') + '/jobs.feed.json'
    d = jfetch(url)
    out = []
    for e in d.get('dataFeedElement', []):
        x = e.get('item') or e
        jl = x.get('jobLocation') or {}
        jl = [l for l in jl if isinstance(l, dict)] if isinstance(jl, list) else [jl]   # since Dec 2026 some feeds send a list of locations (eurodata)
        adrs = [l.get('address') or {} for l in jl] or [{}]
        a, et = adrs[0], x.get('employmentType', '')
        et = ', '.join(map(str, et)) if isinstance(et, list) else (et or '')   # since 10 Dec 2026 a list (["FULL_TIME"]); the list stopped every refresh from 11 Dec on
        out.append(dict(id=str((x.get('identifier') or {}).get('value', '')), url=x.get('url'), t=x.get('title', ''), locs=[b.get('addressLocality', '') for b in adrs],
                        country=a.get('addressCountry', ''), desc=x.get('description', ''), pub=x.get('datePosted'), et=et, sal=''))
    return out

FETCHERS = {'greenhouse': f_greenhouse, 'lever': f_lever, 'ashby': f_ashby, 'personio': f_personio, 'smartrecruiters': f_smartrecruiters,
            'recruitee': f_recruitee, 'softgarden': f_softgarden}

import ats_more
ats_more.init(fetch, sal_str, german_loc)
FETCHERS.update(ats_more.FETCHERS)

def ats_of(c):
    a = (c.get('ats') or '').lower().split()[0] if c.get('ats') else ''
    if a in FETCHERS and c.get('feed') and c['feed'].startswith(('http', 'yazio')): return a
    # a careers site with a reader of its own (ats_more.HOST_READERS, e.g. jobs.zalando.com), listed as "custom" on the board
    return ats_more.HOST_READERS.get(urllib.parse.urlsplit(c.get('feed') or '').netloc.lower(), '')

# ---------------------------------------------------------------- run
D = json.load(gzip.open(os.path.join(DATA, 'descriptions.json.gz'), 'rt', encoding='utf-8'))
DESC_BY_URL = {x['url'].split('?')[0].rstrip('/'): x for x in D['jobs'] if x.get('url')}
# Some careers sites tell jobs apart only after the '?' (traderepublic.com/en-de/about?jobId=…, hello.sipgate.de/jobs/job?r=…).
# So the match key is the whole URL; only parameters that track the visit, pick a language or carry a session are dropped
# (jobs.hoermann.de adds the same ?sid=<32 hex> to every link of a crawl; a new session must not give every job a new page).
_TRACKING = re.compile(r'^(utm_\w+|gh_src|jobDbPVId|l|lang|page_lang|ref|src|source|trk|sid|sessionid|jsessionid|phpsessid)$', re.I)
def url_key(u):
    """Match key: tracking/language/session parameters dropped, host lowercased, path decoded
    (jobs.telefonica.com links the same ad as '(mwd)' and as '%28mwd%29')."""
    p = urllib.parse.urlsplit((u or '').strip())
    q = sorted((k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not _TRACKING.match(k))
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), urllib.parse.unquote(p.path).rstrip('/'), urllib.parse.urlencode(q), p.fragment)).rstrip('/')
_HEX = re.compile(r'[0-9a-fA-F]{16,}')
def key_ids(u):
    """Keys that find a job again in the next refresh: its URL (url_key), then any UUID or long number in it. Ordered, best first.
    Digit runs inside a long hex string (a session or tracking hash shared by every link) are not job ids."""
    u = u or ''
    uuids = re.findall(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', u)
    rest = _HEX.sub(lambda m: m.group(0) if m.group(0).isdigit() else ' ', u)
    return [url_key(u)] + sorted(set(uuids + re.findall(r'\d{6,}', rest)))

# ---- hiring-system detection for companies without a readable feed
DETECT_FILE = os.path.join(DATA, 'ats_detect.json')
try: DET = json.load(open(DETECT_FILE, encoding='utf-8'))
except Exception: DET = {}
DETECT_MAX = int(os.environ.get('BAJ_DETECT_MAX', '70'))
DETECT_SECONDS = int(os.environ.get('BAJ_DETECT_SECONDS', '600'))
def due(name):
    d = (DET.get(name) or {}).get('checked')
    try: return not d or (TODAY - datetime.date.fromisoformat(d)).days >= 30
    except Exception: return True
# ---- jobs already on the board: keep only jobs with an impact on the app (app_roles.py). A crawled site doesn't open a dropped
# job's page again (skip list). A company left without jobs becomes "careers link only" (tier 2); its feed is still read, and it is
# listed again once a fitting job appears.
role_report, role_total = [], 0
for c in B['companies']:
    old = c.get('jobs') or []
    keep = [jb for jb in old if AR.app_job(jb.get('t', ''), c['n'])]
    if len(keep) == len(old): continue
    gone = [jb for jb in old if jb not in keep]
    role_total += len(gone)
    if ats_of(c) in ats_more.CRAWL_ATS:
        e = DET.setdefault(c['n'], {})
        e['skip'] = list(dict.fromkeys((e.get('skip') or []) + [jb['u'] for jb in gone if jb.get('u')]))[-1500:]
    c['jobs'] = keep; c['total'] = len(keep)
    if not keep and c.get('tier') == 1: c['tier'] = 2
    role_report.append(f'- {c["n"]}: {len(gone)} of {len(old)} jobs dropped, no impact on the app' + ('' if keep else ', now "careers link only"'))

# Companies shown as "not hiring" (tier 2: careers link only, tier 3: no open roles) are checked too: a company with no
# jobs on the day it was added would otherwise never be looked at again. Tier-1 companies come first, then the rest
# by app installs; each company is checked at most every 30 days, so the whole board is covered in about two weeks.
# NO_PROMOTE: companies on the board for their app whose open roles don't fit an app-jobs board (Jop, 5 Oct 2026).
NO_PROMOTE = {'Wilhelm Hoyer B.V. + Co KG'}   # fuel and logistics: drivers and depot staff
def has_url(c): return any((c.get(k) or '').startswith('http') for k in ('careers', 'feed'))
todo = [c for c in B['companies'] if not ats_of(c) and due(c['n']) and c['n'] not in NO_PROMOTE
        and ((c.get('tier') == 1 and c.get('jobs')) or (c.get('tier') in (2, 3) and has_url(c)))]
todo.sort(key=lambda c: (c.get('tier') != 1, c['n'] in DET, -len(c.get('jobs') or []), -(c.get('v') or 0)))   # tier 1 first; never checked first; most jobs, then biggest app
todo = [] if '--no-detect' in sys.argv else todo[:DETECT_MAX]
pre_results, detected, det_checked = {}, [], 0
T0 = time.time()
def det(c):
    if time.time() - T0 > DETECT_SECONDS: return c, None, None
    log = []
    try: r = ats_more.detect(c, FETCHERS, PLACEHOLDER, lambda t, n=c['n']: is_manual(t) or not AR.app_job(t, n), log)
    except Exception as e: r = None; log.append(f'error {type(e).__name__}: {str(e)[:100]}')
    return c, r, log
with cf.ThreadPoolExecutor(8) as ex:
    for c, r, log in ex.map(det, todo):
        if log is None: continue   # out of time, next run
        det_checked += 1
        entry = {'checked': TODAY.isoformat(), 'was': c.get('ats') or '', 'feed_was': c.get('feed') or '', 'log': log[-8:] if c.get('tier') == 1 else log[-3:]}
        if r:
            ats, feed, cfg, raw = r
            entry.update(found=ats, feed=feed)
            c['ats'], c['feed'] = ats, feed
            if cfg: c['crawl'] = {k: v for k, v in cfg.items() if k not in ('known', 'skip', 'skip_new')}
            pre_results[(ats, feed)] = raw
            detected.append(f'- {c["n"]}: {ats} ({feed}), had {len(c["jobs"])} jobs')
        DET[c['n']] = dict((DET.get(c['n']) or {}), **entry)

feeds = {}
for c in B['companies']:
    if ats_of(c) and (c.get('tier') == 1 or (c.get('tier') in (2, 3) and c['n'] not in NO_PROMOTE)):
        feeds.setdefault((ats_of(c), c['feed'] if c['feed'] != 'yazio' else 'yazio'), []).append(c)
for key, cos in feeds.items():
    # A feed shared by several companies (Robert Bosch GmbH and Bosch Home Comfort both point at BoschGroup) would list
    # every job twice. Companies already listing jobs keep their share as before; a "not hiring" company only gets
    # the jobs if nobody else has them, and of several such companies only the one with the biggest app.
    t1 = [c for c in cos if c.get('tier') == 1]
    if len(cos) > 1 and len(t1) < len(cos):
        feeds[key] = t1 or [max(cos, key=lambda c: c.get('v') or 0)]
for (ats, feed), cos in feeds.items():   # crawl settings: link pattern, the jobs we have (re-checked), pages known not to be jobs
    if ats in ats_more.CRAWL_ATS:
        cfg = dict(next((c['crawl'] for c in cos if c.get('crawl')), None) or ats_more.preset(ats, feed) or {})
        cfg['known'] = [j['u'] for c in cos for j in c.get('jobs') or [] if j.get('u')]
        cfg['skip'] = [u for c in cos for u in (DET.get(c['n']) or {}).get('skip', [])]
        ats_more.CRAWL[feed] = cfg
for (ats, feed), cos in feeds.items():   # readers skip ads that don't fit before opening them (app_roles.py)
    names = [c['n'] for c in cos]
    ats_more.TITLE_OK[feed] = lambda t, names=names: any(AR.app_job(t, n) for n in names)
    ats_more.LIMIT[feed] = 2 * max(AR.cap_for(n) for n in names)

results, errors = dict(pre_results), {}
def run(key):
    ats, feed = key
    return key, FETCHERS[ats](feed)
with cf.ThreadPoolExecutor(10) as ex:
    futs = {ex.submit(run, k): k for k in feeds if k not in pre_results}
    for f in cf.as_completed(futs):
        try:
            k, jobs = f.result(); results[k] = jobs
        except Exception as e:
            errors[futs[f]] = f'{type(e).__name__}: {str(e)[:120]}'

# Careers pages that also list other employers' ads (a job-board widget, the parent group's jobs): an ad is kept only
# if its hiringOrganization, title or text matches the company's regex; the rest is dropped. Can also be set per
# company as "employer" in ats_detect.json.
T_ONLINE = r'wir sind t-online|redaktion t-online|ströer news publishing'
EMPLOYER = {
    'momox SE': r'\bmomox\b',          # momox.biz/en/career embeds an arbeitnow.com widget with ads from other companies
    'stashcat GmbH': r'\bstashcat\b',  # stashcat.com/karriere links to all of secunet's jobs
    # Group-wide career sites found by the 6 Oct detection (tier 2/3 promotion): keep only this company's own ads.
    'S-Payment GmbH': r'\bS-Payment\b',                     # dsvgruppe Workday: whole DSV group (S-Com, Deutscher Sparkassen Verlag, …)
    'Schwarz Digits IT KG': r'Schwarz Digits|\bSTACKIT\b',   # jobs.schwarz: Schwarz Gruppe head-office jobs (Bildungscampus, IPAI, …)
    'AVIRA': r'\bavira\b',                                  # Ashby board gen-digital: Gen Digital (Norton, Avast) ads, none for Avira
    # Found by the 9 Oct detection, checked 10 Oct: none of these ads names the company.
    'ifap Service-Institut für Ärzte und Apotheker GmbH': r'\bifap\b',      # cgm Workday: all CompuGroup Medical jobs (0 of 60 name ifap)
    'Der Tagesspiegel': r'\bTagesspiegel\b',                              # jobs.tagesspiegel.de is a job market (ad by the Bundesanstalt für Immobilienaufgaben)
    'Volkswagen Group Charging GmbH': r'\bElli\b|Volkswagen Group Charging',  # VW group site: a dx.one GmbH ad in Wolfsburg
    # Found 12 Oct: karriere.deka.de lists all DekaBank jobs; 54 of 60 never name S Broker ("KI-Architekt", "Fondsmanager / Aktienanalyst", …).
    'S Broker AG & Co. KG': r'S[ -]?Broker',
    # Checked 30 Nov: karriere.stroeer.com (crawl, Ströer Digital Publishing) and the SmartRecruiters board
    # StrerSECoKGaAStrerGruppe (Ströer Media Brands) are the same group-wide Ströer job site, so each ad was listed by both
    # companies (14 ads, 28 /job/ pages). t-online's own ads ("Wir sind t-online", Ströer News Publishing GmbH) go to the
    # t-online company, every other group ad to Ströer Media Brands only (its pattern matches any ad that is not t-online's).
    'Ströer Digital Publishing GmbH': T_ONLINE,
    'Ströer Media Brands GmbH': r'^(?![\s\S]*(?:' + T_ONLINE + r'))',
}

# ---- stale jobs (6 Nov 2026): the rails below keep a company's old jobs when its feed or careers site looks broken, which
# is right for a day or two but left dead ads online for weeks (komoot, Stillfront, Hanseatic: all links 404 since 4 Oct;
# Too Good To Go, Sdui, REGIOCAST: feed 404 for weeks; Holidu: Ashby feed "would shrink" for 8+ refreshes). Each rail now
# remembers the first day it fired per company (ats_detect.json "_stale"); after STALE_DAYS in a row the jobs go.
# The company page then turns noindex (0 jobs) and comes back as soon as the company lists jobs again.
STALE_DAYS = 7
STALE = DET.setdefault('_stale', {})   # "company|rail" -> first day the rail fired
def stale_for(company, rail):
    k = f'{company}|{rail}'; STALE.setdefault(k, TODAY.isoformat())
    return (TODAY - datetime.date.fromisoformat(STALE[k])).days
def stale_clear(company, rail): STALE.pop(f'{company}|{rail}', None)
GONE_ERR = re.compile(r'HTTP Error (?:404|410)\b')

report = []
before_total = sum(len(c.get('jobs') or []) for c in B['companies'])
new_desc, stats = [], dict(kept_failed=0, new=0, closed=0, updated=0, suspicious=0, salaries_added=0, promoted=0)
crashed = []   # companies whose feed data raised an error (kept as they were)
for (ats, feed), cos in feeds.items():
    raw = results.get((ats, feed))
    # One company whose feed sends something unexpected (softgarden lists instead of strings, 11-23 Dec) must not stop the
    # whole refresh: the error is logged, that company keeps its jobs as they were, and the run goes on (see the rail below).
    def refresh_company(c):
        old = c.get('jobs') or []
        promote = c.get('tier') in (2, 3)   # a "not hiring" company: listed only once its feed has German jobs
        if raw is None:
            if promote: return   # stays as it is; its failures don't count against the safety rail (see fail_share)
            err = errors.get((ats, feed), '')
            if GONE_ERR.search(err) and old:
                days = stale_for(c['n'], 'feed404')
                if days >= STALE_DAYS:
                    stats['closed'] += len(old)
                    report.append(f'- {c["n"]} ({ats}): feed gone (404) for {days} days, removed {len(old)} jobs. {err}')
                    c['jobs'] = []; c['total'] = 0
                    return
            stats['kept_failed'] += 1
            report.append(f'- {c["n"]} ({ats}): fetch failed, kept {len(old)} jobs. {err}')
            return
        stale_clear(c['n'], 'feed404')
        old_by = {}
        for jb in old:
            for k in key_ids(jb['u']): old_by.setdefault(k, jb)
        fresh, seen, claimed = [], set(), set()   # claimed: old jobs already matched, so two ads never share one old job
        # An old job whose own link is still in the feed is kept for that ad: the looser keys (ids in the link) never hand
        # it to another ad that happens to come first in the feed.
        in_feed = {url_key(x['url']) for x in raw if x.get('url')}
        def match(keys):
            for i, k in enumerate(keys):
                o = old_by.get(k)
                if o is None or o['u'] in claimed: continue
                ok = url_key(o['u'])
                if i == 0 or ok == keys[0] or ok not in in_feed: return o
            return None
        emp, emp_dropped, role_dropped = EMPLOYER.get(c['n']) or (DET.get(c['n']) or {}).get('employer'), 0, 0
        # Some feeds list one job twice under two ids (Greenhouse at N26 and SumUp: same title, city and text), and the
        # duplicate check below keeps whichever comes first, so the job's page flipped between the two links every few days.
        # Ads whose own link already has a page go first, so the twin with the page wins (the board is re-sorted below).
        old_keys = {url_key(jb['u']) for jb in old}
        for x in sorted(raw, key=lambda x: url_key(x.get('url')) not in old_keys):
            if x.get('keep'):   # crawled page that could not be loaded this time: keep the job as it was
                prev = match(key_ids(x['url']))
                if prev and emp and not ats_more.names_employer(
                        {'t': prev['t'], 'desc': (DESC_BY_URL.get(prev['u'].split('?')[0].rstrip('/')) or {}).get('desc', '')}, (), emp):
                    emp_dropped += 1; continue
                if prev and prev['u'] not in seen and url_key(prev['u']) not in seen:
                    claimed.add(prev['u']); seen.add(prev['u']); seen.add(url_key(prev['u'])); seen.add((re.sub(r'\W+', ' ', prev['t'].lower()).strip(), prev['loc'])); fresh.append(dict(prev))
                continue
            if not x.get('url') or not x.get('t') or PLACEHOLDER.search(x['t']) or is_manual(x['t']): continue
            if not AR.app_job(x['t'], c['n']):   # no impact on the app: not listed; a crawl doesn't open the page again
                role_dropped += 1
                if ats in ats_more.CRAWL_ATS: ats_more.CRAWL.setdefault(feed, {}).setdefault('skip_new', []).append(x['url'])
                continue
            if emp and not ats_more.names_employer(x, (), emp): emp_dropped += 1; continue
            gl = german_loc(x.get('locs') or [], x.get('country', ''), x.get('remote', False))
            if not gl: continue
            loc, rem = gl
            if abroad(x, loc): continue
            prev = match(key_ids(x['url']) + [x['id']])
            text = txt(x.get('desc'))
            if prev:
                claimed.add(prev['u'])
                jb = dict(prev)
                jb['t'] = x['t'] or prev['t']
                if x.get('sal') and not prev.get('sal'): jb['sal'] = x['sal']; stats['salaries_added'] += 1
                if not jb.get('p'): jb['p'] = iso_date(x.get('pub'))
            else:
                jb = {'t': x['t'], 'loc': loc, 'rem': rem, 'd': discipline(x['t'], x.get('dept', ''), text), 's': seniority(x['t'], x.get('sen_hint', '')),
                      'lang': language(x['t'], text), 'u': x['url'], 'p': iso_date(x.get('pub')), 'sal': x.get('sal', '')}
                if jb['sal']: stats['salaries_added'] += 1
            dup = (re.sub(r'\W+', ' ', jb['t'].lower()).strip(), jb['loc'])
            if jb['u'] in seen or url_key(jb['u']) in seen or dup in seen: continue
            seen.add(jb['u']); seen.add(url_key(jb['u'])); seen.add(dup); fresh.append(jb)
            if len(text) >= 300:
                new_desc.append({'src': f'{ats}:{feed}', 'id': x['id'], 'url': jb['u'], 't': x['t'], 'loc': loc, 'desc': x.get('desc', ''), 'et': x.get('et', ''),
                                 'pub': str(x.get('pub') or ''), 'rem': str(rem)})
        # Cap: jobs that already have a page come first, so a still-open job never loses its page just because newer ads
        # arrived; new ads take the places that closed jobs free up. The board itself stays sorted newest first.
        old_u = {j['u'] for j in old}
        fresh.sort(key=lambda j: j.get('p') or '', reverse=True)
        fresh.sort(key=lambda j: j['u'] not in old_u)   # stable sort: old jobs first, newest first within each group
        cap = AR.cap_for(c['n'])
        over_cap = max(0, len(fresh) - cap)
        fresh = fresh[:cap]
        fresh.sort(key=lambda j: j.get('p') or '', reverse=True)
        if emp_dropped:
            report.append(f'- {c["n"]} ({ats}): {emp_dropped} ads from other employers dropped (EMPLOYER rule)')
        if role_dropped and not promote:
            report.append(f'- {c["n"]} ({ats}): {role_dropped} new ads skipped, no impact on the app')
        if not fresh and len(old) >= 5 and not emp_dropped and not role_dropped:   # the feed did answer with ads, just none that fit
            stats['suspicious'] += 1; report.append(f'- {c["n"]} ({ats}): feed returned 0 German jobs (had {len(old)}), kept old jobs'); return
        if ats == 'ashby' and len(fresh) < len(old) / 2 and len(old) >= 4:
            days = stale_for(c['n'], 'shrink')
            if days < STALE_DAYS:
                stats['suspicious'] += 1; report.append(f'- {c["n"]} (ashby): would shrink {len(old)} → {len(fresh)}, kept old jobs ({days} days so far)'); return
            report.append(f'- {c["n"]} (ashby): shrink {len(old)} → {len(fresh)} accepted after {days} days in a row')
        stale_clear(c['n'], 'shrink')
        closed = len({j['u'] for j in old} - {j['u'] for j in fresh})
        stats['closed'] += closed
        if (len(fresh) != len(old) or closed) and not promote:
            flag = ' ⚠ big jump, worth a look' if len(fresh) >= max(3 * len(old), len(old) + 25) else ''
            cap_note = f', {over_cap} newer ads waiting (cap {cap})' if over_cap else ''
            report.append(f'- {c["n"]} ({ats}): {len(old)} → {len(fresh)} jobs ({closed} closed{cap_note}){flag}')
        if promote and not fresh: return   # still nothing in Germany: stays "not hiring", no report line
        if promote:
            report.append(f'- {c["n"]} ({ats}): now hiring, {len(fresh)} jobs listed (was tier {c["tier"]}){f", {over_cap} more waiting (cap {cap})" if over_cap else ""}')
            c['tier'] = 1; stats['promoted'] += 1
        new_n = len({j['u'] for j in fresh} - {j['u'] for j in old})   # counted after the cap and duplicate check: what reaches the board
        stats['new'] += new_n; stats['updated'] += len(fresh) - new_n
        c['jobs'] = fresh; c['total'] = len(fresh)
    for c in cos:
        snap = (len(new_desc), dict(stats), len(report))
        try:
            refresh_company(c)
        except Exception as e:
            del new_desc[snap[0]:]; stats.clear(); stats.update(snap[1]); del report[snap[2]:]
            stats['kept_failed'] += 1; crashed.append(c['n'])
            report.append(f'- {c["n"]} ({ats}): ⚠ ERROR while reading the feed, kept {len(c.get("jobs") or [])} jobs. {type(e).__name__}: {str(e)[:120]}')

# ---- card text in titles (ats_more.split_title): jobs kept from earlier runs, which the crawl doesn't reopen, are
# cleaned here too, get the city the card named instead of "Deutschland", and are classified again from the clean title.
def _umlauts(s): return re.sub(r'oe', 'ö', re.sub(r'ae', 'ä', re.sub(r'ue', 'ü', s)))   # "Goettingen" -> "Göttingen"
def repair_titles(cos, descs):
    fixed = {}
    for c in cos:
        for jb in c.get('jobs') or []:
            try:   # one odd job (a list where a string belongs) is logged and left as it is; the rest are still cleaned
                t, card_loc = ats_more.split_title(jb['t'])
                if t == jb['t'] or not t: continue
                jb['t'] = t
                if card_loc and jb.get('loc') in ('Deutschland', '', None):
                    gl = german_loc([card_loc]) or german_loc([_umlauts(card_loc)])
                    if gl and gl[0] not in ('Deutschland', 'Remote'): jb['loc'] = gl[0]
                text = txt((descs.get(jb['u'].split('?')[0].rstrip('/')) or {}).get('desc'))
                jb['d'], jb['s'], jb['lang'] = discipline(t, '', text), seniority(t, ''), language(t, text)
                fixed[jb['u'].rstrip('/')] = jb
            except Exception as e: report.append(f'- {c["n"]}: ⚠ ERROR cleaning title {str(jb.get("t"))[:60]!r}, left as it was. {type(e).__name__}: {str(e)[:80]}')
    for x in descs.values():
        try:
            if isinstance(x.get('et'), list): x['et'] = ', '.join(map(str, x['et']))   # stored by the 10 Dec refresh (softgarden list); made text again here
            if ats_more.JAVA_REF.search(x.get('t') or '') or ats_more.JAVA_REF.search(x.get('et') or ''):
                m = ats_more.JAVA_REF.search(x.get('t') or '')
                x['t'] = ats_more.split_title(x.get('t') or '')[0]
                x['et'] = ats_more.JAVA_REF.sub('', x.get('et') or '').strip() or (m.group(0).strip() if m else '')   # keep the card's facts for employmentType
                jb = fixed.get((x.get('url') or '').rstrip('/'))
                if jb: x['loc'] = jb['loc']
        except Exception as e: report.append(f'- ⚠ ERROR cleaning the description of {str(x.get("url"))[:80]}, left as it was. {type(e).__name__}: {str(e)[:80]}')
    return len(fixed)
n_titles = repair_titles(B['companies'], DESC_BY_URL)
if n_titles: report.append(f'- Card text removed from {n_titles} job titles (ats_more.split_title)')

# ---- job pages: link check for custom career pages, and full descriptions from the job's own page
# Jobs without a full description get no job page on the site. Many careers sites put the whole ad on each
# job page as schema.org JobPosting data (for Google for Jobs), so we read it from there:
#   * custom career pages: their job links are opened for the link check anyway, so the page is also read;
#   * feed jobs whose feed has no description (e.g. Personio accounts with the XML feed switched off):
#     up to BAJ_BACKFILL_MAX pages per run; pages without JobPosting data are retried after 14 days.
HAVE_DESC = {x['url'].rstrip('/') for x in D['jobs'] if x.get('url') and len(txt(x.get('desc'))) >= 300} | {x['url'].rstrip('/') for x in new_desc}
NODESC = DET.setdefault('_nodesc', {})   # job URL -> last day its page had no usable description
def nodesc_due(u):
    d = NODESC.get(u)
    try: return not d or (TODAY - datetime.date.fromisoformat(d)).days >= 14
    except Exception: return True
def page_check(u):
    """(alive, page html or None). Only 404/410 count as gone; network trouble is not proof the job is closed."""
    try:
        req = urllib.request.Request(u, headers={'User-Agent': UA, **ats_more.HTML_H}, method='GET')
        with urllib.request.urlopen(req, timeout=int(os.environ.get('BAJ_LINK_TIMEOUT', '20'))) as r:
            return True, r.read(3_000_000).decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code not in (404, 410), None
    except Exception:
        return True, None
BROWSER_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'
def browser_alive(u):
    """False only if the page answers 404/410 to a normal browser too."""
    try:
        req = urllib.request.Request(u, headers={'User-Agent': BROWSER_UA, **ats_more.HTML_H}, method='GET')
        with urllib.request.urlopen(req, timeout=20) as r: return True
    except urllib.error.HTTPError as e: return e.code not in (404, 410)
    except Exception: return True
def page_desc(page, u, t):
    try: return ats_more.desc_from_page(page, u, t)
    except Exception: return None   # odd JobPosting data on one page: no description, the job stays
def desc_record(jb, raw, src):
    return {'src': src, 'id': jb['u'], 'url': jb['u'], 't': jb['t'], 'loc': jb.get('loc', ''), 'desc': raw['desc'], 'et': raw.get('et', ''),
            'pub': raw.get('pub') or jb.get('p') or '', 'rem': str(bool(jb.get('rem')))}
desc_added = dict(custom=0, backfill=0)
custom = [c for c in B['companies'] if c.get('jobs') and not ats_of(c)]
urls = sorted({jb['u'] for c in custom for jb in c['jobs'] if jb.get('u', '').startswith('http')})
with cf.ThreadPoolExecutor(16) as ex:
    checked = dict(zip(urls, ex.map(page_check, urls)))
status = {u: v[0] for u, v in checked.items()}
for c in custom:
    for jb in c['jobs']:
        page = (checked.get(jb['u']) or (None, None))[1]
        if page and jb['u'].rstrip('/') not in HAVE_DESC:
            raw = page_desc(page, jb['u'], jb['t'])
            if raw and len(txt(raw['desc'])) >= 300:
                new_desc.append(desc_record(jb, raw, 'page')); HAVE_DESC.add(jb['u'].rstrip('/')); desc_added['custom'] += 1
BACKFILL_MAX = int(os.environ.get('BAJ_BACKFILL_MAX', '400'))
need = [(c, jb) for (ats, feed), cos in feeds.items() if ats not in ats_more.CRAWL_ATS and results.get((ats, feed)) is not None
        for c in cos for jb in c.get('jobs') or []
        if jb.get('u', '').startswith('http') and jb['u'].rstrip('/') not in HAVE_DESC and nodesc_due(jb['u'])][:BACKFILL_MAX]
with cf.ThreadPoolExecutor(12) as ex:
    pages_bf = list(ex.map(lambda cj: page_check(cj[1]['u'])[1], need))
for (c, jb), page in zip(need, pages_bf):
    raw = page_desc(page, jb['u'], jb['t']) if page else None
    if raw and len(txt(raw['desc'])) >= 300:
        new_desc.append(desc_record(jb, raw, 'page')); HAVE_DESC.add(jb['u'].rstrip('/')); desc_added['backfill'] += 1; NODESC.pop(jb['u'], None)
    elif page is not None:
        NODESC[jb['u']] = TODAY.isoformat()
live_now = {jb['u'] for c in B['companies'] for jb in c.get('jobs') or []}
for u in [u for u in NODESC if u not in live_now]: NODESC.pop(u, None)   # forget closed jobs
dead_total = 0
# Links that answered 404/410 but were kept by the site-change rail below: first day seen dead. build_jobpages.py drops
# the JobPosting markup of such a job and points its page at the careers site, so we never advertise a dead ad as open.
DEAD = DET.setdefault('_dead', {})
for c in custom:
    dead = [jb for jb in c['jobs'] if status.get(jb['u']) is False]
    for jb in c['jobs']:
        if (checked.get(jb['u']) or (None, None))[1] is not None: DEAD.pop(jb['u'], None)   # the page loaded again
    if not dead: continue
    if len(dead) > len(c['jobs']) / 2 and len(c['jobs']) >= 4:
        for jb in dead: DEAD.setdefault(jb['u'], TODAY.isoformat())
        since = min(DEAD[jb['u']] for jb in dead)
        days = (TODAY - datetime.date.fromisoformat(since)).days
        # 404 to our bot for STALE_DAYS+ days: check once more as a normal browser, so a site that only blocks bots keeps its jobs
        if days >= STALE_DAYS and not any(browser_alive(jb['u']) for jb in dead):
            c['jobs'] = [jb for jb in c['jobs'] if status.get(jb['u']) is not False]; c['total'] = len(c['jobs']); dead_total += len(dead)
            report.append(f'- {c["n"]} (custom): {len(dead)} links 404 since {since} ({days} days, also for a browser), removed them'); continue
        report.append(f'- {c["n"]} (custom): {len(dead)}/{len(c["jobs"])} links 404 (since {since}), looks like a site change, kept all'); continue
    c['jobs'] = [jb for jb in c['jobs'] if status.get(jb['u']) is not False]; c['total'] = len(c['jobs']); dead_total += len(dead)
    report.append(f'- {c["n"]} (custom): removed {len(dead)} dead links')
on_board = {jb['u'] for c in B['companies'] for jb in c.get('jobs') or []}
for u in [u for u in DEAD if u not in on_board]: DEAD.pop(u, None)   # forget jobs that left the board

after_total = sum(len(c.get('jobs') or []) for c in B['companies'])
listed = {k for k, cos in feeds.items() if any(c.get('tier') == 1 and c.get('jobs') for c in cos)}   # feeds behind jobs we already list
listed_err = [k for k in errors if k in listed]
fail_share = len(listed_err) / max(1, len(listed))
hard = []
if fail_share > 0.30: hard.append(f'{len(listed_err)}/{len(listed)} feeds failed ({fail_share:.0%} > 30%)')
if after_total < before_total * 0.70: hard.append(f'total jobs would drop {before_total} → {after_total} (> 30%)')
if len(crashed) > max(5, len(feeds) // 10): hard.append(f'{len(crashed)} companies raised an error (a code bug, not one odd feed)')   # don't freeze the whole board

B['checked'] = f'{TODAY.day} {["Jan", "Feb", "March", "April", "May", "June", "July", "Aug", "Sept", "Oct", "Nov", "Dec"][TODAY.month - 1]} {TODAY.year}'
head = [f'# Job refresh {TODAY.isoformat()}' + (' (dry run)' if DRY else ''), '',
        f'- API feeds: {len(feeds)}, failed: {len(errors)}; custom career pages link-checked: {len(urls)} links, {dead_total} removed',
        f'- Jobs: {before_total} → {after_total} (new {stats["new"]}, closed {stats["closed"]}, still open {stats["updated"]})',
        f'- Full descriptions read from job pages: {desc_added["custom"]} (custom career pages) + {desc_added["backfill"]} (feeds without descriptions, {len(need)} pages checked)',
        f'- Companies that were shown as not hiring and now list jobs: {stats["promoted"]}',
        f'- Hiring-system detection: {det_checked} companies checked, {len(detected)} now read directly' + (f' ({len(todo) - det_checked} left for the next run)' if len(todo) > det_checked else ''),
        f'- Published salaries added: {stats["salaries_added"]}; companies kept as-is because of a suspicious result: {stats["suspicious"]}',
        f'- Companies kept as-is because their fetch failed: {stats["kept_failed"]}, of them because their feed data raised an error: {len(crashed)}' + (f' ⚠ {", ".join(crashed[:10])}' if crashed else ''),
        f'- Jobs already on the board dropped by the app-impact rule (app_roles.py): {role_total} at {len(role_report)} companies',
        f'- Result: ' + ('ABORTED, nothing written: ' + '; '.join(hard) if hard else ('not written (dry run)' if DRY else 'written')), '', '## Changes by company', '']
det_part = (['', '## Hiring systems found', ''] + detected) if detected else []
role_part = (['', '## Dropped by the app-impact rule', ''] + sorted(role_report)) if role_report else []
open(os.path.join(BUILD, 'refresh_report.md'), 'w', encoding='utf-8').write('\n'.join(head + sorted(report) + det_part + role_part) + '\n')
print('\n'.join(head))
if hard: sys.exit(1)
if DRY: sys.exit(0)

# ---- write board + descriptions
out = SRC[:I0] + 'const BOARD = ' + json.dumps(B, ensure_ascii=False, separators=(',', ':')) + ';\n' + SRC[J0:]
open(os.path.join(DATA, 'board_data.js'), 'w', encoding='utf-8').write(out)
for (ats, feed), cos in feeds.items():   # remember crawled pages that are not job ads, so they are not opened every day
    new_skip = (ats_more.CRAWL.get(feed) or {}).get('skip_new') or []
    for c in cos:
        if new_skip:
            e = DET.setdefault(c['n'], {})
            e['skip'] = list(dict.fromkeys((e.get('skip') or []) + new_skip))[-1500:]
json.dump(DET, open(DETECT_FILE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
refetched = {f'{a}:{f}' for (a, f) in results}
live = {jb['u'].rstrip('/') for c in B['companies'] for jb in c.get('jobs') or []}   # full URLs: some sites differ only after '?'
fresh_urls = {x['url'].rstrip('/') for x in new_desc}
kept = [x for x in D['jobs'] if (x.get('url') or '').rstrip('/') in live - fresh_urls]   # e.g. companies whose fetch failed this week
D = {'fetched': NOW.isoformat(), 'log': {k: len([x for x in new_desc if x['src'] == k]) for k in refetched}, 'jobs': new_desc + kept}
with gzip.open(os.path.join(DATA, 'descriptions.json.gz'), 'wt', encoding='utf-8', compresslevel=9) as f:
    json.dump(D, f, ensure_ascii=False)
print('written board_data.js and descriptions.json.gz')
