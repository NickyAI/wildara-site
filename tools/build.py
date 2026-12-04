"""Static site generator for Wildara Africa Safaris.

Expands the authoring macros in tools/src/*.html and writes a crawlable static site to Site/:

  /                         index.html
  /safaris/                 listing        /safaris/<id>/        one page per itinerary
  /destinations/            listing        /destinations/<id>/   one page per destination
  /experiences/             listing        /experiences/<id>/    one page per experience
  /journal/                 listing        /journal/<id>/        one page per article
  /story/ /contact/ /plan/ /privacy/ /terms/
  /404.html  /robots.txt  /sitemap.xml

Every page gets its own title, description, canonical URL, Open Graph/Twitter tags and JSON-LD,
and detail pages ship their main content in the HTML (JavaScript then layers the interactions on top).
Configuration lives in tools/site.json. Run:  python3 tools/build.py
"""
import glob, hashlib, html, json, os, re, shutil, sys
from datetime import date
from urllib.parse import parse_qsl, urlencode

TOOLS = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.normpath(os.path.join(TOOLS, "..", "Site"))
SRC = os.path.join(TOOLS, "src")
CFG = json.load(open(os.path.join(TOOLS, "site.json")))
BASE = CFG["site_url"].rstrip("/")
BRAND = CFG["name"]
META = json.load(open(f"{SITE}/assets/data/img-meta.json"))


def load_js_data(name):
    t = open(f"{SITE}/assets/js/{name}").read()
    return json.loads(t[t.index("=") + 1:t.rindex(";")])


SAF = json.load(open(f"{SITE}/assets/data/safaris.json"))
DEST = load_js_data("content-destinations.js")
EXP = load_js_data("content-experiences.js")
JOUR = sorted(load_js_data("content-journal.js"), key=lambda a: a["date"], reverse=True)
DEST_BY = {d["id"]: d for d in DEST}
LODGES = json.load(open(os.path.join(TOOLS, "lodges.json")))
LODGE_BY = {l["id"]: l for l in LODGES}
IMG_ALT = json.load(open(f"{SITE}/assets/data/img-alt.json"))
# accommodation areas, in the order a northern-circuit safari reaches them
REGIONS = [("arusha", "Arusha", "First and last nights, close to Kilimanjaro and Arusha airports."),
           ("tarangire", "Tarangire", "Wake up minutes from the park gate."),
           ("manyara", "Lake Manyara", "High on the Rift Valley escarpment, between Tarangire and the highlands."),
           ("karatu", "Karatu & the Crater Highlands", "Green farm country between Lake Manyara and the Ngorongoro Crater."),
           ("ngorongoro", "Ngorongoro", "On and around the crater rim, for an early descent."),
           ("serengeti", "Serengeti", "Camps on the plains, from Seronera to the Mara River and Ndutu."),
           ("zanzibar", "Zanzibar", "Stone Town and the island's northern beaches, after the safari.")]
REGION_LABEL = {k: v for k, v, _ in REGIONS}
REGION_NEAR = {"manyara": "karatu", "tarangire": "karatu", "ngorongoro": "karatu", "arusha": "karatu", "karatu": "ngorongoro", "serengeti": "ngorongoro", "zanzibar": "arusha"}

ARROW = '<svg class="btn__arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'
ARROW_SM = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'
THEME_LABEL = {"migration": "Great Migration", "zanzibar": "Bush & Beach", "culture": "Culture", "bigfive": "Big Five"}
DETAIL = {"safari": "safaris", "destination": "destinations", "experience": "experiences", "article": "journal", "lodge": "accommodation"}
PAGES = ["index", "safaris", "destinations", "experiences", "accommodation", "journal", "story", "contact", "plan", "privacy", "terms"]
WARN = []


def e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def trim(s, n=155):
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= n:
        return s
    end = s.rfind(". ", 0, n)                      # prefer ending on a whole sentence
    if end > n * 0.55:
        return s[:end + 1]
    return s[:s.rfind(" ", 0, n - 1)].rstrip(",;:") + "…"


def vhash(rel):
    return hashlib.md5(open(f"{SITE}/{rel}", "rb").read()).hexdigest()[:10]


def fit_title(*options, limit=65):
    """First candidate that fits Google's ~60-65 character display; falls back to the shortest."""
    for o in options:
        if len(o) <= limit:
            return o
    return min(options, key=len)


def money(n):
    return "${:,}".format(n)


def fmt_date(iso):
    y, m, d = map(int, iso.split("-"))
    return f"{d} {['January','February','March','April','May','June','July','August','September','October','November','December'][m-1]} {y}"


def og_image(name):
    """Absolute URL of the 1200x630 JPEG share image (falls back to the large WebP)."""
    rel = f"assets/og/{name}.jpg"
    if not os.path.exists(f"{SITE}/{rel}"):
        WARN.append(f"missing share image {rel} (run tools/og.py)")
        rel = f"assets/img/{name}-l.webp"
    return f"{BASE}/{rel}"


# ---------------------------------------------------------------- markup helpers
def srcset(name):
    lw = min(META[name][0], 2400)
    b = f"assets/img/{name}"
    return f"{b}-s.webp 640w, {b}-t.webp 960w, {b}-m.webp 1280w, {b}-l.webp {lw}w"


def preload(name):
    return (f'<link rel="preload" as="image" href="assets/img/{name}-m.webp" imagesrcset="{srcset(name)}" '
            f'imagesizes="100vw" fetchpriority="high">')


def img(name, sizes="100vw", alt="", attrs=""):
    w, h = META[name]
    lw = min(w, 2400)
    mh = round(h * 1280 / w)
    b = f"assets/img/{name}"
    return (f'<img src="{b}-m.webp" srcset="{srcset(name)}" sizes="{sizes}" alt="{e(alt)}" '
            f'width="1280" height="{mh}"{loading(attrs)} decoding="async"{(" " + attrs) if attrs else ""}>')


def loading(attrs):
    """Lazy by default; high-priority (LCP) images load eagerly. Never emit the attribute twice."""
    if "loading=" in attrs:
        return ""
    return ' loading="eager"' if "fetchpriority" in attrs else ' loading="lazy"'


def card(s, sizes="(max-width: 760px) 90vw, 440px"):
    """Same markup as WA.cardHTML in main.js."""
    price = (f'<small>From</small><b>{money(s["from"])}</b> <i>pp</i>' if s["from"]
             else '<small>Tailor-made quote</small><b class="is-quote">Price on request</b>')
    return (f'<a class="scard" href="safari.html?id={s["id"]}" data-cursor="Discover" data-id="{e(s["id"])}">' + img(s["images"][0], sizes) +
            f'<div class="scard__top"><span class="pill">{s["days"]} days</span><span class="scard__tags">'
            f'{"<span class=pill>Fly-in</span>" if s.get("flyin") else ""}<span class="pill pill--tier" data-tier="{e(s["tier"])}">{e(s["tier"])}</span></span></div>'
            f'<div class="scard__panel glass"><h3>{e(s["title"])}</h3><p class="scard__dest">{e(s["destinations"])}</p>'
            f'<div class="scard__foot"><div class="scard__price">{price}</div>'
            f'<span class="jcard__go">{ARROW_SM}</span></div></div></a>')


