"""Maintenance website updates — the $50/month includes changes (Dec 12).

Jessica's ask: "for maintenance it should update the website to
whatever the client wants too." Same principle as auto-delivery: no
Phoenix in the loop, free only, nothing auto-sends email, and
anything ambiguous or complex flags for her eyes instead of guessing.

How a request flows, once her one free setup step is done
(ACTIVATION.md — a Cloudflare Worker, ~10 min):

  client clicks "Request a website change" on their delivered site
  (or the link on their maintenance invoice)
    -> form on the free Cloudflare Worker (worker/ in this pack)
    -> worker checks the shared form token and opens a GitHub issue
       labelled maintenance-request with the structured request
    -> the hourly job polls open maintenance issues, applies each
       one with this module, publishes, and comments/closes the issue
       with the result

Until the worker is deployed, intake falls back to a prefilled email
to Jessica, and she (or Phoenix) can drop the request into
maintenance_requests.json — the engine works exactly the same.

What applies automatically (rule-based, no AI): text find/replace,
hours, phone, address, email, brand color, photo URL swap/add,
announcement banner add/remove, add/remove standard sections
(services, about, testimonials, gallery, contact) built from
client-provided content, and explicit price changes. Anything else —
free-text redesign wishes, unclear targets, missing find-text,
content the client did not provide (we never invent testimonials or
services) — is NOT guessed: the whole request flags in the review
queue with the exact reason and nothing publishes.

Safety gates, every request:
  - only ACTIVE maintenance clients (tracker) get updates; unknown
    or non-paying slugs flag, never publish
  - atomic: one bad change flags the whole request, site untouched
  - autocheck-style validation before publish (no placeholders,
    prices unchanged unless explicitly changed, contact info
    consistent, links valid, business name + no sales section);
    failed validation = no publish, flag instead
  - every request and outcome logged (maintenance_log.json);
    a request_id is never applied twice

Nothing here sends an email or contacts a business. Publishing means
writing delivered/<slug>/index.html, which GitHub Pages serves.

Usage:
    python maintenance.py --queue          # process queue file
    python maintenance.py --poll-issues    # poll GitHub issues
    python maintenance.py --request req.json
Both --queue and --poll-issues skip cleanly when not configured.
"""

import argparse
import datetime
import html as html_lib
import json
import os
import re
import sys
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import tracker  # noqa: E402
from pitch_with_site import load_config  # noqa: E402
from preview import JESSICA_EMAIL, slugify  # noqa: E402

DELIVERED_DIR = os.path.join(BASE, "delivered")
DRAFTS_DIR = os.path.join(BASE, "drafts")
LOG_PATH = os.path.join(BASE, "maintenance_log.json")
QUEUE_PATH = os.path.join(BASE, "maintenance_requests.json")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
MONEY_RE = re.compile(r"\$\s?([\d,]+(?:\.\d{1,2})?)")
FAKE_LINK_MARKERS = ("example.com", "example.org", "localhost",
                     "127.0.0.1", "yoursite", "your-site",
                     "placeholder", "domain.com")
SECTIONS = ("services", "about", "testimonials", "gallery", "contact")
SECTION_TITLES = {"services": "Our services", "about": "About us",
                  "testimonials": "What customers say",
                  "gallery": "Gallery", "contact": "Contact us"}


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


# ---------------------------------------------------------------- intake

def request_url(config, slug):
    """Worker form URL for this client, or "" in fallback mode."""
    base = ((config or {}).get("maintenance_request_url") or "").strip()
    if not base:
        return ""
    sep = "&" if "?" in base else "?"
    return f"{base.rstrip('/')}{sep}client={slug}"


def request_link(config, business):
    """Where the client asks for changes: worker form if deployed,
    else a prefilled email to Jessica. Never a fake link."""
    slug = slugify(business)
    url = request_url(config, slug)
    if url:
        return url
    subject = f"Website change request — {business}"
    body = (f"Hi Jessica,\n\nPlease update my website ({business}).\n\n"
            "What I'd like changed (fill in any that apply):\n"
            "- New hours: \n- New phone: \n- New address: \n"
            "- New email: \n- Change this text: \"\" to \"\"\n"
            "- Announcement banner: \n- Other: \n\nThanks!")
    return ("mailto:" + JESSICA_EMAIL + "?subject="
            + urllib.parse.quote(subject) + "&body="
            + urllib.parse.quote(body))


