# -*- coding: utf-8 -*-
# One page per job with valid JobPosting markup (Google for Jobs).
# Only jobs whose full description we have from the hiring system's feed (descriptions.json)
# and that are still live in that feed. Writes /job/<slug>/ pages, sitemap-jobs.xml and
# /tmp/berlin/jobpages_map.json (ATS url -> our job page URL) for internal links.
import json, os, re, hashlib, datetime, shutil, html, urllib.parse
import bleach

SRC = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'build_programmatic.py'), encoding='utf-8').read()
exec(SRC[:SRC.index('def jsonld(objs):')])   # CSS, head(), FOOT, esc(), slugify(), B, COS, SITE, OUT, FAV
_BS = open(os.path.join(DATA, 'board_data.js'), encoding='utf-8').read(); _i = _BS.find('const IOS = '); _j = _BS.find('\nconst ', _i + 5)
IOS = json.loads(_BS[_i + 12:_j].strip().rstrip(';')) if _i >= 0 else {}   # Play app id -> App Store link
exec(SRC[SRC.index('def jsonld(objs):'):SRC.index('def jobposting_list')])  # jsonld(), breadcrumb()

D = json.load(__import__('gzip').open(os.path.join(DATA,'descriptions.json.gz'), 'rt', encoding='utf-8'))
FETCHED = D['fetched'][:10]
VALID_THROUGH = (datetime.date.fromisoformat(FETCHED) + datetime.timedelta(days=30)).isoformat()
# Apply links that answered 404/410 in two or more refreshes but were kept by refresh_jobs.py's site-change rail ("_dead" in
# ats_detect.json): the page stays, without JobPosting markup, with the "may no longer be open" note shown and the
# buttons pointing at the company's careers site. Google: remove the markup once a job is no longer open.
try: DEAD = {u for u, d in (json.load(open(os.path.join(DATA, 'ats_detect.json'), encoding='utf-8')).get('_dead') or {}).items() if d < FETCHED}
except Exception: DEAD = set()
idx = {}; _base = {}
for j in D['jobs']:
    for k in filter(None, [j.get('url'), str(j.get('id') or '')]):
        idx.setdefault(k.rstrip('/'), j)
        _base.setdefault(k.split('?')[0].rstrip('/'), []).append(j)
for k, v in _base.items():   # a query-less URL is only a key when it points at exactly one job
    if len({id(x) for x in v}) == 1: idx.setdefault(k, v[0])