def order_key(s):
    return (s["days"], s["from"] or 10 ** 9)


def ccard(href, image, meta, title, text, cta="Discover", pill="", cls="", d=None):
    return (f'<a class="ccard{(" " + cls) if cls else ""}" href="{href}" data-reveal{f" style=--d:{d}" if d is not None else ""}>'
            f'<div class="ccard__img">{img(image, "(max-width: 760px) 92vw, (max-width: 1100px) 46vw, 31vw")}'
            f'{f"<span class=pill>{e(pill)}</span>" if pill else ""}</div>'
            f'<div class="ccard__body"><span class="ccard__meta">{e(meta)}</span><h3>{e(title)}</h3><p>{e(text)}</p>'
            f'<span class="link-u">{e(cta)} {ARROW_SM}</span></div></a>')


def faq_html(faqs):
    return '<div class="faq">' + "".join(
        f'<details{" open" if i == 0 else ""}><summary>{e(f["q"])}</summary><div class="faq__a"><p>{e(f["a"])}</p></div></details>'
        for i, f in enumerate(faqs)) + "</div>"


# ---------------------------------------------------------------- structured data
ORG_ID = f"{BASE}/#organization"


def ld(obj, faq=False):
    return f'<script type="application/ld+json"{" data-faq" if faq else ""}>' + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "</script>"


def ld_faq(faqs):
    return ld({"@context": "https://schema.org", "@type": "FAQPage",
               "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faqs]}, faq=True)


def ld_breadcrumb(trail):
    return ld({"@context": "https://schema.org", "@type": "BreadcrumbList",
               "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": f"{BASE}{p}"} for i, (n, p) in enumerate(trail)]})


ORG = {"@context": "https://schema.org", "@type": "TravelAgency", "@id": ORG_ID, "name": BRAND, "url": f"{BASE}/",
       "logo": f"{BASE}/assets/brand/favicon.png", "image": og_image(CFG["default_og_image"]),
       "description": "Private safaris across northern Tanzania: the Serengeti, Ngorongoro Crater, Tarangire, Lake Manyara, Lake Eyasi and Zanzibar.",
       "address": {"@type": "PostalAddress", "addressLocality": "Arusha", "addressCountry": "TZ"},
       "telephone": CFG["phone"].replace(" ", ""), "email": CFG["email"], "sameAs": [CFG["facebook"], CFG["instagram"]],
       "areaServed": {"@type": "Country", "name": "Tanzania"}}
WEBSITE = {"@context": "https://schema.org", "@type": "WebSite", "@id": f"{BASE}/#website", "name": BRAND, "url": f"{BASE}/",
           "inLanguage": "en", "publisher": {"@id": ORG_ID}}


# ---------------------------------------------------------------- page chrome
def head(p):
    css = f'assets/css/main.css?v={vhash("assets/css/main.css")}'
    robots = "noindex, follow" if p.get("noindex") else "index, follow, max-image-preview:large"
    verify = f'\n<meta name="google-site-verification" content="{e(CFG["google_site_verification"])}">' if CFG.get("google_site_verification") else ""
    canonical = "" if p.get("noindex") else f'\n<link rel="canonical" href="{BASE}{p["path"]}">'
    og = og_image(p.get("og", CFG["default_og_image"]))
    intro = '\n<meta name="wa-intro" content="1">' if p.get("intro") else ""
    return f'''<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(p["title"])}</title>
<meta name="description" content="{e(trim(p["desc"]))}">
<meta name="robots" content="{robots}">{canonical}{verify}
<meta name="wa-root" content="{p["root"]}">
<meta name="wa-nav" content="{p.get("nav", "")}">{intro}
<meta name="theme-color" content="#1C0F07">
<meta property="og:site_name" content="{BRAND}">
<meta property="og:locale" content="{CFG["locale"]}">
<meta property="og:type" content="{p.get("og_type", "website")}">
<meta property="og:title" content="{e(p.get("og_title", p["title"]))}">
<meta property="og:description" content="{e(trim(p["desc"]))}">
<meta property="og:url" content="{BASE}{p["path"]}">
<meta property="og:image" content="{og}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(p.get("og_alt", p.get("og_title", p["title"])))}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(p.get("og_title", p["title"]))}">
<meta name="twitter:description" content="{e(trim(p["desc"]))}">
<meta name="twitter:image" content="{og}">
<link rel="icon" type="image/png" href="assets/brand/favicon.png">
<link rel="apple-touch-icon" href="assets/brand/favicon.png">
<link rel="preload" href="assets/fonts/libre-baskerville-400.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="assets/fonts/manrope-variable.woff2" as="font" type="font/woff2" crossorigin>
{preload(p["hero"]) if p.get("hero") else ""}
<link rel="stylesheet" href="{css}">
<script src="assets/js/boot.js?v={vhash("assets/js/boot.js")}"></script>
''' + "\n".join(p.get("ld", []))


def nav(mode):
    light = mode.startswith("light")
    cls = "nav" + (" is-light" if light else "") + (" is-scrolled is-static" if mode == "light-static" else "")
    return f'''<header class="{cls}" id="nav" data-mode="{"light" if light else "dark"}">
  <div class="wrap">
    <div class="nav__bar">
      <a class="nav__logo" href="index.html" aria-label="Wildara Africa Safaris, home">
        <img class="logo-white" src="assets/brand/WA-logo-white.webp" alt="" width="836" height="296">
        <img class="logo-dark" src="assets/brand/WA-logo-main.webp" alt="" width="837" height="296">
        <img class="logo-icon logo-icon-amber" src="assets/brand/w-icon-1000.webp" alt="" width="1000" height="619">
        <img class="logo-icon logo-icon-light" src="assets/brand/w-icon-almond.webp" alt="" width="1000" height="619">
      </a>
      <nav class="nav__links" aria-label="Primary">
        <a href="index.html" data-nav="home">Home</a>
        <a href="safaris.html" data-nav="safaris">Safaris</a>
        <a href="destinations.html" data-nav="destinations">Destinations</a>
        <a href="experiences.html" data-nav="experiences">Experiences</a>
        <a href="story.html" data-nav="story">Our Story</a>
        <a href="journal.html" data-nav="journal">Safari Journal</a>
        <a href="contact.html" data-nav="contact">Contact</a>
        <a class="btn btn--light nav__cta" href="plan.html">Plan my safari</a>
        <button class="nav__toggle" type="button" aria-expanded="false" aria-controls="menu" aria-label="Open menu"><span></span><span></span></button>
      </nav>
    </div>
  </div>
</header>
<div class="menu" id="menu" aria-hidden="true">
  <ul class="menu__list">
    <li><a href="index.html" data-img="giraffe-pair"><small>01</small>Home</a></li>
    <li><a href="safaris.html" data-img="lion-lioness"><small>02</small>Safaris</a></li>
    <li><a href="destinations.html" data-img="cheetah-mound"><small>03</small>Destinations</a></li>
    <li><a href="experiences.html" data-img="sundowner-couple"><small>04</small>Experiences</a></li>
    <li><a href="story.html" data-img="silhouette-vehicle"><small>05</small>Our Story</a></li>
    <li><a href="journal.html" data-img="binocular-girls"><small>06</small>Safari Journal</a></li>
    <li><a href="contact.html" data-img="zebras-mist"><small>07</small>Contact</a></li>
  </ul>
  <div class="menu__visual" aria-hidden="true"></div>
  <p class="menu__foot">Wildara Africa Safaris · Arusha, Tanzania</p>
</div>'''