def request_block_html(config, business):
    """The 'Request a website change' block on every delivered site.
    Replaced wholesale on each publish so the link stays current."""
    link = request_link(config, business)
    return ("<!--MAINTENANCE-REQUEST-START-->\n"
            '<p style="text-align:center;margin:24px 0">'
            f'<a href="{html_lib.escape(link)}">'
            "Request a website change</a> — updates are included "
            "in your monthly maintenance.</p>\n"
            "<!--MAINTENANCE-REQUEST-END-->")


def ensure_request_block(site_html, config, business):
    block = request_block_html(config, business)
    if "<!--MAINTENANCE-REQUEST-START-->" in site_html:
        return re.sub(r"<!--MAINTENANCE-REQUEST-START-->.*?"
                      r"<!--MAINTENANCE-REQUEST-END-->",
                      lambda m: block, site_html, flags=re.S)
    if "</body>" in site_html:
        return site_html.replace("</body>", block + "\n</body>", 1)
    return site_html + "\n" + block + "\n"


# ---------------------------------------------------------------- logging

def load_log(path=None):
    path = path or LOG_PATH
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _append_log(entry, path=None):
    entries = load_log(path)
    entries.append(entry)
    with open(path or LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2)
        f.write("\n")


def _flag_in_review_queue(flagged, date):
    """Append maintenance flags to today's review queue."""
    os.makedirs(DRAFTS_DIR, exist_ok=True)
    path = os.path.join(DRAFTS_DIR, f"REVIEW-QUEUE-{date}.md")
    lines = []
    if not os.path.exists(path):
        lines.append(f"# Review queue — {date}\n")
    lines.append(f"\n## MAINTENANCE FLAGS — needs your eyes "
                 f"({len(flagged)})\n")
    lines.append(
        "A client asked for a website change the automation could "
        "not safely make by itself, so it changed NOTHING. Read the "
        "request, make the change by hand or reply to the client, "
        "then it is done. Common updates (hours, phone, wording, "
        "colors, banner, sections) apply by themselves within about "
        "an hour; only unusual ones land here.\n")
    for flag in flagged:
        lines.append(f"- [ ] {flag.get('business') or flag['client_slug']}"
                     f" (request {flag['request_id']})")
        for reason in flag["reasons"]:
            lines.append(f"  - Why flagged: {reason}")
        if flag.get("note"):
            lines.append(f"  - Client's note: {flag['note']}")
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


# ---------------------------------------------------------------- edits
# Each edit returns (new_html, error). error != "" -> flag, no publish.

def _esc(text):
    return html_lib.escape(str(text))


def _edit_text_replace(site, change):
    find = str(change.get("find") or "")
    replace = change.get("replace")
    if not find or replace is None:
        return site, ("text change is missing the exact text to find "
                      "or its replacement")
    replace = str(replace)
    # Prices only move when the request explicitly changes a price.
    if MONEY_RE.search(find) or MONEY_RE.search(replace):
        return site, ("text change touches a price — prices only "
                      "change on an explicit price-change request")
    candidates = [find, _esc(find)]
    hits = [(c, site.count(c)) for c in dict.fromkeys(candidates)]
    total = sum(n for _, n in hits)
    if total == 0:
        return site, (f'could not find the text "{find[:80]}" on the '
                      f"site — nothing changed")
    if total > 1 and not change.get("all"):
        return site, (f'the text "{find[:80]}" appears {total} times '
                      f"— unclear which one to change")
    for cand, n in hits:
        if n:
            site = site.replace(cand, _esc(replace))
    return site, ""


