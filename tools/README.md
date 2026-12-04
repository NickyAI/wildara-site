# Wildara site tooling

`Site/` is plain static HTML/CSS/JS. These Python scripts generate and test it. Install the optional dependencies with `pip install -r tools/requirements.txt`.

## Build pipeline

| Step | Script | When to run | Needs |
|---|---|---|---|
| 1 | `proc.py` | new/changed photos in `../Media`: WebP in 4 sizes (`-s` 640, `-t` 960, `-m` 1280, `-l` ≤2400) | Pillow |
| 1b | `photos.py` | new photos in `PHOTOS/New images`: list each in `photos.json` with a descriptive SEO file name (lowercase, hyphens), alt text describing only what is visible, and the places/themes it suits (`"hero": false` keeps it out of itinerary heroes). Writes the 4 WebP sizes and updates `img-meta.json`, `img-alt.json` and the copies in `main.js` | Pillow |
| 2 | `og.py` | after `proc.py`: 1200×630 JPEG share images in `Site/assets/og/` | Pillow |
| 3 | `parse.py` → `polish.py` → `routes.py` | itinerary `.docx` changes: data, photos, map routes and FAQs → `safaris.json` + `safaris-data.js`. `routes.py` also gives every lodge its canonical name and page id from `lodges.json`, and stops with an error if an itinerary uses a lodge that isn't listed there | python-docx |
| 3b | `packages.py` → `routes.py` | premium package `.docx` changes in `New packages/` (road-based and fly-in): merged into `safaris.json` as the Luxury tier, leaving the 29 original itineraries untouched. The documents have no prices, so these show "Price on request" | python-docx |
| 4 | `build.py` | **any template, content or config change**: writes every page, `sitemap.xml`, `robots.txt`, `.htaccess` | stdlib only |

`build.py` reads `site.json` (production URL, contact details, Search Console token, default share image), `lodges.json` (accommodation pages), `htaccess` (server rules) and the templates in `src/`. Edit those, not the generated files in `Site/` (except `Site/assets/` CSS/JS/data, which are source files).

## Local preview

```sh
python3 tools/serve.py 8080
```

Mirrors Hostinger: directory index, `/dir` → `/dir/`, real 404 page, no directory listings, hidden files refused, gzip, and the exact security headers from `.htaccess`.

## Tests (start `serve.py` first)

| Command | Checks |
|---|---|
| `python3 tools/tests/smoke.py` | every sitemap URL in Chrome (desktop + mobile): status, JS/CSP errors, failed requests, one H1, canonical, og:image, duplicates, overflow |
| `python3 tools/tests/links.py` | every internal link/asset/srcset resolves; orphan pages |
| `python3 tools/tests/seo.py` | sitemap, robots, metadata lengths/duplicates, JSON-LD required fields (no server needed) |
| `python3 tools/tests/a11y.py` | axe-core WCAG 2.1 A/AA on every page type |
| `python3 tools/tests/responsive.py` | 13 widths (320–2560) × 15 page types, horizontal overflow |
| `python3 tools/tests/browsers.py` | Chrome, WebKit, Firefox (`playwright install webkit firefox` once) |
| `python3 tools/tests/interactions.py` | planner, contact, filters, booking stepper, menu, lightbox |
| `python3 tools/tests/perf.py` | lab LCP/CLS/TBT on simulated mobile 4G |

All exit non-zero on failure, so they can run in CI.

## Accommodation (`lodges.json`)

One entry per lodge, camp or hotel used on an itinerary. `match` is a case-insensitive pattern that recognises the name as written in the itinerary documents; `region` groups it on `/accommodation/`; `dests` lists the destination pages it is a base for; `hero` and `images` are photo names from `Site/assets/img/`. Description, features and category come from the lodge paragraphs in the itinerary documents. Which itineraries use each stay, nights and meal basis are calculated from `safaris.json` at build time.

To add a lodge: add an entry, run `python3 tools/routes.py`, then `python3 tools/build.py`. To use real lodge photos, add them with `proc.py` and list them in `images`/`hero`.

## Photos and image SEO

- File names describe the subject (`leopard-resting-acacia-branch-tanzania-m.webp`); alt text describes what is visible and never claims a place that can't be verified.
- Every image has `width`/`height` (no layout shift), a 640/960/1280/2400 `srcset` with `sizes`, lazy loading below the fold, and `fetchpriority="high"` plus a preload for each page's hero.
- `routes.py` picks each itinerary's hero (landscape, least-used first) and its 8-photo gallery from the photos tagged for its route and themes, so heroes stay varied.
- `sitemap.xml` lists every photo each page shows (including JS galleries) as `<image:image>` entries, so Google Images can find them.
- Camera metadata (EXIF, GPS) is never copied into the web files.