FOOTER = '''<footer class="footer on-dark">
  <div class="pattern-bg" aria-hidden="true"></div>
  <div class="wrap">
    <div class="footer__grid">
      <div class="footer__brand">
        <img class="footer__logo" src="assets/brand/WA-logo-white.webp" alt="Wildara Africa Safaris" width="836" height="296" loading="lazy">
        <p>Private safaris across northern Tanzania, designed around curiosity, care and the quiet thrill of discovery.</p>
        <form class="footer__news" data-newsletter aria-label="Newsletter">
          <label class="sr-only" for="news-email">Email address</label>
          <input id="news-email" type="email" placeholder="Stories from the field" required autocomplete="email">
          <button type="submit" aria-label="Subscribe"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
        </form>
      </div>
      <div>
        <h2 class="footer__h">Journeys</h2>
        <ul>
          <li><a href="safaris.html?theme=migration">The Great Migration</a></li>
          <li><a href="safaris.html?theme=bigfive">Big cats &amp; Big Five</a></li>
          <li><a href="safaris.html?theme=zanzibar">Bush &amp; beach</a></li>
          <li><a href="safaris.html?theme=culture">Culture &amp; people</a></li>
          <li><a href="safaris.html?dur=short">Short escapes</a></li>
        </ul>
      </div>
      <div>
        <h2 class="footer__h">Explore</h2>
        <ul>
          <li><a href="destinations.html">Destinations</a></li>
          <li><a href="experiences.html">Experiences</a></li>
          <li><a href="accommodation.html">Accommodation</a></li>
          <li><a href="story.html">Our Story</a></li>
          <li><a href="journal.html">Safari Journal</a></li>
          <li><a href="index.html#seasons">When to go</a></li>
        </ul>
      </div>
      <div>
        <h2 class="footer__h">Talk to us</h2>
        <ul>
          <li><a href="contact.html">Contact us</a></li>
          <li><a href="plan.html">Plan my safari</a></li>
          <li><a href="mailto:{{email}}">{{email}}</a></li>
          <li><a href="tel:{{tel}}">{{phone}}</a></li>
          <li><a href="https://wa.me/{{whatsapp}}" target="_blank" rel="noopener">WhatsApp us</a></li>
          <li><span class="footer__muted">Arusha, Tanzania</span></li>
        </ul>
        <ul class="social" aria-label="Wildara on social media">
          <li><a href="{{facebook}}" target="_blank" rel="noopener me" aria-label="Facebook (opens in a new tab)"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M13.5 21v-7.6h2.6l.4-3h-3V8.5c0-.9.3-1.5 1.5-1.5h1.6V4.3c-.3 0-1.2-.1-2.3-.1-2.3 0-3.9 1.4-3.9 4v2.2H7.8v3h2.6V21z"/></svg></a></li>
          <li><a href="{{instagram}}" target="_blank" rel="noopener me" aria-label="Instagram (opens in a new tab)"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3.5" y="3.5" width="17" height="17" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.2" cy="6.8" r=".9" fill="currentColor" stroke="none"/></svg></a></li>
        </ul>
      </div>
    </div>
    <div class="footer__big" aria-hidden="true">Wild Within</div>
    <div class="footer__bottom">
      <span>© <span data-year>2026</span> Wildara Africa Safaris. All rights reserved.</span>
      <span class="footer__legal"><a href="privacy.html">Privacy Policy</a><a href="terms.html">Terms &amp; Conditions</a></span>
    </div>
  </div>
</footer>'''

LIGHTBOX = '''<div class="lightbox" id="lightbox" role="dialog" aria-modal="true" aria-label="Image viewer">
  <button class="round-btn lightbox__close" type="button" aria-label="Close image"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
  <img alt="">
  <p class="lightbox__cap"></p>
</div>'''

CHROME = '''<div class="cursor is-hidden" aria-hidden="true"><div class="cursor__ring"><span class="cursor__label"></span></div><div class="cursor__dot"></div></div>
<div class="curtain" aria-hidden="true"><div class="curtain__panel"><img src="assets/brand/w-icon-almond.webp" alt="" width="1000" height="619"></div></div>
<div class="toast glass" role="status" aria-live="polite"></div>
<aside class="wa-dock" aria-label="WhatsApp chat"><a class="wa-float" href="https://wa.me/{{whatsapp}}?text={{wa_text}}" target="_blank" rel="noopener" aria-label="Chat with Wildara on WhatsApp (opens in a new tab)">
  <span class="wa-float__label" aria-hidden="true"><small>Questions?</small>Chat with us</span>
  <span class="wa-float__btn"><svg viewBox="0 0 32 32" aria-hidden="true"><path fill="currentColor" d="M16 3.2A12.7 12.7 0 0 0 5.1 22.4L3.3 28.8l6.6-1.7A12.7 12.7 0 1 0 16 3.2zm0 23.2a10.5 10.5 0 0 1-5.4-1.5l-.4-.2-3.9 1 1-3.8-.2-.4A10.5 10.5 0 1 1 16 26.4zm5.8-7.9c-.3-.2-1.9-.9-2.2-1-.3-.1-.5-.2-.7.2l-1 1.2c-.2.2-.4.2-.7.1a8.6 8.6 0 0 1-4.3-3.8c-.3-.5.3-.5.9-1.6.1-.2 0-.4 0-.5l-1-2.4c-.3-.6-.5-.5-.7-.5h-.6a1.2 1.2 0 0 0-.9.4 3.6 3.6 0 0 0-1.1 2.7 6.3 6.3 0 0 0 1.3 3.3c.2.2 2.2 3.4 5.4 4.8 2 .9 2.8.9 3.8.8.6-.1 1.9-.8 2.2-1.5.3-.7.3-1.4.2-1.5l-.6-.3z"/></svg></span>
</a></aside>'''


def _contacts(s):
    return (s.replace("{{email}}", CFG["email"]).replace("{{phone}}", CFG["phone"])
             .replace("{{tel}}", CFG["phone"].replace(" ", "")).replace("{{whatsapp}}", CFG["whatsapp"])
             .replace("{{facebook}}", e(CFG["facebook"])).replace("{{instagram}}", e(CFG["instagram"]))
             .replace("{{wa_text}}", "Hello%20Wildara%2C%20I%27d%20love%20to%20plan%20a%20safari."))