def _edit_price(site, change):
    find = str(change.get("find") or "")
    replace = str(change.get("replace") or "")
    if not MONEY_RE.fullmatch(find.strip()) or \
            not MONEY_RE.fullmatch(replace.strip()):
        return site, ("price change must name the old and new price "
                      "exactly, like $10 to $12")
    if site.count(find) == 0:
        return site, f"could not find the price {find} on the site"
    if site.count(find) > 1 and not change.get("all"):
        return site, (f"the price {find} appears {site.count(find)} "
                      f"times — unclear which one to change")
    return site.replace(find, replace), ""


def _edit_hours(site, change):
    value = str(change.get("value") or "").strip()
    if not value:
        return site, "hours change has no new hours"
    new, n = re.subn(r"(Hours:\s*)[^<\n]+",
                     lambda m: m.group(1) + _esc(value), site, count=1)
    if not n:
        return site, "could not find the Hours line on the site"
    return new, ""


def _phone_display(phone):
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits.startswith("1"):
        d = digits[1:]
        return f"({d[:3]}) {d[3:6]}-{d[6:]}"
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return phone


def _edit_phone(site, change, row):
    value = str(change.get("value") or "").strip()
    digits = re.sub(r"\D", "", value)
    if not (7 <= len(digits) <= 15):
        return site, f'"{value}" does not look like a phone number'
    old = (row.get("phone") or "").strip()
    tel = ("+" + digits if len(digits) == 11
           else "+1" + digits if len(digits) == 10 else digits)
    replaced = False
    if old:
        for cand in dict.fromkeys([old, _phone_display(old)]):
            if cand and cand in site:
                site = site.replace(
                    cand, tel if cand == old else _phone_display(value))
                replaced = True
    if not replaced:
        # No known old number on the page: rewrite every tel: link
        # and its display text if there is exactly one number.
        tels = set(re.findall(r'href="tel:([^"]+)"', site))
        if len(tels) != 1:
            return site, ("could not tell which phone number on the "
                          "site to replace")
        old_tel = tels.pop()
        site = site.replace(f'href="tel:{old_tel}"', f'href="tel:{tel}"')
        site = site.replace(_phone_display(old_tel),
                            _phone_display(value))
    return site, ""


def _edit_address(site, change, row):
    value = str(change.get("value") or "").strip()
    if not value:
        return site, "address change has no new address"
    old = (row.get("address") or "").strip()
    if old and _esc(old) in site:
        return site.replace(_esc(old), _esc(value)), ""
    new, n = re.subn(r"(<strong>Visit us</strong><br>\s*)[^<\n]+",
                     lambda m: m.group(1) + _esc(value), site, count=1)
    if not n:
        return site, "could not find the address on the site"
    return new, ""


def _edit_email(site, change, row):
    value = str(change.get("value") or "").strip()
    if not EMAIL_RE.match(value):
        return site, f'"{value}" is not a well-formed email address'
    old = (row.get("email") or "").strip()
    if old and old in site:
        return site.replace(old, value), ""
    found = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", site))
    found.discard(JESSICA_EMAIL)
    if len(found) == 1:
        return site.replace(found.pop(), value), ""
    if len(found) > 1:
        return site, ("more than one email address is on the site — "
                      "unclear which to replace")
    # No email on the site yet: add one to the Book card.
    line = (f'<br>\n    Email: <a href="mailto:{value}">{value}</a>')
    new, n = re.subn(r"(<strong>Book</strong><br>\s*Call "
                     r'<a href="tel:[^"]+">[^<]*</a>)',
                     lambda m: m.group(1) + line, site, count=1)
    if not n:
        return site, "could not find where to put the email address"
    return new, ""


def _edit_brand_color(site, change):
    value = str(change.get("value") or "").strip()
    if not HEX_RE.match(value):
        return site, (f'brand color "{value}" is not a hex color '
                      f"like #0f766e")
    m = re.search(r"header\{background:(#[0-9a-fA-F]{3,6})", site)
    if not m:
        return site, "could not find the site's brand color"
    current = m.group(1)
    return re.sub(re.escape(current), value, site, flags=re.I), ""


