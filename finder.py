"""Find businesses with NO website — free sources only, no key, no account.

Sources, in order of how much they can actually supply:
  1. Overture Maps Places (default, --source overture/auto): free monthly
     GeoParquet on public S3, queried in place with DuckDB (bbox pruning,
     no account, no key). Fields include websites, phones, emails and
     socials, so most kept rows are actually pitchable. Verified Dec 13:
     Inland Empire bbox = 111,349 places, 25,079 with no website on
     record, 5,095 of those with an email, 18,389 with a phone.
  2. OpenStreetMap via the Overpass API (--source overpass, and the
     automatic fallback when Overture is unavailable).
     Businesses are tagged shop=* / amenity=* / craft=* / office=* etc.
     Any business WITH a website tag is dropped. The query area is tiled
     so one run can cover a whole region instead of one neighbourhood,
     and there is no artificial result cap in the query.
  3. CSV import (--import-csv) for a bulk export, e.g. Overture Maps
     Places (free monthly GeoParquet on S3/Azure; fields include
     websites, phones, emails, socials, addresses). Export the slice you
     want to CSV (DuckDB / BigQuery public dataset), then import it here;
     rows with a website are filtered out, the rest deduped in.
  4. Manual adds (--seed) from Google Maps.

Honest limits (verified Dec 2026, see README "What 300/day really takes"):
  - Overpass public instances are a shared free service and, verified
    Dec 13, currently unreliable: overpass-api.de was at capacity
    (502, queue full), and private.coffee / its old kumi.systems name
    mostly returned a backend socket error page. That is why every
    tile failed in GitHub run #5 (Dec 12) and businesses.csv stayed
    empty. Overpass is now only the fallback; Overture is primary.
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

# Dec 13 verified: kumi.systems is private.coffee's old name and both
# mostly serve a backend error page; overpass-api.de sheds load with
# 502s. Order = most likely to answer first; fetch_overpass also
# circuit-breaks any mirror that errors so it is not retried per tile.
# (The old list + MAX_ATTEMPTS=2 meant private.coffee was NEVER tried.)
OVERPASS_ENDPOINTS = [
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.vk.com/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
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
TILE_DEGREES = 0.10  # ~11 km tiles; 0.15 deg tiles timed out (Dec 13)

# Hard time limits — the daily run must NEVER hang on Overpass.
# (Live run #2 stalled ~50 min: 15 tiles x 3 mirrors x a 100s socket
# timeout, and a slow-drip response resets a socket timeout forever,
# so no single limit ever fired.) Three layers now: a per-attempt
# timeout, at most 2 attempts per tile with backoff, and an overall
# budget after which the finder keeps what it found and exits 0.
REQUEST_TIMEOUT_SECONDS = 30    # per attempt (connect + read)
MAX_ATTEMPTS_PER_TILE = 5       # mirrors tried per tile, then skip tile
BUDGET_SECONDS = 8 * 60         # whole finder run, then stop cleanly
MAX_RESPONSE_BYTES = 32 * 1024 * 1024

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
    phone = (tags.get("phone") or tags.get("contact:phone")
             or tags.get("contact:mobile") or tags.get("mobile")
             or "").strip()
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
        source=source,
        notes=("found by Overpass (OpenStreetMap)"
               + ("" if email else "; phone-only (no email)")))


def parse_overpass(data, stats=None):
    """Overpass JSON -> business rows. Pure function, tested offline.

    If `stats` (a dict) is given, it is filled with scanned / rejected
    counts so a run can say WHY the list is the size it is instead of
    just printing 0 (Dec 13: the old log hid every rejection reason).
    """
    rows = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        if stats is not None:
            stats["scanned"] = stats.get("scanned", 0) + 1
            if not tags.get("name"):
                stats["no_name"] = stats.get("no_name", 0) + 1
            elif (tags.get("website") or tags.get("contact:website")
                  or tags.get("url")):
                stats["has_website"] = stats.get("has_website", 0) + 1
        b = _tags_to_business(tags, "overpass")
        if b:
            rows.append(b)
        elif stats is not None and tags.get("name") and not (
                tags.get("website") or tags.get("contact:website")
                or tags.get("url")):
            stats["no_contact"] = stats.get("no_contact", 0) + 1
    if stats is not None:
        stats["kept"] = stats.get("kept", 0) + len(rows)
        stats["kept_email"] = stats.get("kept_email", 0) + len(
            contactable(rows))
    return rows


def tiles_for_bbox(bbox, tile=TILE_DEGREES):
    """Split a bbox into tiles so no single Overpass query is huge."""
    s, w, n, e = bbox
    tiles = []
    lat = s
    while lat < n - 1e-9:  # epsilon: no floating-point sliver tiles
        lon = w
        while lon < e - 1e-9:
            tiles.append((lat, lon, min(lat + tile, n), min(lon + tile, e)))
            lon += tile
        lat += tile
    return tiles


def _overpass_query(bbox):
    s, w, n, e = bbox
    parts = []
    for key, values in TAG_VALUES.items():
        pattern = "|".join(values)
        parts.append(f'nwr["{key}"~"^({pattern})$"]({s},{w},{n},{e});')
    # No `out tags 200` cap: return everything the tile has.
    # Server-side timeout stays under our per-attempt client timeout.
    return "[out:json][timeout:25];(" + "".join(parts) + ");out tags;"


def _read_capped(resp, deadline):
    """Read a response in chunks, enforcing a wall-clock deadline.

    A plain resp.read() with a socket timeout never times out on a
    slow-drip response (each trickled chunk resets the socket timer).
    Checking the deadline between chunks is what actually stops it.
    """
    chunks, total = [], 0
    while True:
        if time.monotonic() > deadline:
            raise TimeoutError("response still dripping at the deadline")
        chunk = resp.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_RESPONSE_BYTES:
            raise ValueError("Overpass response too large")
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", "replace")


def fetch_overpass(bbox, pause_seconds=1.0, budget_seconds=BUDGET_SECONDS,
                   request_timeout=REQUEST_TIMEOUT_SECONDS,
                   max_attempts=MAX_ATTEMPTS_PER_TILE, urlopen=None):
    """Tile the bbox, query each tile, merge. Returns (rows, error_or_None).

    Hard limits, so this can never hang the daily run:
      - each attempt gets at most `request_timeout` seconds, and never
        more than the time left in the budget;
      - at most `max_attempts` mirrors per tile, with backoff between;
      - after `budget_seconds` total it stops, keeps every row already
        found, logs why, and returns normally.
    A tile that fails on every attempt is logged and skipped. Never
    raises, never invents a business. `urlopen` is injectable for tests.
    """
    urlopen = urlopen or urllib.request.urlopen
    deadline = time.monotonic() + budget_seconds
    rows, errors, stats = [], [], {}
    # Circuit breaker: a mirror that errors (backend error page, 502,
    # timeout) is not retried on every tile — Dec 12 run #5 burned
    # 4m43s re-asking two dead mirrors on all 14 tiles. If every
    # mirror is down, stop and say so.
    down = set()
    tiles = tiles_for_bbox(bbox)
    for i, tile in enumerate(tiles):
        if time.monotonic() >= deadline:
            msg = (f"finder time budget ({budget_seconds:g}s) reached "
                   f"after {i}/{len(tiles)} tiles; keeping {len(rows)} "
                   f"businesses already found and stopping")
            print(msg)
            errors.append(msg)
            break
        query = _overpass_query(tile)
        body = urllib.parse.urlencode({"data": query}).encode()
        tile_rows, last_err = None, "no endpoint tried"
        # Rotate the starting mirror per tile so one slow mirror does
        # not eat the first attempt of every tile.
        order = [OVERPASS_ENDPOINTS[(i + k) % len(OVERPASS_ENDPOINTS)]
                 for k in range(len(OVERPASS_ENDPOINTS))]
        attempts = [u for u in order if u not in down][:max_attempts]
        if not attempts:
            errors.append("all Overpass mirrors down; stopping")
            break
        for attempt, url in enumerate(attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                last_err = "finder time budget reached"
                break
            try:
                req = urllib.request.Request(
                    url, data=body, method="POST",
                    headers={"User-Agent": "unsited-free-finder/1.0"})
                with urlopen(req, timeout=min(request_timeout,
                                              remaining)) as r:
                    raw = _read_capped(r, deadline)
                if raw.lstrip().startswith("<") and "Error" in raw:
                    # Keep the server's own words (Dec 13: "runtime
                    # error: open64 ... osm3s_osm_base" = backend down)
                    # instead of a generic "error page".
                    import re as _re
                    detail = _re.sub(r"<[^>]+>", " ", raw)
                    detail = " ".join(detail.split())[-160:]
                    last_err = f"{url}: {detail}"
                    down.add(url)
                else:
                    tile_rows = parse_overpass(json.loads(raw), stats)
                    break
            except (urllib.error.URLError, TimeoutError, ValueError,
                    OSError) as exc:
                last_err = f"{url}: {exc}"
                down.add(url)
            # Backoff before the next mirror, capped by the budget.
            if attempt + 1 < len(attempts):
                backoff = min(2.0 ** attempt,
                              max(0.0, deadline - time.monotonic()))
                if backoff:
                    time.sleep(backoff)
        if tile_rows is None:
            errors.append(f"tile {tile}: {last_err}")
        else:
            rows.extend(tile_rows)
        if pause_seconds:
            # Be a polite shared-service user, within the budget.
            pause = min(pause_seconds,
                        max(0.0, deadline - time.monotonic()))
            if pause:
                time.sleep(pause)
    if stats:
        print(f"Overpass scanned {stats.get('scanned', 0)} places: "
              f"{stats.get('has_website', 0)} had a website, "
              f"{stats.get('no_contact', 0)} no phone/email, "
              f"{stats.get('no_name', 0)} unnamed; kept "
              f"{stats.get('kept', 0)} "
              f"({stats.get('kept_email', 0)} with an email, "
              f"{stats.get('kept', 0) - stats.get('kept_email', 0)} "
              f"phone-only).")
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


def merge_new(existing, candidates, limit=None):
    """Append candidates not already present (dedupe: phone, then name+city).

    `limit` caps how many NEW rows are added (candidates are expected
    best-first, email rows first), so a daily run adds its 300 and the
    next run continues down the same ordered list instead of re-adding
    the same first 300 forever.
    """
    seen_phones = {_norm_phone(r.get("phone")) for r in existing
                   if _norm_phone(r.get("phone"))}
    seen_emails = {(r.get("email") or "").strip().lower()
                   for r in existing if (r.get("email") or "").strip()}
    seen_names = {(r.get("name", "").strip().lower(),
                   r.get("city", "").strip().lower()) for r in existing}
    added = []
    for c in candidates:
        if limit is not None and len(added) >= limit:
            break
        phone = _norm_phone(c.get("phone"))
        key = (c.get("name", "").strip().lower(),
               c.get("city", "").strip().lower())
        if phone and phone in seen_phones:
            continue
        email = (c.get("email") or "").strip().lower()
        if email and email in seen_emails:
            continue
        if key in seen_names:
            continue
        existing.append(c)
        added.append(c)
        if phone:
            seen_phones.add(phone)
        if email:
            seen_emails.add(email)
        seen_names.add(key)
    return added


# --- Overture Maps Places (primary source, Dec 13) -------------------
# Free monthly GeoParquet on public S3; DuckDB reads only the row
# groups overlapping the bbox. No account, no key, no rate limit like
# Overpass. Needs `pip install duckdb` (the workflow does this); if
# duckdb is missing the finder falls back to Overpass and says so.
OVERTURE_CANDIDATES = 10000   # rows pulled per run, best-first
OVERTURE_MIN_CONFIDENCE = 0.5
# Not pitchable businesses (parks, ATMs, sites, infrastructure...).
OVERTURE_EXCLUDE_CATEGORIES = [
    "park", "historic_site", "atm", "cemetery", "school",
    "primary_school", "secondary_school", "university", "college",
    "government_office", "courthouse", "police_station",
    "fire_station", "post_office", "library", "museum",
    "public_transport_station", "parking", "gas_station",
]


def _overture_latest_release(urlopen=None):
    """Newest release folder in the public bucket (they retire old ones)."""
    import re as _re
    urlopen = urlopen or urllib.request.urlopen
    url = ("https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
           "?list-type=2&prefix=release/&delimiter=/")
    with urlopen(url, timeout=30) as r:
        xml = r.read().decode("utf-8", "replace")
    releases = _re.findall(r"<Prefix>release/([^<]+)/</Prefix>", xml)
    if not releases:
        raise ValueError("no Overture releases listed")
    return sorted(releases)[-1]


def fetch_overture(bbox, limit_candidates=OVERTURE_CANDIDATES,
                   min_confidence=OVERTURE_MIN_CONFIDENCE):
    """Overture Places in bbox -> (rows, error_or_None), email rows first.

    Filters, all in SQL: no website on record, not permanently closed,
    confidence >= min, pitchable category, has an email or a phone.
    Never invents contact info; phone-only rows are flagged in notes.
    """
    try:
        import duckdb
    except ImportError:
        return [], "duckdb not installed (pip install duckdb)"
    s, w, n, e = bbox
    try:
        release = _overture_latest_release()
        # Some environments export a proxy URL DuckDB cannot parse
        # (userinfo in it). Clear it and pass host/port/creds as
        # DuckDB settings instead; on GitHub runners there is no
        # proxy and this is a no-op.
        proxy = (os.environ.get("https_proxy")
                 or os.environ.get("http_proxy") or "")
        for k in list(os.environ):
            if "proxy" in k.lower():
                del os.environ[k]
        con = duckdb.connect()
        if proxy:
            from urllib.parse import urlparse, unquote
            parsed = urlparse(proxy)
            if parsed.hostname:
                con.execute("SET http_proxy=?",
                            [f"{parsed.hostname}:{parsed.port}"])
                if parsed.username:
                    con.execute("SET http_proxy_username=?",
                                [unquote(parsed.username)])
                if parsed.password:
                    con.execute("SET http_proxy_password=?",
                                [unquote(parsed.password)])
        con.execute("INSTALL httpfs; LOAD httpfs; "
                    "SET s3_region='us-west-2';")
        try:
            con.execute("CREATE SECRET (TYPE s3, KEY_ID '', SECRET '', "
                        "REGION 'us-west-2')")
        except Exception:
            pass  # anonymous read still works without the empty secret
        path = (f"s3://overturemaps-us-west-2/release/{release}"
                "/theme=places/type=place/*.parquet")
        exclude = ",".join(f"'{c}'" for c in OVERTURE_EXCLUDE_CATEGORIES)
        where = f"""
            bbox.xmin BETWEEN {w} AND {e} AND bbox.xmax BETWEEN {w} AND {e}
            AND bbox.ymin BETWEEN {s} AND {n} AND bbox.ymax BETWEEN {s} AND {n}
            AND (websites IS NULL OR len(websites) = 0)
            AND coalesce(operating_status, 'open') != 'permanently_closed'
            AND confidence >= {min_confidence}
            AND names.primary IS NOT NULL AND names.primary != ''
            AND coalesce(basic_category, '') NOT IN ({exclude})
            AND (len(coalesce(emails, [])) > 0
                 OR len(coalesce(phones, [])) > 0)"""
        total, with_email = con.execute(f"""
            SELECT count(*),
                   count(*) FILTER (WHERE len(coalesce(emails, [])) > 0)
            FROM read_parquet('{path}') WHERE {where}""").fetchone()
        print(f"Overture release {release}: {total} no-website, "
              f"contactable businesses in region "
              f"({with_email} with an email, {total - with_email} "
              f"phone-only).")
        records = con.execute(f"""
            SELECT names.primary, basic_category,
                   coalesce(phones[1], ''), coalesce(emails[1], ''),
                   coalesce(addresses[1].freeform, ''),
                   coalesce(addresses[1].locality, ''),
                   coalesce(socials, [])
            FROM read_parquet('{path}') WHERE {where}
            ORDER BY (len(coalesce(emails, [])) > 0) DESC,
                     confidence DESC
            LIMIT {int(limit_candidates)}""").fetchall()
    except Exception as exc:
        return [], f"Overture failed: {exc}"
    rows = []
    for name, category, phone, email, address, city, socials in records:
        socials_text = " ".join(socials or [])
        rows.append(_blank_row(
            name=name.strip(), phone=(phone or "").strip(),
            email=(email or "").strip(), address=address or "",
            city=city or "", category=category or "",
            has_instagram="1" if "instagram" in socials_text else "",
            has_facebook="1" if "facebook" in socials_text else "",
            source="overture",
            notes=("found by Overture Maps Places (no website on record)"
                   + ("" if email else "; phone-only (no email)"))))
    return rows, None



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
    ap.add_argument("--source", choices=["auto", "overture", "overpass"],
                    default="auto",
                    help="auto = Overture first, Overpass fallback")
    ap.add_argument("--limit", type=int, default=300,
                    help="max NEW businesses added per run, email rows "
                         "first (0 = no cap). Default 300 = daily target")
    ap.add_argument("--budget-seconds", type=float, default=BUDGET_SECONDS,
                    help="hard time budget for the Overpass search; after "
                         "it, keep what was found and exit 0")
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
    # Fail soft, always: a down source must never stall or crash the
    # daily run. Worst case we keep the existing list as-is.
    rows, source_used = [], ""
    if args.source in ("auto", "overture"):
        try:
            rows, err = fetch_overture(bbox)
        except Exception as exc:
            rows, err = [], f"unexpected Overture error: {exc}"
        if err:
            print(f"Overture problems: {err}")
        if rows:
            source_used = "Overture"
    if not rows and args.source in ("auto", "overpass"):
        if args.source == "auto":
            print("Falling back to Overpass (OpenStreetMap).")
        try:
            rows, err = fetch_overpass(
                bbox, budget_seconds=args.budget_seconds)
        except Exception as exc:
            rows, err = [], f"unexpected finder error: {exc}"
        if err:
            print(f"Overpass problems: {err}")
        if rows:
            source_used = "Overpass"
    if not rows:
        print("No new businesses found this run; continuing with the "
              f"existing list ({len(existing)} businesses).")
        return 0
    added = merge_new(existing, rows,
                      limit=args.limit if args.limit > 0 else None)
    if added:
        save_businesses(existing)
    print(f"{source_used} found {len(rows)} no-website businesses; "
          f"{len(added)} new added "
          f"({len(contactable(added))} with an email, "
          f"{len(added) - len(contactable(added))} phone-only). "
          f"Total listed: {len(existing)} "
          f"({len(contactable(existing))} with an email).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
