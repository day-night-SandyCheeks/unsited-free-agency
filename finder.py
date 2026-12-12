"""Find businesses with NO website — free sources only, no key, no account.

Sources, in order of how much they can actually supply:
  1. OpenStreetMap via the Overpass API (this file, --region / --bbox).
     Businesses are tagged shop=* / amenity=* / craft=* / office=* etc.
     Any business WITH a website tag is dropped. The query area is tiled
     so one run can cover a whole region instead of one neighbourhood,
     and there is no artificial result cap in the query.
  2. CSV import (--import-csv) for a bulk export, e.g. Overture Maps
     Places (free monthly GeoParquet on S3/Azure; fields include
     websites, phones, emails, socials, addresses). Export the slice you
     want to CSV (DuckDB / BigQuery public dataset), then import it here;
     rows with a website are filtered out, the rest deduped in.
  3. Manual adds (--seed) from Google Maps.

Honest limits (verified Dec 2026, see README "What 300/day really takes"):
  - Overpass public instances are a shared free service: fair use is
    roughly <10,000 queries/day and <1 GB/day per user, with load
    shedding (HTTP 429) for heavy users. A tiled regional run is tens of
    queries, well inside that — but the Dec 8 check found the main
    endpoint refusing this VM's datacenter IP. From a home IP / GitHub
    Actions it usually works; the finder logs failure, never fakes rows.
  - "No website tag in OSM" is not proof of "no website". Some listed
    businesses will turn out to have one. Jessica's review catches that.
  - OSM rarely carries an email address. Most found rows will be
    phone-only, and a pitch draft needs an email. Contactable (email)
    rows are the real daily ceiling, and the daily report counts them
    separately so the gap is visible, not hidden.

Usage:
    python finder.py --region inland-empire
    python finder.py --bbox 33.90,-117.45,34.00,-117.30
    python finder.py --import-csv overture-export.csv
    python finder.py --seed --name "Joe's Tacos" --category restaurant \
        --phone "+19515551234" --address "123 Main St" --city Riverside
    python finder.py --list

Writes businesses.csv in this folder (appends new rows only, dedupes by
phone, then name+city). Nothing here contacts a business.
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
BUSINESSES_CSV = os.path.join(BASE, "businesses.csv")

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

# Region presets: (south, west, north, east). Bigger region = more tiles
# = more queries, still far under Overpass fair use for a daily run.
REGIONS = {
    "riverside": (33.90, -117.45, 34.00, -117.30),
    "inland-empire": (33.85, -117.75, 34.20, -117.05),
    "san-bernardino": (34.00, -117.45, 34.25, -117.05),
    "orange-county": (33.35, -118.10, 33.95, -117.40),
    "los-angeles": (33.70, -118.70, 34.35, -117.90),
    "san-diego": (32.53, -117.30, 33.50, -116.90),
}
DEFAULT_REGION = "inland-empire"
TILE_DEGREES = 0.15  # ~16 km tiles; keeps each Overpass query small

# Business types worth a website. OSM tag values by key.
TAG_VALUES = {
    "shop": ["restaurant", "cafe", "fast_food", "bakery", "hairdresser",
              "beauty", "car_repair", "laundry", "florist", "butcher",
              "convenience", "clothes", "shoes", "furniture",
              "electronics", "mobile_phone", "optician", "pharmacy",
              "pet", "gift", "books", "sports", "jewelry", "tailor",
              "dry_cleaning", "car_parts", "bicycle", "hardware",
              "garden_centre", "travel_agency", "copyshop"],
    "amenity": ["restaurant", "cafe", "fast_food", "ice_cream", "bar",
                "pub", "dentist", "clinic", "veterinary", "childcare",
                "kindergarten", "driving_school", "language_school",
                "music_school", "car_wash", "fuel"],
    "craft": ["plumber", "electrician", "carpenter", "painter",
              "hvac", "roofer", "locksmith", "photographer",
              "cleaning", "gardener", "handyman"],
    "office": ["lawyer", "accountant", "insurance", "estate_agent",
               "tax_advisor", "architect", "therapist", "company"],
    "healthcare": ["dentist", "clinic", "physiotherapist", "optometrist",
                   "chiropractor", "podiatrist"],
    "leisure": ["fitness_centre", "dance", "sports_centre"],
    "tourism": ["hotel", "motel", "guest_house", "hostel"],
}

FIELDS = ["name", "phone", "address", "city", "category", "website",
          "email", "has_instagram", "has_facebook", "rating",
          "num_reviews", "responds_to_reviews", "score", "emails_sent",
          "last_email", "calls_made", "last_contact", "status", "source",
          "notes"]


def _norm_phone(phone):
    return "".join(c for c in (phone or "") if c.isdigit())[-10:]


def load_businesses(path=None):
    path = path or BUSINESSES_CSV
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_businesses(rows, path=None):
    path = path or BUSINESSES_CSV
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def _blank_row(**kw):
    row = {k: "" for k in FIELDS}
    row.update({"emails_sent": "0", "calls_made": "0", "status": "new"})
    row.update(kw)
    return row


def _tags_to_business(tags, source):
    """One OSM element's tags -> a business row, or None (skip it)."""
    if not tags.get("name"):
        return None
    # Any website tag at all disqualifies it — no-website track only.
    if tags.get("website") or tags.get("contact:website") or tags.get("url"):
        return None
    phone = (tags.get("phone") or tags.get("contact:phone") or "").strip()
    email = (tags.get("email") or tags.get("contact:email") or "").strip()
    if not phone and not email:
        return None  # unreachable either way; not a usable prospect
    street = (tags.get("addr:street") or "").strip()
    house = (tags.get("addr:housenumber") or "").strip()
    address = " ".join(p for p in (house, street) if p)
    city = (tags.get("addr:city") or "").strip()
    category = ""
    for key in TAG_VALUES:
        if tags.get(key):
            category = tags[key].strip()
            break
    socials = " ".join(tags.get(k, "") for k in
                       ("contact:instagram", "contact:facebook"))
    return _blank_row(
        name=tags["name"].strip(), phone=phone, address=address,
        city=city, category=category, email=email,
        has_instagram="1" if "instagram" in socials else "",
        has_facebook="1" if "facebook" in socials else "",
        source=source, notes="found by Overpass (OpenStreetMap)")