def _valid_photo_url(url):
    if not re.match(r"^https?://[^\s\"'<>]+$", url or ""):
        return False
    return not any(marker in url.lower()
                   for marker in FAKE_LINK_MARKERS)


def _edit_photo(site, change):
    url = str(change.get("url") or change.get("value") or "").strip()
    if not _valid_photo_url(url):
        return site, f'photo link "{url[:80]}" is not a usable image URL'
    find = str(change.get("find") or "").strip()
    if find:
        if find not in site:
            return site, "could not find that photo on the site to swap"
        return site.replace(find, url), ""
    alt = _esc(change.get("alt") or "Photo")
    img = (f'<img data-maintenance-photo src="{_esc(url)}" '
           f'alt="{alt}" style="max-width:100%;border-radius:12px;'
           f'margin:14px 0">')
    if "data-maintenance-photo" in site:
        return re.sub(r'<img data-maintenance-photo[^>]*>',
                      lambda m: img, site, count=1), ""
    new, n = re.subn(r"(</header>)", lambda m: m.group(1) + "\n" + img,
                     site, count=1)
    if not n:
        return site, "could not find where to put the photo"
    return new, ""


def _edit_banner(site, change):
    text = str(change.get("text") or change.get("value") or "").strip()
    if not text:
        return site, "announcement banner has no text"
    banner = ('<div data-maintenance-banner style="background:#fef3c7;'
              'color:#92400e;text-align:center;padding:12px 16px;'
              f'font-weight:600">{_esc(text)}</div>')
    if "data-maintenance-banner" in site:
        return re.sub(r'<div data-maintenance-banner[^>]*>.*?</div>',
                      lambda m: banner, site, count=1, flags=re.S), ""
    new, n = re.subn(r"(<body[^>]*>)",
                     lambda m: m.group(1) + "\n" + banner, site, count=1)
    if not n:
        return site, "could not find where to put the banner"
    return new, ""


def _edit_banner_remove(site, change):
    if "data-maintenance-banner" not in site:
        return site, "there is no announcement banner on the site"
    return re.sub(r'<div data-maintenance-banner[^>]*>.*?</div>\n?',
                  "", site, count=1, flags=re.S), ""


def _section_html(section, change, row):
    """Build a standard section from client-provided content only.
    Returns (html, error). Never invents services or testimonials."""
    title = SECTION_TITLES[section]
    text = str(change.get("text") or "").strip()
    items = change.get("items") or []
    if isinstance(items, str):
        items = [i.strip() for i in items.splitlines() if i.strip()]
    items = [str(i).strip() for i in items if str(i).strip()]
    if section == "contact":
        bits = []
        if row.get("phone"):
            bits.append(f'Call <a href="tel:{_esc(row["phone"])}">'
                        f'{_esc(_phone_display(row["phone"]))}</a>')
        if row.get("email"):
            bits.append(f'Email <a href="mailto:{_esc(row["email"])}">'
                        f'{_esc(row["email"])}</a>')
        if row.get("address"):
            bits.append(_esc(row["address"]))
        if text:
            bits.append(_esc(text))
        if not bits:
            return "", "no contact details on file to build the section"
        body = "<br>\n".join(bits)
        return f"<h2>{title}</h2>\n<div class=\"card\">{body}</div>", ""
    if section == "gallery":
        urls = items or ([change["url"]] if change.get("url") else [])
        if not urls:
            return "", ("gallery needs the photo links from the "
                        "client — none were provided")
        for u in urls:
            if not _valid_photo_url(str(u)):
                return "", f'gallery photo link "{str(u)[:80]}" is not usable'
        imgs = "\n".join(
            f'<img src="{_esc(u)}" alt="Photo" '
            f'style="max-width:100%;border-radius:12px;margin:8px 0">'
            for u in urls)
        return f"<h2>{title}</h2>\n{imgs}", ""
    if section in ("services", "testimonials") and not items and not text:
        return "", (f"{section} section needs the client's own "
                    f"wording — none was provided, and we never "
                    f"invent it")
    if section == "about" and not text and not items:
        return "", "about section needs the client's own wording"
    parts = [f"<h2>{title}</h2>"]
    if text:
        parts.append(f"<p>{_esc(text)}</p>")
    if items:
        parts.append("<ul>\n" + "\n".join(
            f"<li>{_esc(i)}</li>" for i in items) + "\n</ul>")
    return "\n".join(parts), ""


