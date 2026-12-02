"""Imports the premium packages in "New packages/" into Site/assets/data/safaris.json.

The original 29 itineraries (from Itineraries/, via parse.py + polish.py) are left exactly as they are;
entries this script created before are replaced, so it can be re-run whenever a package document changes.
Run tools/routes.py afterwards (routes, galleries, FAQs, lodge links), then tools/build.py.

The package documents contain no prices, so these itineraries have "prices": [] and "from": null and
the site shows "Price on request" for them.
"""
import glob, json, os, re, sys
import docx

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "New packages")
P_JSON = os.path.join(ROOT, "Site/assets/data/safaris.json")

SMALL = {"and", "of", "the", "via", "in", "at", "to", "&"}
FIX = {"np": "NP", "fly-in": "Fly-in", "fly-out": "Fly-out"}


def title_case(s):
    out = []
    for i, w in enumerate(s.lower().split()):
        core = w.strip(",")
        if core in FIX:
            t = FIX[core]
        elif i and core in SMALL:
            t = core
        else:
            t = "-".join(p[:1].upper() + p[1:] for p in core.split("-"))
        out.append(t + ("," if w.endswith(",") else ""))
    return " ".join(out)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def section(P, start, stops):
    try:
        a = next(i for i, p in enumerate(P) if p.upper().startswith(start))
    except StopIteration:
        return []
    out = []
    for p in P[a + 1:]:
        if any(p.upper().startswith(s) for s in stops):
            break
        out.append(p.lstrip("•·- ").strip())
    return [x for x in out if x]


def parse(f, collection):
    d = docx.Document(f)
    P = [p.text.strip() for p in d.paragraphs if p.text.strip()]
    head = next(p for p in P[:4] if re.match(r"\d+\s+DAYS?\b", p, re.I))
    days = int(re.match(r"(\d+)", head).group(1))
    t = re.sub(r"^\d+\s+DAYS?\s+", "", head, flags=re.I)
    t = re.sub(r"\s+PREMIUM SAFARI$", "", t, flags=re.I)                 # every package is premium: shown as the Luxury tier
    t = re.sub(r"^FLY-IN AND FLY-OUT\b", "FLY-IN & FLY-OUT", t, flags=re.I)
    title = title_case(t)
    title = re.sub(r"\bSerengeti Central\b", "Central Serengeti", title)

    i0 = next(i for i, p in enumerate(P) if p.upper() == "INTRODUCTION")
    i1 = next(i for i, p in enumerate(P) if p.upper().startswith("SAFARI HIGHLIGHT"))
    intro = P[i0 + 1:i1]
    hl = {}
    for p in P[i1 + 1:i1 + 8]:
        if ":" in p:
            k, v = p.split(":", 1)
            hl[k.strip().lower()] = v.strip().rstrip(".")

    itin, cur = [], None
    for p in P:
        m = re.match(r"Day\s*(\d+)\s*:\s*(.+)", p)
        if m:
            cur = {"day": int(m.group(1)), "title": re.sub(r"\(.*?\)", "", m.group(2)).strip(" \t-–"), "transfer": "", "program": "", "stay": ""}
            itin.append(cur)
            continue
        if not cur:
            continue
        if p.upper().startswith("INCLUDED IN"):
            cur = None
            continue
        if p.startswith("Transfer") and not cur["transfer"]:
            label, _, rest = p[len("Transfer"):].partition(":")
            label, rest = label.strip(), rest.strip()
            cur["transfer"] = f"{label} · {rest}" if label and rest else (rest or label)
        elif p.startswith("Program:") and not cur["program"]:
            cur["program"] = p[8:].strip()
        elif re.match(r"(Accommodation|Overnight)\s*:", p) and not cur["stay"]:
            cur["stay"] = p.split(":", 1)[1].strip()

    acc = []
    for tb in d.tables:
        rows = [[c.text.strip() for c in r.cells] for r in tb.rows]
        if rows and rows[0][0].lower().startswith("accommodation"):
            acc = [{"name": r[0], "loc": r[1], "nights": r[2], "basis": r[3]} for r in rows[1:] if r[0]]

    tl = (title + " " + os.path.basename(f)).lower()
    themes = []
    if re.search(r"migration|calving|mara|ndutu", tl):
        themes.append("migration")
    if "walking" in tl:
        themes.append("walking")
    flyin = collection == "flyin"
    return {
        "id": f"{days}-days-{slug(title)}", "days": days, "title": title,
        "tagline": intro[0] if intro else "", "intro": intro[1:],
        "destinations": hl.get("destinations", "").replace("crater", "Crater"),
        "category": hl.get("safari category", "Private Premium Safari"),
        "transport": hl.get("transport", hl.get("transport type", "")),
        "tier": "Luxury", "flyin": flyin, "collection": collection, "themes": themes,
        "itinerary": itin, "accommodation": acc, "prices": [], "from": None,
        "included": section(P, "INCLUDED IN", ["EXCLUDED"]),
        "excluded": section(P, "EXCLUDED FROM", ["OPTIONAL", "TERMS"]),
    }