FOOTER, CHROME = _contacts(FOOTER), _contacts(CHROME)


def scripts(names):
    return "\n".join(f'<script src="assets/js/{n}.js?v={vhash(f"assets/js/{n}.js")}" defer></script>' for n in names.split(","))


# ---------------------------------------------------------------- expansion + URL rewriting
PAGE_RE = re.compile(r'href="(index|safaris|safari|destinations|destination|experiences|experience|accommodation|lodge|journal|article|story|contact|plan|privacy|terms)\.html(\?[^"#]*)?(#[^"]*)?"')


def clean_url(page, query, frag, root):
    q = dict(parse_qsl((query or "").lstrip("?")))
    frag = frag or ""
    if page == "index":
        return (root or "./") + frag
    section = DETAIL.get(page, page)
    path = section + "/"
    if page in DETAIL and "id" in q:
        path += q.pop("id") + "/"
    return root + path + (("?" + urlencode(q)) if q else "") + frag


def rewrite(htm, root):
    htm = PAGE_RE.sub(lambda m: f'href="{clean_url(m.group(1), m.group(2), m.group(3), root)}"', htm)
    htm = re.sub(r'(?<=["\s,])assets/', root + "assets/", htm)
    return htm


def expand(src, p):
    htm = src
    htm = re.sub(r"\[\[head:(.*?)\|(.*?)\]\]", lambda m: head(p), htm)
    htm = re.sub(r"\[\[scripts:(.*?)\]\]", lambda m: scripts(m.group(1)), htm)
    htm = htm.replace("[[arrow]]", ARROW).replace("[[footer]]", FOOTER).replace("[[lightbox]]", LIGHTBOX).replace("[[chrome]]", CHROME)
    htm = re.sub(r"\[\[nav:([\w-]+)\]\]", lambda m: nav(m.group(1)), htm)

    def im(m):
        parts = m.group(1).split("|") + ["", "", ""]
        return img(parts[0], parts[1] or "100vw", parts[2], parts[3])
    htm = re.sub(r"\[\[img:(.*?)\]\]", im, htm)
    left = re.findall(r"\[\[.*?\]\]", htm)
    if left:
        sys.exit(f"Unexpanded macros: {left}")
    if p.get("body_attrs"):
        htm = re.sub(r"<body([^>]*)>", lambda m: f"<body{m.group(1)} {p['body_attrs']}>", htm, count=1)
    for el_id, inner in p.get("fill", {}).items():
        htm, n = re.subn(r'(<(\w+)\b[^>]*\bid="' + re.escape(el_id) + r'"[^>]*>)(.*?)(</\2>)', lambda m: m.group(1) + inner + m.group(4), htm, count=1, flags=re.S)
        if not n:
            sys.exit(f"fill target #{el_id} not found")
    return rewrite(htm, p["root"])


def write(path, htm):
    out = SITE + path + ("index.html" if path.endswith("/") else "")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w").write(htm)


def src(name):
    return open(f"{SRC}/{name}.html").read()


def head_args(source):
    m = re.search(r"\[\[head:(.*?)\|(.*?)\]\]", source)
    return html.unescape(m.group(1)), html.unescape(m.group(2))


# ---------------------------------------------------------------- pages
built = []   # (path, lastmod or None)


def page(path, source, **p):
    p.setdefault("root", "../" * path.strip("/").count("/") + ("../" if path.strip("/") else ""))
    p["path"] = path
    htm = expand(source, p)
    write(path, htm)
    if not p.get("noindex"):
        # photos on the page (pre-rendered, plus any the page draws with JS, e.g. galleries) for the image sitemap
        imgs = list(dict.fromkeys(re.findall(r"assets/img/([a-z0-9-]+)-[stml]\.webp", htm) + p.get("sitemap_images", [])))
        built.append((path, p.get("lastmod"), [n for n in imgs if n in META]))