def _edit_add_section(site, change, row):
    section = str(change.get("section") or "").strip().lower()
    if section not in SECTIONS:
        return site, (f'"{section}" is not a standard section '
                      f"({', '.join(SECTIONS)})")
    inner, err = _section_html(section, change, row)
    if err:
        return site, err
    block = (f"<!--SECTION:{section}-->\n{inner}\n"
             f"<!--/SECTION:{section}-->")
    pattern = (rf"<!--SECTION:{section}-->.*?"
               rf"<!--/SECTION:{section}-->")
    if re.search(pattern, site, flags=re.S):
        return re.sub(pattern, lambda m: block, site, count=1,
                      flags=re.S), ""
    new, n = re.subn(r"(</main>)", lambda m: block + "\n" + m.group(1),
                     site, count=1)
    if not n:
        return site, "could not find where to put the section"
    return new, ""


def _edit_remove_section(site, change):
    section = str(change.get("section") or "").strip().lower()
    if section not in SECTIONS:
        return site, (f'"{section}" is not a standard section '
                      f"({', '.join(SECTIONS)})")
    pattern = (rf"<!--SECTION:{section}-->.*?"
               rf"<!--/SECTION:{section}-->\n?")
    new, n = re.subn(pattern, "", site, count=1, flags=re.S)
    if not n:
        return site, f"there is no {section} section on the site"
    return new, ""


EDITORS = {
    "text_replace": lambda s, c, r: _edit_text_replace(s, c),
    "price": lambda s, c, r: _edit_price(s, c),
    "hours": lambda s, c, r: _edit_hours(s, c),
    "phone": _edit_phone,
    "address": _edit_address,
    "email": _edit_email,
    "brand_color": lambda s, c, r: _edit_brand_color(s, c),
    "photo": lambda s, c, r: _edit_photo(s, c),
    "banner": lambda s, c, r: _edit_banner(s, c),
    "banner_remove": lambda s, c, r: _edit_banner_remove(s, c),
    "add_section": _edit_add_section,
    "remove_section": lambda s, c, r: _edit_remove_section(s, c),
}


# ---------------------------------------------------------------- validate

PLACEHOLDER_RES = [
    (re.compile(r"(?i)\bTODO\b|\bTBD\b|\bFIXME\b"), "TODO/TBD marker"),
    (re.compile(r"(?i)lorem\s+ipsum"), "lorem ipsum filler"),
    (re.compile(r"\{\{[^}]*\}\}|\{[a-z_][a-z0-9_]*\}"),
     "unfilled template field"),
    (re.compile(r"(?i)<insert[^>]*>"), "<insert ...> placeholder"),
    (re.compile(r"\bX{3,}\b"), "XXX placeholder"),
    (re.compile(r"\bNone\b"), "'None' artifact"),
]


def _amounts(text):
    return sorted(int(float(a.replace(",", "")))
                  for a in MONEY_RE.findall(text))