# photos from Site/assets/img, chosen by what the journey is about (same pools as polish.py)
POOLS = {
    "migration": ["migration-crossing", "wildebeest-walk", "migration-watchers", "wildebeest-grass"],
    "calving": ["wildebeest-grass", "cheetahs-resting", "wildebeest-walk", "ostrich-tree"],
    "serengeti": ["cheetah-mound", "lions-resting", "lone-acacia-herd", "zebras-pair", "lioness-grass", "cheetahs-resting", "lone-tree", "lion-lioness"],
    "crater": ["zebras-mist", "buffalo-serengeti", "lions-resting", "child-binoculars"],
    "tarangire": ["elephant-herd", "elephants-pair", "giraffes-tall", "buffalo-birds"],
    "flyin": ["silhouette-vehicle", "binocular-girls", "sunset-acacia", "elephant-vehicle"],
    "other": ["sundowner-couple", "giraffe-pair", "zebra-herd", "sunset-tree", "boy-vehicle", "elephant-mara"],
}


def pick_images(s, used):
    t = (s["title"] + " " + s["destinations"]).lower()
    order = []
    if re.search(r"calving|ndutu|southern", t):
        order.append("calving")
    if re.search(r"migration|mara|northern", t):
        order.append("migration")
    if "serengeti" in t:
        order.append("serengeti")
    if s["flyin"]:
        order.append("flyin")
    if re.search(r"crater|ngorongoro", t):
        order.append("crater")
    if "tarangire" in t:
        order.append("tarangire")
    order.append("other")
    imgs = []
    for k in order + ["other", "serengeti"]:
        pool = sorted(POOLS[k], key=lambda x: used.get(x, 0))    # least-used first, so heroes vary across the collection
        for im in pool:
            if im not in imgs:
                imgs.append(im)
                used[im] = used.get(im, 0) + 1
                break
        if len(imgs) == 4:
            break
    return imgs


def main():
    if not os.path.isdir(SRC):
        sys.exit(f"missing folder: {SRC}")
    data = json.load(open(P_JSON))
    keep = [s for s in data if not s.get("collection")]
    old = {s["id"]: s for s in data if s.get("collection")}
    used = {}
    for s in keep:
        used[s["images"][0]] = used.get(s["images"][0], 0) + 1
    new = []
    for folder, coll in (("*Fly_In*", "flyin"), ("*Premium_Safari_Packages", "premium")):
        for f in sorted(glob.glob(os.path.join(SRC, folder, "*.docx"))):
            if coll == "premium" and "Fly_In" in f:
                continue
            s = parse(f, coll)
            s["images"] = old[s["id"]]["images"] if s["id"] in old else pick_images(s, used)
            new.append(s)
    ids = [s["id"] for s in keep + new]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        sys.exit(f"duplicate itinerary ids: {sorted(dup)}")
    out = sorted(keep + new, key=lambda s: (s["days"], s["title"]))
    json.dump(out, open(P_JSON, "w"), ensure_ascii=False, separators=(",", ":"))
    for s in new:
        print(f'{s["days"]:>2} {s["collection"]:<7} {s["title"]:<72} days={len(s["itinerary"])} lodges={len(s["accommodation"])} {s["images"][0]}')
    print(f"{len(keep)} original + {len(new)} package itineraries = {len(out)}")


if __name__ == "__main__":
    main()