def match(u):
    m = idx.get(u.rstrip('/')) or idx.get(u.split('?')[0].rstrip('/'))
    if m: return m
    for i in reversed(re.findall(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|\d{6,}', u)):
        if i in idx: return idx[i]
    return None

TAGS = ['p', 'br', 'ul', 'ol', 'li', 'strong', 'b', 'em', 'i', 'h2', 'h3', 'h4', 'a', 'blockquote']
# Some careers sites put HTML-escaped tags into their JSON-LD next to real ones ("&lt;p&gt;<div>..."), which would show
# up as literal "<p>" on the page and in the meta description. Unescape just those tag-shaped sequences.
_ESC_TAG = re.compile(r'&lt;(/?(?:p|div|br|ul|ol|li|strong|b|em|i|h[1-6]|a|span|font|section)\b.*?)&gt;', re.I | re.S)
# rexx careers pages (BUDNI, Segmüller, Cornelsen) embed a video-consent widget whose text ends up in the ad.
_CONSENT = re.compile(r'(?:<h\d>\s*)?Redaktionell empfohlener externer Inhalt.*?\(Datenschutzerkl(?:ä|&auml;)rung\)\.?', re.S)
def _abs_links(h, base):
    # Ads copied from a careers site can carry site-relative links ("/de/jobs/..."). On our domain they would point to
    # pages that don't exist (8 Oct: 42 AUTOHERO pages failed check_site). Resolve them against the ad's own URL, or
    # keep only the link text when that isn't possible.
    def fix(m):
        href = html.unescape(m.group(1))
        if re.match(r'(?i)(https?:|mailto:)', href): return m.group(0)
        if base and re.match(r'(?i)https?://', base) and not href.startswith('#'):
            return '<a href="' + html.escape(urllib.parse.urljoin(base, href), quote=True) + '">'
        return '<a>'
    h = re.sub(r'<a href="([^"]*)">', fix, h)
    return re.sub(r'<a>(.*?)</a>', r'\1', h, flags=re.S)

ZERO_WIDTH = re.compile('[%s-%s%s%s]' % (chr(0x200b), chr(0x200d), chr(0x2060), chr(0xfeff)))   # zero-width space/joiners, word joiner, BOM
def sanitize(h, base=None):
    h = h.replace('\\r\\n', '\n').replace('\\n', '\n')   # some feeds (Miele, Thalia, Bünting, TeleClinic) store newlines as backslash + n
    h = _ESC_TAG.sub(lambda m: '<' + html.unescape(m.group(1)) + '>', h)
    h = _CONSENT.sub('', h)
    h = re.sub(r'<h1[^>]*>', '<h3>', h, flags=re.I).replace('</h1>', '</h3>')
    h = re.sub(r'<(div|section|span|font)[^>]*>|</(div|section|span|font)>', lambda m: '' if m.group(0).lower().startswith(('<span', '</span', '<font', '</font')) else ('<p>' if not m.group(0).startswith('</') else '</p>'), h, flags=re.I)
    h = bleach.clean(h, tags=TAGS, attributes={'a': ['href']}, strip=True)
    h = h.replace('&amp;amp;', '&amp;')   # some feeds (Europa-Park) store "&" escaped twice, so pages showed "F&amp;B"
    h = _abs_links(h, base)
    h = re.sub(r'<a href=', '<a rel="nofollow noopener" target="_blank" href=', h)
    h = re.sub(r'(<p>\s*(&nbsp;|\s)*</p>\s*)+', '', h)
    h = re.sub(r'(<br\s*/?>\s*){3,}', '<br><br>', h)
    return h.strip()

def text_len(h): return len(re.sub(r'<[^>]+>', '', h))

def emp_type(j, jb):
    s = ' '.join(str(x or '') for x in (j.get('et'), j.get('sched'), jb.get('t'), jb.get('facts'))).lower()
    out = []
    if re.search(r'werkstud|working student', s): out = ['PART_TIME', 'INTERN']
    elif re.search(r'\binterns?\b|praktik|internship', s): out = ['INTERN']
    elif re.search(r'part.?time|teilzeit|parttime|minijob', s): out = ['PART_TIME']
    elif re.search(r'freelanc|freiberuf|contractor', s): out = ['CONTRACTOR']
    elif re.search(r'temporary|befristet|fixed.?term|temp', s): out = ['TEMPORARY']
    else: out = ['FULL_TIME']
    return out

def salary(sal):
    if not sal or not re.search(r'\d', sal): return None
    unit = 'HOUR' if '/h' in sal else 'MONTH' if 'Monat' in sal or '/month' in sal.lower() else 'YEAR'
    nums = []
    for m in re.finditer(r'(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*([kK])?', sal.split('•')[0]):
        t = m.group(1)
        v = float(re.sub(r'[.,]', '', t)) if re.fullmatch(r'\d{1,3}(?:[.,]\d{3})+', t) else float(t.replace(',', '.'))
        nums.append((v, bool(m.group(2))))
    has_k = any(k for _, k in nums)
    # "70-90k": the k belongs to both numbers, so a bare number under 1,000 next to a k-number is thousands too
    nums = [v * 1000 if (k or (has_k and v < 1000)) else v for v, k in nums]
    nums = [n for n in nums if n > 0]
    if not nums: return None
    val = {"@type": "QuantitativeValue", "unitText": unit}
    if len(nums) >= 2 and max(nums) != min(nums): val.update(minValue=min(nums), maxValue=max(nums))
    else: val.update(value=nums[0])
    return {"@type": "MonetaryAmount", "currency": "EUR", "value": val}

def is_de(h):
    t = ' ' + re.sub(r'<[^>]+>', ' ', h).lower() + ' '
    return sum(t.count(w) for w in (' und ', ' die ', ' der ', ' wir ', ' mit ', ' für ')) > sum(t.count(w) for w in (' and ', ' the ', ' we ', ' with ', ' for ', ' you '))

def iso(d):
    """A feed date as YYYY-MM-DD, or None. Besides ISO dates the feeds send "20261009" (BMW), "01-10-2026 09:26"
    (AUTO1/AUTOHERO) and "Fri Sep 18 02:00:00 UTC 2026" (Deka/S Broker, Telefónica, DAK, SIGNAL IDUNA); those used to
    fall through to the refresh date. Impossible dates (Hamburger Hochbahn sends "2026-14-10") give None."""
    if not d: return None
    d = str(d).strip()
    for rx, order in ((r'(\d{4})-(\d{2})-(\d{2})', 'ymd'), (r'(\d{4})(\d{2})(\d{2})$', 'ymd'), (r'(\d{2})[-.](\d{2})[-.](\d{4})\b', 'dmy')):
        g = re.match(rx, d)
        if g:
            y, mo, da = (int(x) for x in (g.groups() if order == 'ymd' else g.groups()[::-1]))
            try: return datetime.date(y, mo, da).isoformat()
            except ValueError: return None
    try: return datetime.datetime.strptime(d, '%a %b %d %H:%M:%S UTC %Y').date().isoformat()
    except ValueError: return None

FETCHED_AT = datetime.datetime.fromisoformat(D['fetched'])
YEAR_AGO = (datetime.date.fromisoformat(FETCHED) - datetime.timedelta(days=365)).isoformat()
def fake_pub(d):
    """True for a 'pub' that is the fetch time minus exactly two years. AXA's iCIMS pages generate their datePosted
    when the page is read (2024-10-19T09:42:56Z for a crawl at 2026-10-19T09:40Z), so every AXA job looked 2 years old."""
    try: t = datetime.datetime.fromisoformat(str(d).replace('Z', '+00:00'))
    except (TypeError, ValueError): return False
    if t.tzinfo is None: return False
    try: two_years_ago = FETCHED_AT.replace(year=FETCHED_AT.year - 2)
    except ValueError: two_years_ago = FETCHED_AT - datetime.timedelta(days=730)
    return abs((t - two_years_ago).total_seconds()) < 3 * 3600

def co_slug(name):
    sl = slugify(name)
    return sl if os.path.isdir(os.path.join(OUT, 'companies', sl)) else None

JOB_DIR = os.path.join(OUT, 'job')
def page_sig(h):
    """What counts as a real change for the sitemap's lastmod: title, meta description, apply link, ad text and whether
    the page has JobPosting markup. Not the daily "last checked" date or validThrough, which change on every refresh."""
    ms = [re.search(r'<title>(.*?)</title>', h, re.S), re.search(r'<meta name="description" content="([^"]*)"', h),
          re.search(r'class="cta applybtn" href="([^"]*)"', h), re.search(r'<div class="jd">(.*?)</div>', h, re.S)]
    return hashlib.md5(('\n'.join(m.group(1) if m else '' for m in ms) + str('"JobPosting"' in h)).encode()).hexdigest()
# datePosted of jobs whose feed gives no date: keep the first day we saw the job (read from the page the last build
# wrote) instead of the refresh date, which moved forward with every refresh (BMW, ABOUT YOU, AUTOHERO, S Broker, …).
# Google: datePosted is the date the job was first posted.
PREV_POSTED = {}; PREV_SIG = {}
for _sl in (os.listdir(JOB_DIR) if os.path.isdir(JOB_DIR) else []):
    try: _h = open(os.path.join(JOB_DIR, _sl, 'index.html'), encoding='utf-8').read()
    except OSError: continue
    _m = re.search(r'"datePosted":\s*"(\d{4}-\d{2}-\d{2})', _h)
    if _m: PREV_POSTED[_sl] = _m.group(1)
    PREV_SIG[_sl] = page_sig(_h)
# sitemap-jobs.xml lastmod: the day the page appeared or its content last changed, not the refresh date on every URL
# (Google uses lastmod only if it is consistently accurate; then new pages stand out from the ~3,900 unchanged ones).
try: PREV_LASTMOD = dict(re.findall(r'/job/([^/<]+)/</loc><lastmod>(\d{4}-\d{2}-\d{2})<', open(os.path.join(OUT, 'sitemap-jobs.xml'), encoding='utf-8').read()))
except OSError: PREV_LASTMOD = {}
shutil.rmtree(JOB_DIR, ignore_errors=True)   # local build dir only; the repo copy is handled at deploy time
os.makedirs(JOB_DIR, exist_ok=True)

EXPIRE_JS = ("<script>(function(){var v='" + VALID_THROUGH + "';if(new Date()>new Date(v+'T23:59:59')){var b=document.getElementById('expired');if(b)b.hidden=false;var a=document.querySelectorAll('.applybtn');for(var i=0;i<a.length;i++)a[i].style.display='none';}})();</script>")
def costrip(c, cname, cslug, L):
    """The app behind the job, under the title: icon, app name, store links, installs, link to the company page."""
    app = (c.get('apps') or [{}])[0]
    icon = f'<img src="{esc(c["icon"])}" alt="" width="48" height="48">' if (c.get('icon') or '').startswith('data:image') else ''
    ios = IOS.get(app.get('id') or '')
    stores = ''
    if app.get('id'):
        stores += (f'<a class="store" href="https://play.google.com/store/apps/details?id={urllib.parse.quote(app["id"])}" '
                   f'target="_blank" rel="noopener nofollow">Google Play &#8599;</a>')
    if ios and ios.get('url'):
        stores += f'<a class="store" href="{esc(ios["url"])}" target="_blank" rel="noopener nofollow">App Store &#8599;</a>'
    n_roles = len(c.get('jobs') or [])
    bits = [L('von', 'by') + ' ' + esc(cname)]
    if app.get('i'): bits.append(esc(app['i']) + L(' Downloads (Android)', ' installs (Android)'))
    if cslug:
        bits.append(f'<a href="{L("", "/en")}/companies/{cslug}/">' + (L(f'{n_roles} offene Stellen', f'{n_roles} open roles') if n_roles > 1 else L('Zum Unternehmen', 'Company page')) + ' &rarr;</a>')
    return (f'<div class="costrip">{icon}<div class="ct"><span class="lbl">{L("Die App", "The app")}</span>'
            + (f'<b><a href="{L("", "/en")}/apps/{APP_SLUG[app["id"]]}/">{esc(app.get("t") or cname)}</a></b>' if app.get('id') in APP_SLUG else f'<b>{esc(app.get("t") or cname)}</b>') + f'<span class="by">{" &middot; ".join(bits)}</span></div>'
            + (f'<div class="stores">{stores}</div>' if stores else '') + '</div>')

# "All jobs" goes back in history when the visitor came from the board (keeps their filters and scroll position);
# the dark Apply bar appears once the first Apply button has scrolled out of view.
BACK_JS = ("<script>(function(){var b=document.getElementById('backlink');try{var r=document.referrer&&new URL(document.referrer);"
           "if(r&&r.origin===location.origin&&(r.pathname==='/'||r.pathname==='/index.html')&&history.length>1)b.addEventListener('click',function(e){e.preventDefault();history.back();});}catch(e){}"
           "var s=document.getElementById('stick'),a=document.querySelector('.applybtn');if(s&&a&&'IntersectionObserver' in window)"
           "new IntersectionObserver(function(es){var on=!es[0].isIntersecting&&es[0].boundingClientRect.top<0;s.classList.toggle('on',on);s.setAttribute('aria-hidden',on?'false':'true');}).observe(a);})();</script>")
EXTRA_CSS = """<style>
.jd{background:var(--surface);border:1.5px solid var(--line);border-radius:10px;padding:18px 20px;margin-top:14px;font-size:15.5px;line-height:1.65;overflow-wrap:anywhere}
.jd h2,.jd h3,.jd h4{font-family:Archivo;font-weight:800;font-size:17px;margin:20px 0 6px}
.jd ul{padding-left:20px}.jd p{margin:0 0 12px}
.expired{background:#FFE9E3;color:#7A1F0C;border:1.5px solid #7A1F0C;border-radius:8px;padding:12px 14px;margin:10px 0;font-weight:700}
.note{color:var(--faint);font-size:12.5px;margin-top:10px}
.ctx{border:1.5px solid var(--line);border-left:5px solid #FFD400;border-radius:10px;padding:12px 16px;margin:14px 0 0;background:var(--surface);font-size:14.5px;line-height:1.5}
.ctx .lbl{display:block;font:800 10.5px/1.2 Archivo,sans-serif;letter-spacing:.1em;text-transform:uppercase;color:var(--faint);margin-bottom:6px}
.ctx ul{margin:0;padding-left:18px}.ctx li{margin:3px 0}
.costrip{display:flex;align-items:center;gap:13px;flex-wrap:wrap;background:var(--surface);border:1.5px solid var(--line);border-radius:10px;padding:12px 14px;margin:14px 0 6px}
.costrip img{width:48px;height:48px;border-radius:9px;flex:none}.costrip .ct{min-width:0;flex:1 1 220px}
.costrip .lbl{display:block;font:800 10.5px/1.2 Archivo,sans-serif;letter-spacing:.1em;text-transform:uppercase;color:var(--faint)}
.costrip b{display:block;font-size:16px;line-height:1.3;margin-top:2px}
.costrip .by{color:var(--muted);font-size:12.5px}.costrip .by a{color:var(--ink);font-weight:700;text-decoration:none}.costrip .by a:hover{text-decoration:underline}
.costrip .stores{display:flex;gap:8px;flex-wrap:wrap}
.costrip .store{border:1.5px solid var(--line);border-radius:6px;padding:7px 11px;font-weight:800;font-size:13px;text-decoration:none;white-space:nowrap;background:var(--bg)}
.costrip .store:hover{background:#131310;color:#FFD400;border-color:#131310}
h1{view-transition-name:job-title;width:fit-content;max-width:100%}.costrip img{view-transition-name:job-logo}   /* the board card morphs into these */
.back{display:inline-block;margin:8px 0 -18px;padding:10px 0;font-weight:800;font-size:13.5px;color:var(--ink);text-decoration:none}
.back:hover{text-decoration:underline}
.stick{position:fixed;left:0;right:0;bottom:0;z-index:30;background:#131310;color:#F4F1E0;transform:translateY(110%);transition:transform .2s;padding:10px 16px calc(10px + env(safe-area-inset-bottom,0px))}
.stick.on{transform:none}
.stick .in{max-width:860px;margin:0 auto;display:flex;align-items:center;gap:14px}
.stick .tx{min-width:0;flex:1}.stick .tx b{display:block;font:800 14.5px Archivo,sans-serif;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stick .tx span{font-size:12px;color:#B8B5A3}
.stick .cta{margin:0;flex:none;white-space:nowrap}
@media (max-width:880px){.stick{bottom:calc(52px + env(safe-area-inset-bottom,0px));padding-bottom:10px;border-bottom:1px solid #2c2c24}}
</style>"""

# Some feeds end the ad title with a call to action ('… in Teltow – Jetzt bewerben!'). Dropped from the shown title,
# the JobPosting title and the title-city lookup; the URL keeps its old slug (PINNED), new slugs use the raw title as before.
CTA_SUFFIX = re.compile(r'\s*[–-]\s*jetzt bewerben!?\s*$', re.I)
pages = []; mapping = {}; per_co = {}
seen_slugs = set()
# Keep a job's URL when the employer retitles the ad (or the company is renamed): reuse the slug from the last build.
try: PINNED = {u: p.strip('/').split('/')[-1] for u, p in json.load(open(os.path.join(DATA, 'jobpages_map.json'), encoding='utf-8')).items()}
except Exception: PINNED = {}
# BMW's careers page leaks a Java object name and the page's whole fact box into the crawled title ("... (w/m/x)
# com.bmw.grpw.core.models.jobfinder.IdDisplayItem@19ccaeb6 20261013 Automotive Munich ... Print Page URL of this page was
# copied to paste buffer"). Cut it for the page; the slug keeps it, so URLs don't change.
JAVA_JUNK = re.compile(r'\s+(?:[a-z]\w*\.){3,}\w+@[0-9a-f]{6,}\b.*$', re.S)
for c in COS:
    for jb in c.get('jobs') or []:
        if jb['u'] in mapping: continue   # same ad listed under two companies (Douglas/Parfümerie Akzente): the first company in board order owns it, so its page doesn't flip between builds
        m = match(jb['u'])
        if not m or not m.get('desc'): continue
        desc = sanitize(m['desc'], jb['u'])
        if text_len(desc) < 300: continue
        cs = slugify(c['n'])
        h = hashlib.md5(jb['u'].encode()).hexdigest()[:6]
        slug = PINNED.get(jb['u']) or f"{cs}-{slugify(jb['t'])[:60].strip('-')}-{h}"
        if slug in seen_slugs: continue
        seen_slugs.add(slug)
        if ZERO_WIDTH.search(jb['t']): jb = dict(jb, t=ZERO_WIDTH.sub('', jb['t']).strip())   # FRITZ!, LVB: zero-width spaces in the feed title
        if CTA_SUFFIX.search(jb['t']): jb = dict(jb, t=CTA_SUFFIX.sub('', jb['t']))
        if JAVA_JUNK.search(jb['t']): jb = dict(jb, t=JAVA_JUNK.sub('', jb['t']), facts=JAVA_JUNK.search(jb['t']).group(0))   # facts: "Internship Full-time" still sets employmentType
        rec = dict(c=c, jb=jb, m=m, desc=desc, slug=slug)
        pages.append(rec); per_co.setdefault(c['n'], []).append(rec)
        mapping[jb['u']] = f"/job/{slug}/"

import sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from regions import REGION
# ---- "In context" block and similar jobs (page_value.py): facts the employer's own ad can't give ----
import collections, salary_detect, page_value
SAL = salary_detect.salary_map(COS, DATA)
FACTS = page_value.Facts(COS, SAL, DATA)
BY_TEAM = collections.defaultdict(list)
for _r in pages: BY_TEAM[_r['jb'].get('d')].append(_r)
HUB_N = collections.Counter((jb.get('d'), c.get('city')) for c in COS if c.get('city') for jb in c.get('jobs') or [] if jb.get('d') in DISC)
def in_context(rec, cname, cslug, de):
    """A few lines that put the ad in context: pay stated or not (vs. the company and all app companies), the pay range
    in comparable ads that state it, the company's hiring trend, and the matching role x city page."""
    c, jb = rec['c'], rec['jb']; L = (lambda a, b: a if de else b); short = esc(short_co(cname)); lines = []
    x = SAL.get(jb['u'])
    if x and x['checked'] and FACTS.board_share is not None:
        q = round(100 * FACTS.board_share); s_, n_ = FACTS.pay.get(c['n'], (0, 0))
        if x['sal']:
            lab = salary_detect.pay_label(x, 'de' if de else 'en', jb.get('sal') or None)
            lines.append(L(f"Diese Anzeige nennt ein Gehalt{(': ' + esc(lab)) if lab else ''}. Das machen nur {q} % der Anzeigen von App-Firmen.",
                           f"This ad states the pay{(': ' + esc(lab)) if lab else ''}. Only {q}% of ads from app companies do."))
        else:
            co_part = ('' if n_ < 2 else L(f" Bei {short} nennt keine der {n_} Anzeigen eins,", f" None of {short}'s {n_} ads state it;") if not s_
                       else L(f" Bei {short} nennen {s_} von {n_} Anzeigen eins,", f" At {short}, {s_} of {n_} ads state it;"))
            lines.append(L(f"Diese Anzeige nennt kein Gehalt.{co_part} über alle App-Firmen sind es {q} %.",
                           f"This ad doesn't state the pay.{co_part} across all app companies it's {q}%."))
    d = jb.get('d'); team = DISC.get(d, ('', ''))[1] if de else ROLE_EN.get(d, DISC.get(d, ('', ''))[1])
    pr = FACTS.team_pay_range(d) if d in DISC else None
    if pr and x and x.get('rt') == 'pro':
        E = lambda v: page_value.euro(v, de)
        lines.append(L(f"{team}-Anzeigen von App-Firmen, die ein Jahresgehalt nennen, liegen meist bei {E(pr['lo'])} bis {E(pr['hi'])} (Median {E(pr['med'])}, aus {pr['n']} Anzeigen auf dem Board).",
                       f"{team} ads from app companies that state a yearly salary mostly pay {E(pr['lo'])} to {E(pr['hi'])} (median {E(pr['med'])}, from {pr['n']} ads on the board)."))
    tr = FACTS.trend_sentence(c['n'], short, de)
    if tr and cslug: lines.append(tr.replace(short, f'<a href="{L("", "/en")}/companies/{cslug}/">{short}</a>', 1))
    city = c.get('city')
    if d in DISC and city and HUB_N[(d, city)] >= 5:
        hub = f"/jobs/{DISC[d][0]}/{city_slug(city)}/" if de else f"/en/jobs/{ROLE_EN_SLUG[d]}/{city_slug(city)}/"
        lines.append(f'<a href="{hub}">' + L(f"Alle {HUB_N[(d, city)]} {team}-Jobs bei App-Firmen in {esc(city)}", f"All {HUB_N[(d, city)]} {team.lower()} jobs at app companies in {esc(city)}") + ' &rarr;</a>')
    if not lines: return ''
    return '<div class="ctx"><span class="lbl">' + L('Einordnung', 'In context') + '</span><ul>' + ''.join(f'<li>{l}</li>' for l in lines) + '</ul></div>'
def similar_html(rec, de):
    sim = page_value.similar_jobs(rec, BY_TEAM)
    if not sim: return ''
    L = (lambda a, b: a if de else b)
    return f"<h2>{L('Ähnliche Stellen bei anderen App-Firmen', 'Similar jobs at other app companies')}</h2>" + ''.join(
        f'<a class="row" href="/job/{r["slug"]}/"><div class="m"><div class="t">{esc(r["jb"]["t"])}</div>'
        f'<div class="d">{esc(short_co(r["c"]["n"].split("|")[0].strip()))} &middot; {esc(r["jb"].get("loc") or r["c"].get("city") or "")}</div></div>'
        f'<span class="apply">{L("Ansehen", "View")}</span></a>' for r in sim)
# Feed values can be strings: descriptions.json stores rem as "True"/"False", and bool("False") is True.
def truthy(v): return v is True or str(v).strip().lower() in ('true', '1', 'yes')
CITY_ALIAS = {'munich': 'München', 'muenchen': 'München', 'cologne': 'Köln', 'koeln': 'Köln', 'nuremberg': 'Nürnberg',
              'frankfurt': 'Frankfurt am Main', 'hanover': 'Hannover', 'duesseldorf': 'Düsseldorf', 'esslingen': 'Esslingen am Neckar',
              'immenstadt': 'Immenstadt i. Allgäu', 'freiburg': 'Freiburg im Breisgau', 'offenbach': 'Offenbach am Main',
              'ludwigshafen': 'Ludwigshafen am Rhein'}
_KNOWN = sorted(REGION, key=len, reverse=True)
# Jobs outside Germany (a few feeds list e.g. Amsterdam roles): keep their own city and country in the markup, never
# the company's German address. Google: the job location must be accurate.
FOREIGN = {'Amsterdam': 'NL', 'Rotterdam': 'NL', 'Barcelona': 'ES', 'Madrid': 'ES', 'London': 'GB', 'Paris': 'FR',
           'Lisbon': 'PT', 'Lisboa': 'PT', 'Porto': 'PT', 'Vienna': 'AT', 'Wien': 'AT', 'Zurich': 'CH', 'Zürich': 'CH',
           'Dublin': 'IE', 'Warsaw': 'PL', 'Prague': 'CZ', 'Milan': 'IT', 'Stockholm': 'SE', 'Copenhagen': 'DK',
           'Vilnius': 'LT', 'Tallinn': 'EE', 'Helsinki': 'FI', 'Oslo': 'NO', 'Brussels': 'BE'}
_FOREIGN_TITLE = re.compile(r'[-–|,(]\s*(' + '|'.join(FOREIGN) + r')\s*\)?\s*$', re.I)
def foreign_in_title(t):
    """'(Senior) Data Analyst (m/f/d) - Barcelona' -> 'Barcelona' (city named at the end of the title)."""
    m = _FOREIGN_TITLE.search(t or '')
    return next((k for k in FOREIGN if k.lower() == m.group(1).lower()), None) if m else None
_PLACE = re.compile(r"[A-ZÄÖÜ][a-zäöüß]{2,}(?:[ -](?:am|an|im|in|der|bei|ob|a\.|i\.|[A-ZÄÖÜ][a-zäöüß]+\.?))*")
_NOT_PLACE = re.compile(r'^(Deutschland|Germany|Bundesweit|Deutschlandweit|Remote|Hybrid|Home|Office|Büro|Vertrieb|Unspecified|'
                        r'Bayern|Hessen|Sachsen|Thüringen|Brandenburg|Berlin Brandenburg|Europe|Europa|EMEA|DACH|Region|Umgebung|Zentrale|Hauptsitz|Headquarters|HQ|Standort|Filiale|Außendienst)\b|region$|umgebung$', re.I)
# City named in the job title, for feeds whose location is only "Deutschland" or "Remote" ('o2 Shop Schwerin 2027',
# 'Greven - Ausbildung …', '… in Mönchengladbach (all genders)', 'Sales Manager - Göttingen / Kassel'). Known places
# (regions.py) only, and only in these fixed spots of the title; Rust, Essen, Hamm and Halle count only after "in".
_TITLE_TAG = r'\s*(?:[(\[][^)\]]*[)\]]\s*|\d{4}\s*|[*,]\s*)*$'   # trailing gender tags, "2027", "*"
_TITLE_ALIAS = {'Heidenheim': 'Heidenheim an der Brenz', 'Limburg': 'Limburg an der Lahn', 'Frankenthal': 'Frankenthal (Pfalz)',
                'Dallgow': 'Dallgow-Döberitz', 'Freiburg': 'Freiburg im Breisgau', 'Frankfurt': 'Frankfurt am Main',
                'Ludwigshafen': 'Ludwigshafen am Rhein'}
_KNOWN_RE = '|'.join(re.escape(k) for k in sorted(set(REGION) | set(_TITLE_ALIAS), key=len, reverse=True))
_TITLE_CITY = [re.compile(x) for x in (
    r'^\s*(?P<a>' + _KNOWN_RE + r')\s+[-–]\s',                                              # 'Greven - Ausbildung …'
    r'[-–|]\s*(?P<a>' + _KNOWN_RE + r')(?:\s*/\s*(?P<b>' + _KNOWN_RE + r'))?' + _TITLE_TAG,   # '… - Göttingen / Kassel (m/w/d)'
    r"(?:o2 Shop|L'Osteria|Filiale|Store Manager|Beauty Expert|Vollzeit|Teilzeit|Std\./Woche)\s+(?P<a>" + _KNOWN_RE + r')(?![\wäöüß-])',
    r'\bin\s+(?P<a>' + _KNOWN_RE + r')' + _TITLE_TAG)]                                        # '… in Mönchengladbach (all genders)'
_TITLE_AMBIG = {'Rust', 'Essen', 'Hamm', 'Halle'}
def title_cities(t):
    for i, rx in enumerate(_TITLE_CITY):
        m = rx.search(t or '')
        if m:
            out = [_TITLE_ALIAS.get(x, x) for x in (m.group('a'), m.groupdict().get('b')) if x and (i == 3 or x not in _TITLE_AMBIG)]
            if out: return out
    return []
def job_cities(loc, fallback, title=None):
    """The job's own city/cities from the feed location ('Berlin / Hamburg', 'Office Frankfurt/Hybrid', 'Munich').
    Known German cities (regions.py) first; else a clean German place name from the feed ('Gießen'), never the
    company's HQ; else a known foreign city; else a known city named in the job title (feeds that only say
    "Deutschland" or "Remote"); the company city only if neither names a place at all."""
    out = []; places = []
    for p in re.split(r'[/,|]|\s+(?:or|oder|und|u\.|and)\s+', loc or ''):
        p = re.sub(r'\(.*?\)|\([^)]*$|\b(office|hybrid|remote|home.?office)\b', ' ', p, flags=re.I)
        p = re.sub(r'\s+', ' ', p).strip(' -')
        p = re.sub(r'\s+(?:region|und umgebung|umgebung)$', '', p, flags=re.I)   # 'Stuttgart region'
        p = CITY_ALIAS.get(p.lower(), p)
        if p not in REGION and '-' in p and p.split('-')[0] in REGION: p = p.split('-')[0]      # 'Hamburg-Eppendorf'
        if p not in REGION and ' bei ' in p and p.split(' bei ')[0] in REGION: p = p.split(' bei ')[0]   # 'Schönefeld bei Berlin'
        if p in REGION and p not in out: out.append(p)
        elif _PLACE.fullmatch(p) and not _NOT_PLACE.search(p) and p not in FOREIGN and p not in places: places.append(p)
    if not out:   # city only in brackets, e.g. 'Green Campus (Kiel)'
        out = [k for k in _KNOWN if re.search(r'\(' + re.escape(k) + r'\)', loc or '')][:1]
    if not out and places:   # a German town the region table doesn't know yet ('Gießen'): its own name, never the HQ
        out = places[:3]
    if not out:   # a city outside Germany, e.g. 'Amsterdam'
        out = [k for k in FOREIGN if re.search(r'\b' + re.escape(k) + r'\b', loc or '', re.I)][:1]
    if not out and title:   # feed location names no place ('Deutschland', 'Remote'): the city in the title, if any
        out = title_cities(title)
    return out or [fallback]
def postal_address(c, city):
    """PostalAddress for the company's office in `city`. Street and postcode only when the company's
    registered address is in that same city (never guessed); state from the city."""
    a = {"@type": "PostalAddress", "addressLocality": city}
    if city in FOREIGN:
        a["addressCountry"] = FOREIGN[city]
        return a
    addr = c.get('addr') or ''
    if addr and city in addr:
        street = re.split(r',|\s\d{5}\s', addr)[0].strip()
        if street and street != city: a["streetAddress"] = street
        m = re.search(r'\b(\d{5})\b', addr)
        if m: a["postalCode"] = m.group(1)
    if city in REGION: a["addressRegion"] = REGION[city]
    a["addressCountry"] = "DE"
    return a

# Title and meta description: short and made of the job's facts. Gender tags like "(m/w/d)" are dropped from the
# <title> only (the page H1 and JobPosting keep the full title), and legal suffixes from the company name.
GENDER = re.compile(r'\s*[(\[]\s*(?:(?:[mwfdxi]|div|gn\*?|all\s+genders?|alle\s+geschlechter)\s*[/|,*.]?\s*)+[)\]]', re.I)
LEGAL = re.compile(r'\s+(?:GmbH\s*&\s*Co\.?\s*KG(?:aA)?|GmbH|AG|SE|KG|KGaA|UG|mbH|e\.\s?V\.|Ltd\.?|Inc\.?|B\.V\.|S\.A\.)(?=\s|$|,).*$')
def short_title(t):
    t = re.sub(r'\s+', ' ', GENDER.sub('', t or '')).strip(' -–|,')
    return t or re.sub(r'\s+', ' ', t).strip()
def short_co(n):
    return LEGAL.sub('', n).strip() or n
ET_LABEL = {"FULL_TIME": ("Vollzeit", "Full-time"), "PART_TIME": ("Teilzeit", "Part-time"), "INTERN": ("Praktikum", "Internship"),
            "CONTRACTOR": ("Freelance", "Freelance"), "TEMPORARY": ("Befristet", "Temporary")}
FULLY_REMOTE = re.compile(r'fully[ -]remote|100\s*%\s*remote|remote[ -]first|remote[ -]only|work from anywhere|full[ -]remote|'
                          r'vollständig remote|komplett remote|ausschließlich remote|100\s*%\s*(?:im\s+)?home[ -]?office|'
                          r'komplett im home[ -]?office|vollständig im home[ -]?office', re.I)
def contract_label(et, jt, k):
    if re.search(r'ausbildung|azubi|apprentice', jt, re.I): return ("Ausbildung", "Apprenticeship")[k]
    if 'PART_TIME' in et and 'INTERN' in et: return ("Werkstudent", "Working student")[k]
    return ET_LABEL[et[-1]][k]
NOT_A_JOB = re.compile(r'initiativbewerbung|open application|unsolicited application|speculative application|'
                       r'keine passende stelle|blindbewerbung|\binitiativ\b|bewerbertag|schnuppertag|recruiting[ -]event|schick uns deine bewerbung|talent ?pool', re.I)
def job_desc(jt, co, where, de, et, remote, sal, desc_html):
    """~155 chars, unique per job: company, place, role, contract, remote, salary, then the ad's own opening words."""
    k = 0 if de else 1
    facts = [contract_label(et, jt, k)]
    if remote: facts.append("remote/hybrid möglich" if de else "remote/hybrid possible")
    if sal: facts.append(("Gehalt " if de else "salary ") + sal.split('•')[0].strip())
    s = f"{co}, {where}: {jt.rstrip('.')}. ".replace(', Remote:', ' (Remote):') + ', '.join(facts) + '. '
    body = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', desc_html)).replace('\xa0', ' ')).strip()
    s += body
    if len(s) > 158:
        s = s[:158].rsplit(' ', 1)[0].rstrip(' ,.;:-–(') + '…'
    return s

for rec in pages:
    c, jb, m, desc, slug = rec['c'], rec['jb'], rec['m'], rec['desc'], rec['slug']
    url = f"{SITE}/job/{slug}/"
    city = c.get('city') or 'Berlin'
    loc = jb.get('loc') or m.get('loc') or city
    fc = foreign_in_title(jb['t'])
    if fc and fc.lower() not in loc.lower(): loc = fc   # the feed says "Berlin", the title says "- Barcelona"
    cities = job_cities(loc, city, jb['t'])
    remote = truthy(jb.get('rem')) or truthy(m.get('rem')) or bool(re.search(r'remote|home.?office', f"{jb['t']} {loc}", re.I))
    # Google: TELECOMMUTE only for fully remote jobs ("Don't mark up jobs that allow occasional work-from-home").
    # Hiring systems' remote flag often means remote-friendly or hybrid, so a job counts as fully remote only if its
    # location names no city (e.g. "Remote", "Deutschland") or the ad itself says fully remote / remote-first.
    known_city = any(x for x in job_cities(loc, None, jb['t']))
    ad_text = re.sub(r'<[^>]+>', ' ', desc)
    hybrid = bool(re.search(r'\bhybrid', f"{jb['t']} {loc}", re.I))
    says_fully = bool(FULLY_REMOTE.search(f"{jb['t']} {ad_text}"))
    fully_remote = remote and not hybrid and (says_fully or not known_city)
    de = is_de(desc)
    prev_posted = PREV_POSTED.get(slug)
    if fake_pub(m.get('pub')):
        # the first-seen date the refresh stored ('p') and earlier builds' datePosted carry the same fake two years:
        # add them back, which gives the day we first saw the job
        unfake = lambda d: str(int(d[:4]) + 2) + d[4:] if d and d < YEAR_AGO else d
        prev_posted = unfake(prev_posted)
        posted = unfake(iso(jb.get('p')))
    else:
        posted = iso(m.get('pub')) or iso(m.get('upd')) or iso(jb.get('p'))
    # never in the future (a feed's 'pub' can be a later date: Hamburger Hochbahn showed "Veröffentlicht 2026-11-10"),
    # and a future date falls back to the previous page's date instead of the refresh date, so it doesn't move every refresh
    if not posted or posted > FETCHED: posted = prev_posted or FETCHED
    posted = min(posted, FETCHED, prev_posted or FETCHED)   # datePosted only ever moves earlier, never later
    et = emp_type(m, jb)
    cname = c['n'].split('|')[0].strip()
    cslug = co_slug(c['n'])
    jp = {
        "@context": "https://schema.org", "@type": "JobPosting",
        "title": jb['t'], "description": desc,
        "datePosted": posted, "validThrough": VALID_THROUGH + "T23:59:59+02:00",
        "employmentType": et if len(et) > 1 else et[0],
        "hiringOrganization": {"@type": "Organization", "name": cname, **({"sameAs": c['careers']} if c.get('careers') else {})},
        "jobLocation": [{"@type": "Place", "address": postal_address(c, x)} for x in cities] if len(cities) > 1 else {"@type": "Place", "address": postal_address(c, cities[0])},
        "directApply": False,
        "identifier": {"@type": "PropertyValue", "name": cname, "value": str(m.get('id') or slug)},
        "url": url,
    }
    if fully_remote:
        jp["jobLocationType"] = "TELECOMMUTE"
        jp["applicantLocationRequirements"] = {"@type": "Country", "name": "DE"}
    sal = salary(jb.get('sal'))
    if sal: jp["baseSalary"] = sal
    L = (lambda de_, en_: de_ if de else en_)
    others = [r for r in per_co.get(c['n'], []) if r is not rec][:6]
    other_html = ''
    if others:
        other_html = f"<h2>{L('Weitere Stellen bei', 'More jobs at')} {esc(cname)}</h2>" + ''.join(
            f'<a class="row" href="/job/{r["slug"]}/"><div class="m"><div class="t">{esc(r["jb"]["t"])}</div>'
            f'<div class="d">{esc(r["jb"].get("loc") or city)}</div></div><span class="apply">{L("Ansehen", "View")}</span></a>' for r in others)
    where = loc.strip() if (loc or '').strip().lower() in ('remote', 'deutschland') else ' / '.join(cities)
    jt = short_title(jb['t'])
    co = short_co(cname)
    at = '' if co.lower() in jt.lower() else (f" bei {co}" if de else f" at {co}")   # "... beim 1. FC Köln" already names it
    title_tag = f"{jt}{at} in {where}".replace(' in Remote', ' (Remote)')
    full_title = title_tag + " | Berlin App Jobs" if len(title_tag) <= 45 else title_tag   # brand only if the whole title fits in ~63 chars
    meta_desc = job_desc(jt, co, where, de, et, remote, jb.get('sal'), desc)
    crumbs = breadcrumb([("Start" if de else "Home", SITE + "/"), (cname, f"{SITE}{'' if de else '/en'}/companies/{cslug}/" if cslug else SITE + "/"), (jb['t'], url)])
    pills = [esc(loc)] + (["Remote"] if fully_remote else [L("Remote möglich", "Remote possible")] if remote else []) + [{"FULL_TIME": L("Vollzeit", "Full-time"), "PART_TIME": L("Teilzeit", "Part-time"), "INTERN": L("Praktikum", "Internship"), "CONTRACTOR": "Freelance", "TEMPORARY": L("Befristet", "Temporary")}[et[-1]]]
    if jb.get('sal'): pills.append(esc(jb['sal'].split('•')[0].strip()))
    # Placeholder ads ("Lorem ipsum" test postings) and open applications are not job openings, so they get no
    # JobPosting markup. The page itself stays as it is.
    # A link kept although it answered 404 in two or more refreshes (DEAD, see above): no markup, note shown, careers site.
    gone = jb['u'] in DEAD
    apply_u, apply_l = (c.get('careers') or jb['u'], L('Zur Karriereseite', 'Go to the careers site')) if gone else (jb['u'], L('Jetzt beim Unternehmen bewerben', 'Apply on the company site'))
    # Some feeds store the ad URL with "&amp;" already in it; esc() would turn that into "&amp;amp;" and break the link.
    apply_u = html.unescape(apply_u)
    not_a_job = bool(re.search(r'lorem ipsum', ad_text, re.I) or NOT_A_JOB.search(jb['t'])) or gone
    body = (head(full_title, meta_desc, url, EXTRA_CSS + "\n" + jsonld([crumbs] if not_a_job else [jp, crumbs]), lang="de" if de else "en").replace('<html lang="de">', f'<html lang="{"de" if de else "en"}">')
      + f'<a class="back" href="/" id="backlink">&larr; {L("Alle Stellen", "All jobs")}</a>'
      + f'<nav class="crumb"><a href="/">{L("Start", "Home")}</a> / '
      + (f'<a href="{L("", "/en")}/companies/{cslug}/">{esc(cname)}</a>' if cslug else esc(cname)) + f' / {esc(jb["t"])}</nav>'
      + f'<h1>{esc(jb["t"])}</h1>'
      + f'<div class="meta"><b>{esc(cname)}</b>' + ''.join(f'<span class="pill">{p}</span>' for p in pills) + f'<span>{L("Veröffentlicht", "Posted")} {posted}</span></div>'
      + costrip(c, cname, cslug, L)
      + f'<div id="expired" class="expired"{"" if gone else " hidden"}>{L("Diese Anzeige ist möglicherweise nicht mehr aktuell. Prüfe die Stelle auf der Karriereseite des Unternehmens.", "This posting may no longer be open. Check the role on the company careers page.")}</div>'
      + f'<a class="cta applybtn" href="{esc(apply_u)}" target="_blank" rel="noopener nofollow">{apply_l} &#8599;</a>'
      + in_context(rec, cname, cslug, de)
      + f'<div class="jd">{desc}</div>'
      + f'<a class="cta applybtn" href="{esc(apply_u)}" target="_blank" rel="noopener nofollow" style="margin-top:16px">{apply_l} &#8599;</a>'
      + f'<p class="note">{L("Quelle: Bewerbungssystem von", "Source: hiring system of")} {esc(cname)}, {L("zuletzt geprüft am", "last checked")} {FETCHED}. {L("Du bewirbst dich direkt beim Unternehmen.", "You apply directly with the company.")}</p>'
      + other_html + similar_html(rec, de)
      + (f'<p style="margin-top:22px"><a href="{L("", "/en")}/companies/{cslug}/">{L("Alle Infos und Apps von", "All info and apps from")} {esc(cname)} &rarr;</a> &middot; ' if cslug else '<p style="margin-top:22px">')
      + f'<a href="/">{L("Alle Stellen auf dem Board", "All jobs on the board")} &rarr;</a></p>'
      + '</div>'
      + f'<div class="stick" id="stick" aria-hidden="true"><div class="in"><div class="tx"><b>{esc(jb["t"])}</b><span>{esc(cname)} &middot; {esc(loc)}</span></div>'
      + f'<a class="cta applybtn" href="{esc(apply_u)}" target="_blank" rel="noopener nofollow" tabindex="-1">{L("Bewerben", "Apply")} &#8599;</a></div></div>'
      + (FOOT if de else FOOT_EN) + EXPIRE_JS + BACK_JS + '</body></html>')
    d = os.path.join(JOB_DIR, slug); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, 'index.html'), 'w', encoding='utf-8').write(body)
    _lm = PREV_LASTMOD.get(slug)
    rec['lastmod'] = _lm if _lm and _lm <= FETCHED and PREV_SIG.get(slug) == page_sig(body) else FETCHED

json.dump(mapping, open(os.path.join(DATA,'jobpages_map.json'), 'w'), ensure_ascii=False)
sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
for rec in pages:
    sm += f'  <url><loc>{SITE}/job/{rec["slug"]}/</loc><lastmod>{rec["lastmod"]}</lastmod><changefreq>weekly</changefreq><priority>0.6</priority></url>\n'
sm += '</urlset>\n'
open(os.path.join(OUT, 'sitemap-jobs.xml'), 'w', encoding='utf-8').write(sm)
print('job pages:', len(pages), 'companies:', len(per_co), 'validThrough', VALID_THROUGH)