def validate_site(old_html, new_html, row, changes):
    """Autocheck-style gate before publish. Returns failure list."""
    failures = []
    name = (row.get("business") or "").strip()
    # Names are HTML-escaped on the page (Joe&#x27;s) — check the
    # rendered text, like autocheck does.
    if name and name.lower() not in html_lib.unescape(new_html).lower():
        failures.append(f'business name "{name}" would disappear '
                        f"from the site")
    if "SALES-START" in new_html or "Make this website yours" in new_html:
        failures.append("sales section would be back on the client's site")
    for pattern, label in PLACEHOLDER_RES:
        m = pattern.search(new_html)
        if m and not pattern.search(old_html):
            failures.append(f"placeholder introduced: {label} "
                            f'"{m.group(0)}"')
    # Existing prices never move silently: a price may only leave
    # the site via an explicit price change or removing its section.
    # New prices may arrive only inside client-provided content
    # (a services list, a banner) or an explicit price change.
    from collections import Counter
    removed = Counter(_amounts(old_html)) - Counter(_amounts(new_html))
    added = Counter(_amounts(new_html)) - Counter(_amounts(old_html))
    types = {c.get("type") for c in changes}
    if removed and not types & {"price", "remove_section"}:
        failures.append("prices on the site would change without an "
                        "explicit price-change request")
    if added and not types & {"price", "add_section", "banner"}:
        failures.append("a new price would appear without the client "
                        "providing it")
    # Links valid, none fake, no scripts.
    for url in re.findall(r'(?:href|src)="([^"]+)"', new_html):
        if url.startswith(("mailto:", "tel:", "#")):
            continue
        if not re.match(r"^https?://[^\s\"'<>]+$", url):
            failures.append(f"link would be broken or unsafe: {url[:80]}")
        elif any(marker in url.lower() for marker in FAKE_LINK_MARKERS):
            failures.append(f"fake/placeholder link: {url[:80]}")
    if "<script" in new_html.lower() and \
            "<script" not in old_html.lower():
        failures.append("a script would be added to the client's site")
    # Contact consistency: every tel: link is the same number.
    tels = {re.sub(r"\D", "", t)
            for t in re.findall(r'href="tel:([^"]+)"', new_html)}
    if len(tels) > 1:
        failures.append("site would show more than one phone number "
                        f"({', '.join(sorted(tels))})")
    if "</html>" not in new_html.lower():
        failures.append("site would be truncated (no closing </html>)")
    if len(new_html) < 0.4 * len(old_html) and not any(
            c.get("type") in ("remove_section", "banner_remove")
            for c in changes):
        failures.append("site would shrink drastically — something "
                        "went wrong with the edit")
    return failures


# ---------------------------------------------------------------- apply

def _client_row(rows, slug):
    for r in rows:
        if slugify(r.get("business", "")) == slug:
            return r
    return None


def _is_active(row):
    return (row.get("plan_status") or "").strip().lower() == "active" \
        or (row.get("outcome") or "").strip().lower() == "active"


def apply_request(request, config=None, date=None):
    """Apply one structured request. Atomic: publish all or flag all.

    request: {request_id, client_slug, changes: [...], note}
    Returns {status: applied|flagged|duplicate, request_id,
             client_slug, business, reasons, applied: [types]}.
    """
    config = config if config is not None else load_config()
    date = date or _today()
    request = request or {}
    request_id = str(request.get("request_id") or "").strip()
    slug = str(request.get("client_slug") or "").strip().lower()
    changes = request.get("changes") or []
    note = str(request.get("note") or "").strip()
    result = {"status": "flagged", "request_id": request_id,
              "client_slug": slug, "business": "", "reasons": [],
              "applied": [], "note": note, "date": date}

    if not request_id:
        result["reasons"] = ["request has no request_id — cannot "
                             "dedupe it safely"]
        return result
    if any(e.get("request_id") == request_id for e in load_log()):
        result["status"] = "duplicate"
        result["reasons"] = ["already handled — not applied twice"]
        return result

    rows = tracker.load_tracker()
    row = _client_row(rows, slug) if slug else None
    if row is None:
        result["reasons"] = [f'no client "{slug}" in the tracker — '
                             f"unknown requests never publish"]
    elif not _is_active(row):
        result["business"] = row.get("business", "")
        result["reasons"] = [f"{row.get('business')} is not an active "
                             f"maintenance client — updates are for "
                             f"paying clients only"]
    elif not isinstance(changes, list) or not changes:
        result["business"] = row.get("business", "")
        result["reasons"] = ["request has no structured changes"
                             + (" (free-text only — Jessica to read "
                                "it)" if note else "")]
    if result["reasons"]:
        _append_log({**result, "changes": changes})
        _flag_in_review_queue([result], date)
        return result

    result["business"] = row.get("business", "")
    site_path = os.path.join(DELIVERED_DIR, slug, "index.html")
    if not os.path.exists(site_path):
        result["reasons"] = ["delivered site file is missing — "
                             "nothing to update"]
        _append_log({**result, "changes": changes})
        _flag_in_review_queue([result], date)
        return result
    with open(site_path, encoding="utf-8") as f:
        old_html = f.read()

    site, errors, applied = old_html, [], []
    for change in changes:
        if not isinstance(change, dict):
            errors.append("a change in the request is not structured")
            continue
        ctype = str(change.get("type") or "").strip().lower()
        editor = EDITORS.get(ctype)
        if editor is None:
            errors.append(
                f'"{ctype or "untyped"}" change is not something the '
                f"automation does by itself — Jessica to read it")
            continue
        site, err = editor(site, change, row)
        if err:
            errors.append(err)
        else:
            applied.append(ctype)
    if not errors:
        site = ensure_request_block(site, config, row.get("business", ""))
        errors = validate_site(old_html, site, row, changes)
    if errors:
        result["reasons"] = errors
        _append_log({**result, "changes": changes})
        _flag_in_review_queue([result], date)
        return result

    with open(site_path, "w", encoding="utf-8") as f:
        f.write(site)
    # Keep the tracker consistent with the site.
    touched = False
    for change in changes:
        field = {"phone": "phone", "address": "address",
                 "email": "email"}.get(change.get("type"))
        if field and change.get("value"):
            row[field] = str(change["value"]).strip()
            touched = True
    if touched:
        tracker.save_tracker(rows)
    result["status"] = "applied"
    result["applied"] = applied
    _append_log({**result, "changes": changes})
    return result


