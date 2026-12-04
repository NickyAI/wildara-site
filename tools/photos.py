"""Adds the photos listed in tools/photos.json (from PHOTOS/New images) to the site.

For each photo: a descriptive SEO file name, four responsive WebP sizes (-s 640, -t 960, -m 1280, -l <=2400),
and its dimensions and alt text in Site/assets/data (img-meta.json, img-alt.json) and in the copies main.js uses
(IMG_H, IMG_W, IMG_ALT). Camera metadata (EXIF, including any GPS position) is not copied into the web files.
Re-runnable; existing outputs are overwritten. Then run tools/og.py, tools/routes.py and tools/build.py.
"""
import json, os, re, sys
from PIL import Image, ImageOps

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(TOOLS, ".."))
SRC = os.path.join(ROOT, "PHOTOS", "New images")
SITE = os.path.join(ROOT, "Site")
OUT = os.path.join(SITE, "assets", "img")
SIZES = ((640, "s", 82), (960, "t", 82), (1280, "m", 82), (2400, "l", 82))

photos = {k: v for k, v in json.load(open(os.path.join(TOOLS, "photos.json"))).items() if not k.startswith("_")}
meta_p, alt_p = f"{SITE}/assets/data/img-meta.json", f"{SITE}/assets/data/img-alt.json"
meta, alts = json.load(open(meta_p)), json.load(open(alt_p))

names = [v["name"] for v in photos.values()]
if len(set(names)) != len(names):
    sys.exit("duplicate names in photos.json")
for src, v in photos.items():
    n = v["name"]
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", n):
        sys.exit(f"bad file name: {n}")
    im = ImageOps.exif_transpose(Image.open(os.path.join(SRC, src))).convert("RGB")
    w, h = im.size
    for tw, suffix, q in SIZES:
        tw = min(tw, w)
        im.resize((tw, round(h * tw / w)), Image.LANCZOS).save(f"{OUT}/{n}-{suffix}.webp", "WEBP", quality=q, method=6)
    meta[n], alts[n] = [w, h], v["alt"]
    print(f"{w}x{h}  {n}", flush=True)

json.dump(meta, open(meta_p, "w"))
json.dump(alts, open(alt_p, "w"), ensure_ascii=False, indent=1)

# keep main.js in step: height at 1280px wide (no layout shift), largest width when under 2400px, alt text
js_p = f"{SITE}/assets/js/main.js"
js = open(js_p).read()
img_h = {k: round(h * 1280 / w) for k, (w, h) in meta.items()}
img_w = {k: w for k, (w, h) in meta.items() if w < 2400}
for var, val in (("IMG_W", img_w), ("IMG_H", img_h), ("IMG_ALT", alts)):
    js, n = re.subn(rf"var {var} = \{{.*?\}};", lambda m: f"var {var} = {json.dumps(val, ensure_ascii=False, separators=(',', ':'))};", js, count=1)
    if n != 1:
        sys.exit(f"{var} not found in main.js")
open(js_p, "w").write(js)
print(f"{len(photos)} photos processed; {len(meta)} photos on the site")