def build():
    write_lodges_data()
    # static + listing pages
    NAV = {"index": "home", "safaris": "safaris", "destinations": "destinations", "experiences": "experiences", "journal": "journal", "story": "story", "contact": "contact"}
    LABEL = {"accommodation": "Accommodation", "safaris": "Safaris", "destinations": "Destinations", "experiences": "Experiences", "journal": "Safari Journal", "story": "Our Story",
             "contact": "Contact", "plan": "Plan my safari", "privacy": "Privacy Policy", "terms": "Terms & Conditions"}
    OG = {"accommodation": "sunset-acacia", "index": "lone-acacia-herd", "safaris": "zebra-herd", "destinations": "lone-acacia-herd", "experiences": "silhouette-vehicle", "journal": "binocular-girls",
          "story": "giraffe-pair", "contact": "zebras-mist", "plan": "sundowner-couple", "privacy": "zebras-pair", "terms": "lone-tree"}
    for name in PAGES:
        source = src(name)
        title, desc = head_args(source)
        path = "/" if name == "index" else f"/{name}/"
        p = {"title": title, "desc": desc, "nav": NAV.get(name, ""), "og": OG[name], "fill": {}, "ld": []}
        m = re.search(r"\[\[img:([\w-]+)\|[^\]]*fetchpriority", source)
        if m: p["hero"] = m.group(1)
        if name == "index":
            p.update(intro=True, ld=[ld(ORG), ld(WEBSITE)])
            p["fill"]["featuredTrack"] = "".join(card(next(s for s in SAF if s["id"] == i)) for i in re.search(r'data-featured="([^"]+)"', source).group(1).split(","))
            p["fill"]["homeJournal"] = "".join(ccard(f'article.html?id={a["id"]}', a["hero"], f'{fmt_date(a["date"])} · {a["readMins"]} min read', a["title"], a["excerpt"], "Read", a["category"], d=i) for i, a in enumerate(JOUR[:3]))
        else:
            p["ld"].append(ld_breadcrumb([("Home", "/"), (LABEL[name], path)]))
        if name == "safaris":
            ordered = sorted(SAF, key=order_key)
            p["fill"]["grid"] = "".join(card(s, "(max-width: 760px) 92vw, (max-width: 1200px) 38vw, 440px") for s in ordered)
            p["fill"]["resultCount"] = f"<b>{len(SAF)}</b> journeys to explore"
            tiers = {t: sum(1 for x in SAF if x["tier"] == t) for t in ("Budget", "Mid-range", "Luxury")}
            p["fill"]["safLead"] = (f"{len(SAF)} private itineraries across northern Tanzania, from {tiers['Budget']} budget and {tiers['Mid-range']} mid-range "
                                    f"journeys to {tiers['Luxury']} luxury safaris by road or fly-in. Every one can be reshaped around your dates, your pace and what draws you to Africa.")
            p["ld"].append(ld({"@context": "https://schema.org", "@type": "ItemList", "name": "Private Tanzania safaris",
                               "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f'{BASE}/safaris/{s["id"]}/', "name": s["title"]} for i, s in enumerate(ordered)]}))
        if name == "destinations":
            p["fill"]["destGrid"] = "".join(ccard(f'destination.html?id={d["id"]}', d["hero"], d["kicker"], d["name"], d["excerpt"], f'Explore {d["short"]}', d=i % 3) for i, d in enumerate(DEST))
        if name == "experiences":
            p["fill"]["expGrid"] = "".join(ccard(f'experience.html?id={x["id"]}', x["hero"], x["kicker"], x["title"], x["excerpt"], "Discover", x["category"], d=i % 3) for i, x in enumerate(EXP))
        if name == "accommodation":
            acc_listing(p)
        if name == "journal":
            p["fill"]["jGrid"] = "".join(ccard(f'article.html?id={a["id"]}', a["hero"], f'{fmt_date(a["date"])} · {a["readMins"]} min read', a["title"], a["excerpt"], "Read", a["category"], d=i % 3) for i, a in enumerate(JOUR))
        page(path, source, **p)

    # safaris
    t = src("safari")
    for s in SAF:
        path = f'/safaris/{s["id"]}/'
        intro = "".join(f"<p>{e(x)}</p>" for x in s["intro"])
        days = "".join(
            f'<article class="tday is-in" data-day="{d["day"]}"><div class="tday__n" aria-hidden="true">{d["day"]}</div><div class="tday__body">'
            f'<small>Day {d["day"]}{(" · " + e(d["transfer"])) if d["transfer"] else ""}</small><h3>{e(d["title"])}</h3>'
            f'{("<p>" + e(d["program"]) + "</p>") if d["program"] else ""}{day_stay(s, i)}</div></article>'
            for i, d in enumerate(s["itinerary"]))
        places = [{"@type": "ListItem", "position": i + 1, "item": {"@type": "Place", "name": n}} for i, n in enumerate(dict.fromkeys(r["k"] for r in s["route"]))]
        trip = {"@context": "https://schema.org", "@type": "TouristTrip", "name": s["title"], "description": trim(" ".join(s["intro"]), 300),
                "url": f"{BASE}{path}", "image": og_image(s["images"][0]), "provider": {"@id": ORG_ID},
                "itinerary": {"@type": "ItemList", "numberOfItems": len(s["itinerary"]),
                              "itemListElement": [{"@type": "ListItem", "position": d["day"], "name": f'Day {d["day"]}: {d["title"]}'} for d in s["itinerary"]]},
                }
        if s["prices"]:
            trip["offers"] = {"@type": "Offer", "price": s["from"], "priceCurrency": "USD", "url": f"{BASE}{path}",
                              "description": f'From price per person for a private group of {max(g for g, _ in s["prices"])}'}
        priced = bool(s["prices"])
        style = s["tier"] + " · " + ("Fly-in" if s.get("flyin") else "Private")
        page(path, t, nav="safaris", og=s["images"][0], hero=s["images"][0], og_alt=s["title"], sitemap_images=s["gallery"],
             title=fit_title(f'{s["title"]} · {s["days"]}-Day Private Safari | {BRAND}', f'{s["title"]} · {s["days"]}-Day Safari | Wildara', f'{s["days"]}-Day {s["title"]} | Wildara', f'{s["days"]}-Day {s["title"]}', s["title"]),
             desc=trim(f'{s["title"]}: a {s["days"]}-day {s["tier"].lower()} {"fly-in" if s.get("flyin") else "private"} safari, '
                       + (f'from {money(s["from"])} per person.' if priced else 'priced on request.')
                       + f' Through {s["destinations"]}, with day-by-day itinerary, lodges and route map.'),
             body_attrs=f'data-id="{e(s["id"])}"' + ("" if priced else " data-quote"),
             ld=[ld_breadcrumb([("Home", "/"), ("Safaris", "/safaris/"), (s["title"], path)]), ld(trip), ld_faq(s["faqs"])],
             fill={"s-title": e(s["title"]), "sCrumb": f'{s["days"]} days', "sHeroBg": img(s["images"][0], "100vw", "", 'fetchpriority="high"'),
                   "sFacts": "".join(f'<div class="fact"><small>{k}</small><b>{e(v)}</b></div>' for k, v in [("Duration", f'{s["days"]} days'), ("Destinations", s["destinations"]), ("Style", style), ("From", money(s["from"]) + " pp") if priced else ("Price", "On request")]),
                   "overview": f'<span class="eyebrow">Overview</span><p class="tagline" style="margin-top:1.2rem">{e(s["tagline"])}</p>{intro}',
                   "sAcc": acc_table(s),
                   "sFaq": faq_html(s["faqs"]), "bTitle": e(s["title"]), "bStyle": e(style),
                   **({"subPriceWrap": f'From <b id="subPrice">{money(s["from"])}</b> pp', "bPrice": money(two_price(s)),
                       "bTotal": money(two_price(s) * max(2, min(g for g, _ in s["prices"])))} if priced else
                      {"subPriceWrap": "Price on <b>request</b>", "priceTitle": "Priced <em>on request.</em>", "bCta": f"Request a quote {ARROW}",
                       "priceLead": "This premium safari is priced on request. The cost depends on your travel dates, lodge availability"
                                    + (", domestic flights" if s.get("flyin") else "") + " and the size of your group, so we send a tailored quote, "
                                    "usually within one working day. A 30% deposit secures your dates; see our <a href=\"terms.html\" style=\"text-decoration:underline\">terms</a>.",
                       "priceCta": f"Request a quote {ARROW}"})})
        # timeline days are appended after the line element
        tl = SITE + path + "index.html"
        h = open(tl).read().replace('<div class="timeline__line"><span></span></div></div>', '<div class="timeline__line"><span></span></div>' + rewrite(days, "../../") + '</div>', 1)
        open(tl, "w").write(h)

    # destinations
    t = src("destination")
    for d in DEST:
        path = f'/destinations/{d["id"]}/'
        place = {"@context": "https://schema.org", "@type": "TouristDestination", "name": d["name"], "description": d["excerpt"],
                 "url": f"{BASE}{path}", "image": og_image(d["hero"]), "containedInPlace": {"@type": "Country", "name": "Tanzania"}}
        page(path, t, nav="destinations", og=d["hero"], hero=d["hero"], og_alt=d["name"], sitemap_images=d["images"],
             title=fit_title(f'{d["name"]} Safari Guide | {BRAND}', f'{d["name"]} Safari Guide | Wildara', f'{d["name"]} | Wildara'), desc=trim(f'{d["tagline"]} {d["excerpt"]}'),
             body_attrs=f'data-id="{d["id"]}"',
             ld=[ld_breadcrumb([("Home", "/"), ("Destinations", "/destinations/"), (d["name"], path)]), ld(place), ld_faq(d["faqs"])],
             fill={"hBg": img(d["hero"], "100vw", "", 'fetchpriority="high"'), "hTitle": e(d["name"]), "hLead": e(d["tagline"]), "hKicker": e(f'{d["kicker"]} · {d["region"]}'), "hCrumb": e(d["short"]),
                   "dIntro": "".join(f'<p{" class=first" if i == 0 else ""}>{e(x)}</p>' for i, x in enumerate(d["intro"])),
                   "dFaq": faq_html(d["faqs"])})

    # experiences
    t = src("experience")
    for x in EXP:
        path = f'/experiences/{x["id"]}/'
        page(path, t, nav="experiences", og=x["hero"], hero=x["hero"], og_alt=x["title"], sitemap_images=x["images"],
             title=fit_title(f'{x["title"]} in Tanzania | {BRAND}', f'{x["title"]} in Tanzania | Wildara', f'{x["title"]} | Wildara'), desc=trim(f'{x["tagline"]} {x["excerpt"]}'),
             body_attrs=f'data-id="{x["id"]}"',
             ld=[ld_breadcrumb([("Home", "/"), ("Experiences", "/experiences/"), (x["title"], path)]), ld_faq(x["faqs"])],
             fill={"hBg": img(x["hero"], "100vw", "", 'fetchpriority="high"'), "hTitle": e(x["title"]), "hLead": e(x["tagline"]), "hKicker": e(f'{x["category"]} · {x["kicker"]}'), "hCrumb": e(x["title"]),
                   "eIntro": "".join(f'<p{" class=first" if i == 0 else ""}>{e(y)}</p>' for i, y in enumerate(x["intro"])),
                   "eMoments": "".join(f'<div class="moment"><h3>{e(m["title"])}</h3><p>{e(m["text"])}</p></div>' for m in x["moments"]),
                   "eFaq": faq_html(x["faqs"])})

    # accommodation
    t = src("lodge")
    for l in LODGES:
        lodge_page(t, l)

    # journal articles
    t = src("article")
    for a in JOUR:
        path = f'/journal/{a["id"]}/'
        def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
        body = f'<p class="intro">{e(a["intro"])}</p>'
        for s in a["sections"]:
            body += f'<h2 id="{slug(s["h"])}">{e(s["h"])}</h2>' + "".join(
                f"<p>{e(b)}</p>" if isinstance(b, str) else "<ul>" + "".join(f"<li>{e(li)}</li>" for li in b["list"]) + "</ul>" for b in s["body"])
        body += '<h2 id="faqs">Frequently asked questions</h2>' + faq_html(a["faqs"])
        art = {"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "description": a["excerpt"], "image": og_image(a["hero"]),
               "datePublished": a["date"], "dateModified": a["date"], "author": {"@type": "Organization", "name": BRAND, "url": f"{BASE}/"},
               "publisher": {"@id": ORG_ID}, "mainEntityOfPage": f"{BASE}{path}", "articleSection": a["category"], "inLanguage": "en"}
        page(path, t, nav="journal", og=a["hero"], hero=a["hero"], og_alt=a["title"], og_type="article", lastmod=a["date"],
             title=fit_title(f'{a["title"]} | Wildara Safari Journal', f'{a["title"]} | Wildara', a["title"]), desc=trim(a["excerpt"]),
             body_attrs=f'data-id="{a["id"]}"',
             ld=[ld_breadcrumb([("Home", "/"), ("Safari Journal", "/journal/"), (a["title"], path)]), ld(org_ref(art)), ld_faq(a["faqs"])],
             fill={"hBg": img(a["hero"], "100vw", "", 'fetchpriority="high"'), "hTitle": e(a["title"]), "hKicker": e(a["category"]), "hCrumb": e(a["category"]),
                   "hMeta": f'<span>{e(a["author"])}</span><span>{fmt_date(a["date"])}</span><span>{a["readMins"]} min read</span>',
                   "aToc": "<small>In this guide</small>" + "".join(f'<a href="#{slug(s["h"])}">{e(s["h"])}</a>' for s in a["sections"]) + '<a href="#faqs">FAQs</a>',
                   "aBody": body})

    # 404 (served for any depth, so it uses root-absolute paths)
    page("/404.html", src("404"), root="/", title=f"Page not found | {BRAND}", desc="This page could not be found.", noindex=True,
         og=CFG["default_og_image"])
    built.pop() if built and built[-1][0] == "/404.html" else None


# ---------------------------------------------------------------- accommodation
BASIS = {"Full Board": ("full board", "breakfast, lunch and dinner"), "Half Board": ("half board", "breakfast and dinner")}


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def join_and(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def lodge_usage(lid):
    """[(safari, nights here, [meal bases])] for every itinerary that stays at this lodge, shortest first."""
    out = []
    for s in sorted(SAF, key=order_key):
        rows = [a for a in s["accommodation"] if a.get("lodge") == lid]
        if rows:
            nights = sum(int(a["nights"]) for a in rows if str(a["nights"]).strip().isdigit())
            out.append((s, nights, sorted({a["basis"].strip().title() for a in rows})))
    return out


def nights_range(use):
    ns = sorted({n for _, n, _ in use if n})
    if not ns:
        return ""
    return plural(ns[0], "night") if len(ns) == 1 else f"{ns[0]} to {ns[-1]} nights"


def basis_label(use):
    bs = sorted({b for _, _, x in use for b in x})
    return " or ".join(BASIS.get(b, (b.lower(),))[0] for b in bs).capitalize()


def slider_html(images, caption):
    """Same markup as WA.sliderHTML in main.js (initialised there with WA.initSlider)."""
    n = len(images)
    slides = "".join(f'<figure class="slide" tabindex="0" data-cursor="View" data-full="assets/img/{im}-l.webp">'
                     + img(im, "(max-width: 760px) 82vw, 460px", IMG_ALT.get(im, caption)) + "</figure>" for im in images)
    return ('<div class="slider"><div class="slider__track">' + slides + '</div><div class="slider__bar">'
            f'<span class="slider__count"><span data-cur>01</span> / {n:02d}</span><div class="slider__btns">'
            '<button class="round-btn dark" type="button" data-prev aria-label="Previous photo"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></button>'
            '<button class="round-btn dark" type="button" data-next aria-label="Next photo"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button></div></div></div>')


def lodge_card(l, d=None):
    n = len(lodge_usage(l["id"]))
    return ccard(f'lodge.html?id={l["id"]}', l["hero"], f'{l["type"]} · {REGION_LABEL[l["region"]]}', l["name"], l["summary"],
                 "View this stay", plural(n, "itinerary", "itineraries"), d=d)


def acc_table(s):
    """Itinerary lodge table, pre-rendered with links to each stay's page."""
    rows = "".join(f'<tr><td><a class="acc-link" href="lodge.html?id={a["lodge"]}">{e(a["name"])}</a></td><td>{e(a["loc"])}</td>'
                   f'<td>{e(a["nights"])}</td><td>{e(a["basis"])}</td></tr>' for a in s["accommodation"])
    return ('<thead><tr><th scope="col">Accommodation</th><th scope="col">Location</th><th scope="col">Nights</th><th scope="col">Meal basis</th></tr></thead>'
            f"<tbody>{rows}</tbody>")


ACC_FAQS = [
    {"q": "Which lodges and camps do Wildara safaris use?",
     "a": f"Our itineraries use {len(LODGES)} places to stay across northern Tanzania and Zanzibar: hotels and lodges in Arusha and Karatu, tented camps near Tarangire, on the Ngorongoro crater rim and across the Serengeti, and hotels in Stone Town and on Zanzibar's northern beaches. Each itinerary page lists exactly where you sleep each night."},
    {"q": "What is the difference between full board and half board?",
     "a": "Full board includes breakfast, lunch and dinner, and half board includes breakfast and dinner. Camps and lodges in and around the parks are booked on full board, often with a picnic lunch on game drive days. Hotels in Arusha and on Zanzibar are usually booked on half board."},
    {"q": "Can we upgrade or choose a different lodge?",
     "a": "Yes. Every itinerary is a starting point. If you would like a more exclusive camp, a family tent or a particular lodge, tell us when you enquire and we will build it into your proposal, subject to availability, and adjust the price to match."},
    {"q": "What are the tented camps like?",
     "a": "Most of the tented camps on our itineraries have private en-suite bathrooms and proper beds, and each camp's page lists its facilities. Sleeping under canvas, with the sounds of the bush around you at night, is one of the most memorable parts of a safari."},
    {"q": "Is there Wi-Fi at the lodges?",
     "a": "Several of the places we use offer Wi-Fi, and each stay's page notes it where the property does. In the remote parks, expect connections to be slower and less reliable than at home."},
]


def acc_listing(p):
    ordered = [l for k, _, _ in REGIONS for l in LODGES if l["region"] == k]
    p["fill"]["accTabs"] = "".join(f'<a class="chip" href="#area-{k}">{e(v)}</a>' for k, v, _ in REGIONS)
    groups = ""
    for k, label, line in REGIONS:
        ls = [l for l in LODGES if l["region"] == k]
        groups += (f'<div class="acc-group" id="area-{k}"><div class="acc-group__head"><h3 class="h3">{e(label)}</h3><p>{e(line)}</p>'
                   f'<span class="acc-group__n">{plural(len(ls), "stay")}</span></div><div class="cgrid">{"".join(lodge_card(l, i % 3) for i, l in enumerate(ls))}</div></div>')
    p["fill"]["accGroups"] = groups
    p["fill"]["accLead"] = (f"The {len(LODGES)} lodges, tented camps and hotels on our itineraries, from the Serengeti plains and the crater rim "
                            "to Arusha and the Zanzibar coast.")
    p["fill"]["accFaq"] = faq_html(ACC_FAQS)
    p["ld"] += [ld({"@context": "https://schema.org", "@type": "ItemList", "name": "Safari accommodation on Wildara Africa Safaris itineraries",
                    "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": f'{BASE}/accommodation/{l["id"]}/', "name": l["name"]}
                                        for i, l in enumerate(ordered)]}),
                ld_faq(ACC_FAQS)]


def lodge_faqs(l, use, dests):
    name, n = l["name"], len(use)
    first = re.match(r"(.+?[.!?])(\s|$)", l["body"][0]).group(1)
    near = join_and([d["short"] for d in dests]) if dests else ""
    titles = [f'{s["days"]}-day {s["title"]}' for s, _, _ in use]
    if n == 1:
        which = f"{name} is part of our {titles[0]} itinerary."
    elif n <= 3:
        which = f"{name} is part of {n} of our itineraries: the {join_and(titles)}."
    else:
        which = f"{name} is part of {n} of our itineraries, including the {join_and(titles[:3])}."
    fb = sum(1 for _, _, b in use if "Full Board" in b)
    hb = sum(1 for _, _, b in use if "Half Board" in b)
    if fb and hb:
        meal = (f"On our itineraries, {name} is booked on a full board basis (breakfast, lunch and dinner) on {plural(fb, 'itinerary', 'itineraries')} "
                f"and on half board (breakfast and dinner) on {plural(hb, 'itinerary', 'itineraries')}.")
    elif fb:
        meal = f"On our itineraries, {name} is booked on a full board basis, which includes breakfast, lunch and dinner. On game drive days, lunch is often a picnic in the park."
    else:
        meal = f"On our itineraries, {name} is booked on a half board basis, which includes breakfast and dinner, leaving lunch free."
    nr = nights_range(use)
    faqs = [
        {"q": f"Where is {name}?", "a": first + (f" It is a convenient base for {near}." if near else "")},
        {"q": f"Which Wildara safaris stay at {name}?", "a": which + " Every night of each journey is listed on its itinerary page."},
        {"q": f"What meals are included at {name}?", "a": meal},
        {"q": f"How many nights do our itineraries spend at {name}?",
         "a": f"Our itineraries spend {nr} here, depending on the route. We can add extra nights if you would like more time in the area."},
    ]
    if l.get("season"):
        faqs.append({"q": f"When is {name} open?", "a": f"{name} is a seasonal camp, open from {l['season']}. Outside those months we plan the route around other camps."})
    faqs.append({"q": f"Can we stay at {name} on a tailor-made safari?",
                 "a": f"Yes. Tell us when you enquire and we will check availability and build {name} into your proposal, or suggest a similar alternative if it is full. "
                      "We can also upgrade any night to a more exclusive camp."})
    return faqs


def lodge_page(t, l):
    path = f'/accommodation/{l["id"]}/'
    use = lodge_usage(l["id"])
    if not use:
        WARN.append(f'{l["name"]} is not used on any itinerary')
    n, region = len(use), REGION_LABEL[l["region"]]
    dests = [DEST_BY[d] for d in l["dests"] if d in DEST_BY]
    facts = [("Type", l["type"] + (f' · {l["category"]}' if l.get("category") else "")), ("Location", l["area"])]
    if l.get("season"):
        facts.append(("Open", l["season"]))
    facts += [("Meal basis", basis_label(use)), ("Typical stay", nights_range(use)), ("On our safaris", plural(n, "itinerary", "itineraries"))]
    plan = "".join(f'<li><a href="safari.html?id={s["id"]}">{e(s["title"])}</a><span>{s["days"]} days · {plural(nts, "night")} here · {e(" or ".join(BASIS.get(b, (b,))[0] for b in bs))}</span></li>'
                   for s, nts, bs in use)
    more = [x for x in LODGES if x["region"] == l["region"] and x["id"] != l["id"]]
    if len(more) < 3:
        more += [x for x in LODGES if x["region"] == REGION_NEAR.get(l["region"]) and x not in more]
    faqs = lodge_faqs(l, use, dests)
    credit = "Photography from Zanzibar" if l["region"] == "zanzibar" else "Photography from our safaris in northern Tanzania"
    page(path, t, nav="", og=l["hero"], hero=l["hero"], og_alt=l["name"],
         title=fit_title(f'{l["name"]} · {region} Safari Accommodation | Wildara', f'{l["name"]}, {region} | Wildara Africa Safaris',
                         f'{l["name"]}, {region} | Wildara', f'{l["name"]} | Wildara'),
         desc=trim(f'{l["name"]}: {l["summary"]} Facilities, meal basis and the {plural(n, "Wildara safari")} that stay here.'),
         body_attrs=f'data-id="{e(l["id"])}"',
         ld=[ld_breadcrumb([("Home", "/"), ("Accommodation", "/accommodation/"), (l["name"], path)]), ld_faq(faqs)],
         fill={"hBg": img(l["hero"], "100vw", "", 'fetchpriority="high"'), "hTitle": e(l["name"]), "hCrumb": e(l["name"]),
               "hKicker": e(f'{l["type"]} · {region}'), "hLead": e(l["summary"]), "hCredit": credit,
               "lIntro": "".join(f'<p{" class=first" if i == 0 else ""}>{e(x)}</p>' for i, x in enumerate(l["body"])),
               "lGallery": slider_html([l["hero"]] + l["images"], l["name"]), "lGalleryNote": credit + ".",
               "lFacts": "".join(f'<div><small>{k}</small><b>{e(v)}</b></div>' for k, v in facts if v),
               "lFeatures": "".join(f"<li>{e(x)}</li>" for x in l["features"]),
               "lPlanTitle": f'On {plural(n, "itinerary", "itineraries")}', "lPlan": plan,
               "safCount": f'{plural(n, "journey")} {"stays" if n == 1 else "stay"} at {e(l["name"])}',
               "lTrack": "".join(card(s) for s, _, _ in use),
               "lDest": "".join(ccard(f'destination.html?id={d["id"]}', d["hero"], d["kicker"], d["name"], d["excerpt"], f'Explore {d["short"]}', d=i % 3)
                                for i, d in enumerate(dests[:3])),
               "lFaq": faq_html(faqs),
               "lMore": "".join(lodge_card(x, i) for i, x in enumerate(more[:3]))})


STAY_ICON = {
    "camp": '<path d="M3 20 12 5l9 15z"/><path d="M12 5v15M9.5 20 12 15l2.5 5"/><path d="M2 20h20"/>',
    "lodge": '<path d="M3 11 12 4l9 7"/><path d="M5 10v10h14V10"/><path d="M10 20v-5h4v5"/>',
    "hotel": '<rect x="5" y="3" width="14" height="18" rx="1"/><path d="M9 7h2M13 7h2M9 11h2M13 11h2M9 15h2M13 15h2"/><path d="M11 21v-3h2v3"/>',
    "beach": '<path d="M12 20V10"/><path d="M12 10c-1-3-4-4-7-3 2 0 4 1 5 3"/><path d="M12 10c1-3 4-4 7-3-2 0-4 1-5 3"/><path d="M12 10c0-3 1-5 3-6"/><path d="M3 20c2-1.5 4-1.5 6 0s4 1.5 6 0 4-1.5 6 0"/>',
}


def stay_icon(l):
    t = (l["type"] if l else "").lower()
    if "camp" in t or "tented" in t or not l:
        k = "camp" if l else "lodge"
    elif l["region"] == "zanzibar" and "stone" not in l["area"].lower():
        k = "beach"
    elif "hotel" in t or "resort" in t:
        k = "hotel"
    else:
        k = "lodge"
    return f'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{STAY_ICON[k]}</svg>'


def day_stay(s, i):
    """'Tonight' card for a day in the itinerary timeline (pre-rendered; safari.js keeps it)."""
    days = s["itinerary"]
    d = days[i]
    if not d.get("stay"):
        return ""
    key = lambda x: x.get("lodge") or x.get("stay")
    start = i
    while start > 0 and key(days[start - 1]) == key(d):
        start -= 1
    end = i
    while end + 1 < len(days) and key(days[end + 1]) == key(d):
        end += 1
    run = end - start + 1
    label = "Tonight" + (f" · night {i - start + 1} of {run}" if run > 1 else "")
    l = LODGE_BY.get(d.get("lodge"))
    if not l:
        return (f'<div class="tstay tstay--plain"><span class="tstay__ico">{stay_icon(None)}</span>'
                f'<span class="tstay__txt"><small>{label}</small><b>{e(d["stay"])}</b></span></div>')
    bases = sorted({a["basis"].strip().title() for a in s["accommodation"] if a.get("lodge") == l["id"]})
    meta = [l["type"], REGION_LABEL[l["region"]]] + [BASIS.get(b, (b,))[0].capitalize() for b in bases[:1]]
    thumb = (f'<span class="tstay__thumb">{img(l["photo"], "120px", "")}</span>' if l.get("photo")
             else f'<span class="tstay__ico">{stay_icon(l)}</span>')
    return (f'<a class="tstay" href="lodge.html?id={l["id"]}">{thumb}'
            f'<span class="tstay__txt"><small>{label}</small><b>{e(l["name"])}</b><span class="tstay__meta">{e(" · ".join(meta))}</span></span>'
            f'<span class="tstay__go">View stay {ARROW_SM}</span></a>')


def write_lodges_data():
    """Small id → name list for the planner's ?stay= pre-fill."""
    data = [{"id": l["id"], "name": l["name"]} for l in LODGES]
    open(f"{SITE}/assets/js/lodges-data.js", "w").write("window.WILDARA_LODGES=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";")


def two_price(s):
    pr = sorted(s["prices"]); n = min(max(2, pr[0][0]), pr[-1][0])
    return next(p for g, p in pr if g == n)


def org_ref(obj):
    return obj


def write_seo_files():
    """sitemap.xml with an image entry (largest size) for every photo each page shows."""
    def entry(p, lm, imgs):
        pics = "".join(f"<image:image><image:loc>{BASE}/assets/img/{n}-l.webp</image:loc></image:image>" for n in imgs)
        return f"  <url><loc>{BASE}{p}</loc>{f'<lastmod>{lm}</lastmod>' if lm else ''}{pics}</url>\n"
    urls = "".join(entry(*b) for b in built)
    open(f"{SITE}/sitemap.xml", "w").write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                                          f'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n{urls}</urlset>\n')
    open(f"{SITE}/robots.txt", "w").write(f"User-agent: *\nAllow: /\n\nSitemap: {BASE}/sitemap.xml\n")


def clean_legacy():
    """Remove pre-clean-URL flat pages (e.g. safaris.html) so they can't be served as duplicates."""
    for name in PAGES[1:] + list(DETAIL):
        f = f"{SITE}/{name}.html"
        if os.path.exists(f):
            os.remove(f)
            print("removed legacy", os.path.relpath(f, SITE))


if __name__ == "__main__":
    clean_legacy()
    build()
    write_seo_files()
    shutil.copyfile(os.path.join(TOOLS, "htaccess"), f"{SITE}/.htaccess")
    print(f"built {len(built)} indexable pages + 404 · sitemap.xml · robots.txt · .htaccess  (site: {BASE})")
    for w in sorted(set(WARN)):
        print("WARNING:", w)