def process_queue(config=None, date=None, queue_path=None):
    """Fallback intake: requests dropped into maintenance_requests.json
    (a list of request dicts). Applied/flagged ones leave the queue;
    duplicates leave too. Missing/empty queue = clean skip."""
    config = config if config is not None else load_config()
    date = date or _today()
    queue_path = queue_path or QUEUE_PATH
    result = {"skipped": False, "applied": [], "flagged": [],
              "duplicate": 0, "log": []}
    if not os.path.exists(queue_path):
        result["skipped"] = True
        result["log"].append("Maintenance queue: no queue file — "
                             "nothing waiting (fallback intake).")
        return result
    try:
        with open(queue_path, encoding="utf-8") as f:
            queue = json.load(f)
    except (OSError, ValueError) as exc:
        result["skipped"] = True
        result["log"].append(f"Maintenance queue unreadable ({exc}) "
                             f"— left untouched for Jessica.")
        return result
    if not isinstance(queue, list) or not queue:
        result["skipped"] = True
        result["log"].append("Maintenance queue empty — nothing waiting.")
        return result
    for request in queue:
        outcome = apply_request(request, config=config, date=date)
        if outcome["status"] == "applied":
            result["applied"].append(outcome)
            result["log"].append(
                f"Maintenance update applied for "
                f"{outcome['business']}: "
                f"{', '.join(outcome['applied'])}.")
        elif outcome["status"] == "duplicate":
            result["duplicate"] += 1
        else:
            result["flagged"].append(outcome)
            result["log"].append(
                f"Maintenance request flagged for Jessica "
                f"({outcome['client_slug']}): "
                f"{'; '.join(outcome['reasons'])}")
    with open(queue_path, "w", encoding="utf-8") as f:
        json.dump([], f, indent=2)
        f.write("\n")
    return result


# ---------------------------------------------------------------- GitHub