def parse_overpass(data):
    """Overpass JSON -> business rows. Pure function, tested offline."""
    rows = []
    for el in data.get("elements", []):
        b = _tags_to_business(el.get("tags", {}), "overpass")
        if b:
            rows.append(b)
    return rows


def tiles_for_bbox(bbox, tile=TILE_DEGREES):
    """Split a bbox into tiles so no single Overpass query is huge."""
    s, w, n, e = bbox
    tiles = []
    lat = s
    while lat < n:
        lon = w
        while lon < e:
            tiles.append((lat, lon, min(lat + tile, n), min(lon + tile, e)))
            lon += tile
        lat += tile
    return tiles


def _overpass_query(bbox):
    s, w, n, e = bbox
    parts = []
    for key, values in TAG_VALUES.items():
        pattern = "|".join(values)
        parts.append(f'node["{key}"~"^({pattern})$"]({s},{w},{n},{e});')
        parts.append(f'way["{key}"~"^({pattern})$"]({s},{w},{n},{e});')
    # No `out tags 200` cap: return everything the tile has.
    return "[out:json][timeout:90];(" + "".join(parts) + ");out tags;"


def fetch_overpass(bbox, pause_seconds=1.0):
    """Tile the bbox, query each tile, merge. Returns (rows, error_or_None).

    Tries each mirror per tile. A tile that fails on every mirror is
    logged in the error string and skipped — rows already gathered are
    still returned. Never raises, never invents a business.
    """
    rows, errors = [], []
    for tile in tiles_for_bbox(bbox):
        query = _overpass_query(tile)
        body = urllib.parse.urlencode({"data": query}).encode()
        tile_rows, last_err = None, "no endpoint tried"
        for url in OVERPASS_ENDPOINTS:
            try:
                req = urllib.request.Request(
                    url, data=body, method="POST",
                    headers={"User-Agent": "unsited-free-finder/1.0"})
                with urllib.request.urlopen(req, timeout=100) as r:
                    raw = r.read().decode("utf-8", "replace")
                if raw.lstrip().startswith("<?xml") and "Error" in raw:
                    last_err = f"{url}: Overpass returned an error page"
                    continue
                tile_rows = parse_overpass(json.loads(raw))
                break
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError) as exc:
                last_err = f"{url}: {exc}"
                continue
        if tile_rows is None:
            errors.append(f"tile {tile}: {last_err}")
        else:
            rows.extend(tile_rows)
        if pause_seconds:
            time.sleep(pause_seconds)  # be a polite shared-service user
    return rows, ("; ".join(errors) if errors else None)


def _first(row, *keys):
    for k in keys:
        v = (row.get(k) or "").strip() if isinstance(row.get(k), str) \
            else row.get(k)
        if v:
            return str(v).strip()
    return ""


