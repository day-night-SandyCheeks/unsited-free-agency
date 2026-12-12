"""Pitch drafts that carry the preview site — DRAFTS ONLY, never sends.

The Unsited model is "the pitch IS the proof": instead of promising a
website, the message carries the finished preview site. These drafts do
exactly that — each one links the business's own preview page.

The preview link comes from config.json `preview_base_url`. Until the
previews/ folder is published (free GitHub Pages — see hosting.md), the
draft says the preview is ready and the link goes in when it is live;
the draft NEVER contains a fake link.

The price IS in the draft — Jessica's fixed price (Dec 11): $300 for
the website + $50/month maintenance. No haggling built in, no invented
discounts. She reads and approves every draft before it sends; nothing
here sends anything, ever.

Usage:
    python pitch_with_site.py --draft            # draft for every business with a preview + email
    python pitch_with_site.py --draft --business "Joe's Tacos"
    python pitch_with_site.py --whatsapp --business "Joe's Tacos"   # WhatsApp version
"""

import argparse
import datetime
import json
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DRAFTS_DIR = os.path.join(BASE, "drafts")
CONFIG_PATH = os.path.join(BASE, "config.json")
PREVIEWS_DIR = os.path.join(BASE, "previews")

sys.path.insert(0, BASE)
from finder import load_businesses  # noqa: E402  (pack-local finder)

# The pack is standalone: businesses.csv lives in this folder. The Dec 8
# website_builder list is only a fallback if this one is still empty.
BUSINESSES_CSV = os.path.join(BASE, "businesses.csv")
LEGACY_BUSINESSES_CSV = os.path.join(
    os.path.dirname(BASE), "dentist-ai-agent-dec8", "website_builder",
    "businesses.csv")


def businesses_path():
    if load_businesses(BUSINESSES_CSV):
        return BUSINESSES_CSV
    if os.path.exists(LEGACY_BUSINESSES_CSV):
        return LEGACY_BUSINESSES_CSV
    return BUSINESSES_CSV


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return slug or "business"


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def preview_link(business, config):
    """Live link if published, else a placeholder note (never a fake link)."""
    slug = slugify(business.get("name", "business"))
    base = (config.get("preview_base_url") or "").rstrip("/")
    if base:
        return f"{base}/{slug}/"
    return None


def preview_path(business):
    slug = slugify(business.get("name", "business"))
    return os.path.join(PREVIEWS_DIR, slug, "index.html")


def has_preview(business):
    return os.path.exists(preview_path(business))


def email_subject(business):
    return f"I built you a website — {business.get('name', 'your business')}"


def email_body(business, link):
    name = business.get("name", "your business")
    category = (business.get("category") or "local business").replace("_", " ")
    city = business.get("city") or "Riverside"
    link_line = (f"Here it is: {link}\n\n"
                 if link else
                 "The preview is ready — I'll send you the link as soon as "
                 "it's published (today).\n\n")
    return f"""Hi there,

I was looking for {name} online and noticed you don't have a website yet —
so new customers in {city} can't find you, see what you do, or book with you.

So I built you one. It's a preview of what your site would look like, made
for your {category} business:

{link_line}It's already got your name, your hours, your phone number and a
button to call or book. If you like it, it can be live under your name:
$300 for the website, plus $50 a month maintenance — hosting, updates
and small changes handled for you. I send the invoice, you pay it, and
the site is delivered live and maintained every month. Nothing is
charged and nothing is agreed until we've talked.

Want it? Just reply to this email and I'll send the invoice.

Thanks for your time,
Jessica John-Nwankwo
Riverside, CA
"""


def whatsapp_body(business, link):
    name = business.get("name", "your business")
    city = business.get("city") or "Riverside"
    link_line = f"Here it is: {link}" if link else "The preview is ready — link coming today."
    return (f"Hi! I'm Jessica from Riverside. I noticed {name} doesn't have "
            f"a website yet, so I built you a preview of what yours could "
            f"look like. {link_line} If you like it, it's $300 for the "
            f"website plus $50 a month maintenance, delivered live once "
            f"the invoice is paid. No pressure at all, just wanted you "
            f"to see it.")


def draft_email(business, config, date=None):
    date = date or _today()
    slug = slugify(business.get("name", "business"))
    os.makedirs(DRAFTS_DIR, exist_ok=True)
    path = os.path.join(DRAFTS_DIR, f"{date}-{slug}-with-site.md")
    link = preview_link(business, config)
    text = (f"To: {business.get('email', '')}\n"
            f"Subject: {email_subject(business)}\n\n"
            f"{email_body(business, link)}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def draft_whatsapp(business, config, date=None):
    date = date or _today()
    slug = slugify(business.get("name", "business"))
    os.makedirs(DRAFTS_DIR, exist_ok=True)
    path = os.path.join(DRAFTS_DIR, f"{date}-{slug}-whatsapp.md")
    link = preview_link(business, config)
    text = f"WhatsApp draft for {business.get('name', '')} ({business.get('phone', '')})\n\n"
    text += whatsapp_body(business, link)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


def draft_for_businesses(businesses, config, only_name=None, whatsapp=False,
                         date=None):
    made = []
    for b in businesses:
        if only_name and b.get("name") != only_name:
            continue
        if (b.get("status") or "").strip().lower() != "new":
            continue
        if not has_preview(b):
            continue
        if whatsapp:
            if not (b.get("phone") or "").strip():
                continue
            path = draft_whatsapp(b, config, date)
        else:
            if not (b.get("email") or "").strip():
                continue
            path = draft_email(b, config, date)
        made.append((b, path))
    return made


def main():
    ap = argparse.ArgumentParser(description="Pitch drafts carrying the preview site (never sends)")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--whatsapp", action="store_true")
    ap.add_argument("--business", default="")
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    if not args.draft and not args.whatsapp:
        ap.error("choose --draft or --whatsapp")

    businesses = load_businesses(businesses_path())
    config = load_config()
    date = args.date or _today()
    made = draft_for_businesses(businesses, config,
                                only_name=args.business or None,
                                whatsapp=args.whatsapp, date=date)
    if not made:
        print("No businesses with a preview ready to pitch. "
              "Run autopilot.py --dry-run or preview.py first.")
        return 0
    for b, path in made:
        print(f"DRAFT {b.get('name')} -> {path}")
    print(f"{len(made)} draft(s) written. Read each one, fix it in your own "
          f"words, send it yourself. Nothing here sends anything.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