def _http_json(url, headers=None, data=None, method=None):
    req = urllib.request.Request(url, data=data,
                                 headers=headers or {},
                                 method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else {}


def parse_issue_request(issue):
    """Worker issues carry the structured request in a ```json block."""
    body = issue.get("body") or ""
    m = re.search(r"```json\s*(\{.*?\})\s*```", body, flags=re.S)
    if not m:
        return None
    try:
        request = json.loads(m.group(1))
    except ValueError:
        return None
    if not isinstance(request, dict):
        return None
    request.setdefault("request_id", f"issue-{issue.get('number')}")
    return request


def poll_issues(config=None, date=None, env=None, fetch=None):
    """Hourly: apply open maintenance-request issues, comment the
    result, close applied ones. Flagged stay open (labelled by the
    review-queue flag; dedupe stops re-commenting). No token/repo =
    clean skip. In Actions, GITHUB_TOKEN + GITHUB_REPOSITORY are
    provided automatically."""
    config = config if config is not None else load_config()
    date = date or _today()
    env = env if env is not None else os.environ
    fetch = fetch or _http_json
    token = (env.get("GITHUB_TOKEN") or "").strip()
    repo = (env.get("GITHUB_REPOSITORY") or
            config.get("github_repo") or "").strip()
    result = {"skipped": False, "applied": [], "flagged": [],
              "duplicate": 0, "log": []}
    if not token or not repo:
        result["skipped"] = True
        result["log"].append(
            "Maintenance issue poll skipped: no GitHub token/repo "
            "in this environment (in Actions both are automatic; "
            "the request form itself needs the Cloudflare worker — "
            "ACTIVATION.md). Queue-file intake still works.")
        return result
    api = f"https://api.github.com/repos/{repo}"
    headers = {"Authorization": f"Bearer {token}",
               "Accept": "application/vnd.github+json",
               "Content-Type": "application/json"}
    issues = fetch(f"{api}/issues?state=open"
                   f"&labels=maintenance-request&per_page=50",
                   headers=headers)
    if not isinstance(issues, list):
        issues = []
    for issue in issues:
        if "pull_request" in issue:
            continue
        number = issue.get("number")
        request = parse_issue_request(issue)
        if request is None:
            request = {"request_id": f"issue-{number}",
                       "client_slug": "", "changes": [],
                       "note": (issue.get("body") or "")[:500]}
        outcome = apply_request(request, config=config, date=date)
        if outcome["status"] == "duplicate":
            result["duplicate"] += 1
            continue  # already commented once; never spam the issue
        if outcome["status"] == "applied":
            comment = (f"Done — your website is updated "
                       f"({', '.join(outcome['applied'])}). "
                       f"Refresh your site to see it. Updates are "
                       f"included in your monthly maintenance.")
            result["applied"].append(outcome)
        else:
            comment = ("Thanks — this one needs Jessica's eyes "
                       "before anything changes, so your site is "
                       "unchanged for now. Why: "
                       + "; ".join(outcome["reasons"]))
            result["flagged"].append(outcome)
        result["log"].append(
            f"Maintenance issue #{number}: {outcome['status']} "
            f"({outcome['client_slug']}).")
        fetch(f"{api}/issues/{number}/comments", headers=headers,
              data=json.dumps({"body": comment}).encode(),
              method="POST")
        if outcome["status"] == "applied":
            fetch(f"{api}/issues/{number}", headers=headers,
                  data=json.dumps({"state": "closed"}).encode(),
                  method="PATCH")
    if not (result["applied"] or result["flagged"]):
        result["log"].append("Maintenance issues: none waiting.")
    return result


def main():
    ap = argparse.ArgumentParser(
        description="Maintenance website updates (never sends email)")
    ap.add_argument("--queue", action="store_true",
                    help="process maintenance_requests.json")
    ap.add_argument("--poll-issues", action="store_true",
                    help="poll GitHub maintenance-request issues")
    ap.add_argument("--request", default="",
                    help="apply one request JSON file")
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    date = args.date or None
    if args.request:
        with open(args.request, encoding="utf-8") as f:
            outcome = apply_request(json.load(f), date=date)
        print(f"{outcome['status']}: {outcome['client_slug']} "
              f"{outcome['reasons'] or outcome['applied']}")
        return 0
    if not (args.queue or args.poll_issues):
        ap.error("choose --queue, --poll-issues, or --request")
    if args.poll_issues:
        try:
            result = poll_issues(date=date)
        except Exception as exc:  # API down: say so, exit clean
            print(f"Maintenance issue poll could not check: {exc}")
            result = {"log": []}
        for line in result["log"]:
            print(line)
    if args.queue:
        result = process_queue(date=date)
        for line in result["log"]:
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