def parse_import_csv(path):
    """Bulk CSV export (e.g. Overture Places) -> no-website business rows.

    Accepts common column spellings. Rows WITH a website are dropped.
    Pure file read, tested offline.
    """
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for raw in csv.DictReader(f):
            row = {(k or "").strip().lower(): (v or "") for k, v in raw.items()}
            name = _first(row, "name", "names.primary", "business_name")
            website = _first(row, "website", "websites", "url",
                             "websites[0]")
            if not name or website:
                continue
            phone = _first(row, "phone", "phones", "phones[0]",
                           "contact_phone")
            email = _first(row, "email", "emails", "emails[0]",
                           "contact_email")
            if not phone and not email:
                continue
            rows.append(_blank_row(
                name=name, phone=phone, email=email,
                address=_first(row, "address", "addresses[0].freeform",
                               "freeform", "street"),
                city=_first(row, "city", "locality",
                            "addresses[0].locality"),
                category=_first(row, "category", "basic_category",
                                "categories.primary", "taxonomy"),
                source="import-csv",
                notes="imported from bulk CSV (no website on record)"))
    return rows


def merge_new(existing, candidates):
    """Append candidates not already present (dedupe: phone, then name+city)."""
    seen_phones = {_norm_phone(r.get("phone")) for r in existing
                   if _norm_phone(r.get("phone"))}
    seen_names = {(r.get("name", "").strip().lower(),
                   r.get("city", "").strip().lower()) for r in existing}
    added = []
    for c in candidates:
        phone = _norm_phone(c.get("phone"))
        key = (c.get("name", "").strip().lower(),
               c.get("city", "").strip().lower())
        if phone and phone in seen_phones:
            continue
        if key in seen_names:
            continue
        existing.append(c)
        added.append(c)
        if phone:
            seen_phones.add(phone)
        seen_names.add(key)
    return added


def contactable(rows):
    """Rows a pitch draft can actually be addressed to (has an email)."""
    return [r for r in rows if (r.get("email") or "").strip()]


def main():
    ap = argparse.ArgumentParser(description="Find businesses with no website")
    ap.add_argument("--region", choices=sorted(REGIONS), default=None)
    ap.add_argument("--bbox", default="",
                    help="south,west,north,east (overrides --region)")
    ap.add_argument("--import-csv", default="",
                    help="bulk CSV export to import (website rows dropped)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--seed", action="store_true", help="add one by hand")
    ap.add_argument("--name", default="")
    ap.add_argument("--category", default="")
    ap.add_argument("--phone", default="")
    ap.add_argument("--address", default="")
    ap.add_argument("--city", default="Riverside")
    ap.add_argument("--email", default="")
    args = ap.parse_args()

    existing = load_businesses()

    if args.list:
        for r in existing:
            print(f"{r.get('name')} | {r.get('category')} | "
                  f"{r.get('phone')} | {r.get('email')} | {r.get('status')}")
        print(f"{len(existing)} businesses, "
              f"{len(contactable(existing))} with an email")
        return 0

    if args.seed:
        if not args.name or not (args.phone or args.email):
            ap.error("--seed needs --name and --phone or --email")
        row = _blank_row(name=args.name, phone=args.phone,
                         address=args.address, city=args.city,
                         category=args.category, email=args.email,
                         source="manual",
                         notes="added by hand from Google Maps")
        added = merge_new(existing, [row])
        if added:
            save_businesses(existing)
            print(f"Added: {args.name}")
        else:
            print(f"Already listed: {args.name}")
        return 0

    if args.import_csv:
        candidates = parse_import_csv(args.import_csv)
        added = merge_new(existing, candidates)
        if added:
            save_businesses(existing)
        print(f"Import: {len(candidates)} no-website rows in file, "
              f"{len(added)} new. Total listed: {len(existing)} "
              f"({len(contactable(existing))} with an email).")
        return 0

    if args.bbox:
        try:
            bbox = tuple(float(v) for v in args.bbox.split(","))
            assert len(bbox) == 4
        except (ValueError, AssertionError):
            ap.error("--bbox must be south,west,north,east")
    else:
        bbox = REGIONS[args.region or DEFAULT_REGION]
    rows, err = fetch_overpass(bbox)
    if err:
        print(f"Overpass problems: {err}")
    if not rows:
        print("No businesses found. Use --seed / --import-csv, or retry "
              "from a home IP / GitHub Actions (datacenter IPs get refused).")
        return 0
    added = merge_new(existing, rows)
    if added:
        save_businesses(existing)
    print(f"Overpass found {len(rows)} no-website businesses; "
          f"{len(added)} new. Total listed: {len(existing)} "
          f"({len(contactable(existing))} with an email).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
