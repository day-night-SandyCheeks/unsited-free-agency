"""Preview-site builder — the Unsited-free "pitch is the proof" piece.

For each no-website business, build a polished one-page preview site from
the business's REAL public info only (name, city, phone, address, hours,
category). Nothing is invented: no fake reviews, no fake services, no fake
photos, no invented price.

The "Make this website yours" section states Jessica's fixed price
(Dec 11): $300 for the website + $50/month maintenance. The accept
button is a plain mailto: link that opens a pre-filled email to Jessica.
No backend, no form service. Nothing is charged from the page: Jessica
sends the invoice, the owner pays it, then the final site is delivered
(delivery.py) and maintained monthly.

Usage:
    python preview.py --name "Joe's Tacos" --city Riverside \\
        --phone "+19515551234" --address "123 Main St, Riverside, CA" \\
        --category restaurant --hours "Mon-Sat 9 AM-6 PM"
    # writes previews/joes-tacos/index.html

The preview is a file until it is hosted. See hosting.md for the free
GitHub Pages path (publish the previews/ folder, then the link is live).
"""

import argparse
import html
import os
import re
import urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
PREVIEWS_DIR = os.path.join(BASE, "previews")

JESSICA_EMAIL = "jessicajohnnwankwo@gmail.com"

# Jessica's fixed price (Dec 11). Stated plainly on every preview.
WEBSITE_PRICE_USD = 300
MAINTENANCE_MONTHLY_USD = 50

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{NAME}} — {{CITY}}</title>
<meta name="description" content="{{NAME}} in {{CITY}}. {{CATEGORY_TEXT}}. Call {{PHONE}} to book.">
<style>
  body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;margin:0;color:#1f2937;line-height:1.6}
  header{background:#0f766e;color:#fff;padding:48px 20px;text-align:center}
  header h1{margin:0 0 8px;font-size:2rem}
  header p{margin:0;opacity:.92}
  .cta{display:inline-block;margin-top:18px;background:#fff;color:#0f766e;font-weight:700;
       padding:12px 22px;border-radius:999px;text-decoration:none}
  main{max-width:720px;margin:0 auto;padding:28px 20px}
  h2{color:#0f766e;margin-top:28px}
  .card{border:1px solid #e5e7eb;border-radius:12px;padding:16px 18px;margin:14px 0}
  .mine{background:#f0fdfa;border:2px solid #0f766e;border-radius:12px;padding:20px;margin:28px 0}
  .mine h2{margin-top:0}
  .pick{display:inline-block;margin:6px 8px 6px 0;padding:10px 18px;border:2px solid #0f766e;
        border-radius:999px;color:#0f766e;font-weight:700;text-decoration:none}
  .pick:hover{background:#0f766e;color:#fff}
  .note{font-size:.85rem;color:#6b7280}
  footer{background:#f3f4f6;text-align:center;padding:20px;color:#6b7280;font-size:.9rem}
</style>
</head>
<body>
<header>
  <h1>{{NAME}}</h1>
  <p>{{TAGLINE}}</p>
  <a class="cta" href="tel:{{PHONE}}">Call {{PHONE_DISPLAY}} to book</a>
</header>
<main>
  <!--SALES-START-->
  <p><strong>This website was made for {{NAME}}.</strong> Like it? It can be live
  under your name — $300 for the website, plus $50 a month maintenance
  (hosting, updates and small changes handled for you).</p>
  <!--SALES-END-->
  <h2>What we do</h2>
  <p>{{CATEGORY_TEXT}} in {{CITY}}. Call us to find out more or to book.</p>
  <div class="card">
    <strong>Visit us</strong><br>
    {{ADDRESS}}<br>
    Hours: {{HOURS}}
  </div>
  <div class="card">
    <strong>Book</strong><br>
    Call <a href="tel:{{PHONE}}">{{PHONE_DISPLAY}}</a>
  </div>
  <!--SALES-START-->
  <div class="mine">
    <h2>Make this website yours</h2>
    <p><strong>$300</strong> for the website, then <strong>$50 a month</strong>
    maintenance — hosting, updates and small changes handled for you.</p>
    <p>{{ACCEPT_PICK}}</p>
    <p class="note">Clicking only starts a conversation — nothing is charged
    here. Jessica sends the invoice, you pay it, and this site is delivered
    live under your name and maintained every month.</p>
  </div>
  <!--SALES-END-->
</main>
<footer>{{NAME}} — {{CITY}} · {{PHONE_DISPLAY}} · Preview made for {{NAME}}</footer>
</body>
</html>
"""


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return slug or "business"


def _mailto_link(label, business_name):
    subject = f"Make this website mine — {business_name}"
    body = (f"Hi Jessica,\n\nI saw the preview website you made for "
            f"{business_name} and I'd like to make it mine.\n\n"
            f"I understand it's ${WEBSITE_PRICE_USD} for the website plus "
            f"${MAINTENANCE_MONTHLY_USD} a month maintenance. "
            f"Please send the invoice.\n\n"
            f"Anything I'd change (optional): \n\nThanks!")
    href = ("mailto:" + JESSICA_EMAIL + "?subject="
            + urllib.parse.quote(subject) + "&body="
            + urllib.parse.quote(body))
    return (f'<a class="pick" href="{html.escape(href)}">'
            f"{html.escape(label)}</a>")


def build_preview(name, city, phone, address, category, hours,
                  tagline=None):
    """Build one preview site. Returns (path, slug). Uses only real info."""
    slug = slugify(name)
    category_text = (category or "local business").replace("_", " ")
    display = phone or ""
    if phone and phone.startswith("+1") and len(phone) == 12:
        display = f"({phone[2:5]}) {phone[5:8]}-{phone[8:]}"

    accept_pick = _mailto_link(
        f"Yes — make it mine (${WEBSITE_PRICE_USD} + "
        f"${MAINTENANCE_MONTHLY_USD}/mo)", name)

    out = TEMPLATE.replace("{{NAME}}", html.escape(name))
    out = out.replace("{{CITY}}", html.escape(city or "Riverside"))
    out = out.replace("{{TAGLINE}}", html.escape(
        tagline or f"Friendly {category_text} in {city or 'Riverside'}."))

    out = out.replace("{{PHONE}}", html.escape(phone or ""))
    out = out.replace("{{PHONE_DISPLAY}}", html.escape(display or "Call us"))
    out = out.replace("{{ADDRESS}}", html.escape(address or ""))
    out = out.replace("{{HOURS}}", html.escape(hours or "Call for hours"))
    out = out.replace("{{CATEGORY_TEXT}}",
                      html.escape(f"{category_text} business".capitalize()))
    out = out.replace("{{ACCEPT_PICK}}", accept_pick)

    dest = os.path.join(PREVIEWS_DIR, slug)
    os.makedirs(dest, exist_ok=True)
    path = os.path.join(dest, "index.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
    return path, slug


def main():
    ap = argparse.ArgumentParser(description="Build a preview site for a business")
    ap.add_argument("--name", required=True)
    ap.add_argument("--city", default="Riverside")
    ap.add_argument("--phone", default="")
    ap.add_argument("--address", default="")
    ap.add_argument("--category", default="local business")
    ap.add_argument("--hours", default="")
    ap.add_argument("--tagline", default="")
    args = ap.parse_args()
    path, slug = build_preview(args.name, args.city, args.phone,
                               args.address, args.category, args.hours,
                               tagline=args.tagline or None)
    print(f"PREVIEW {args.name} -> {path} (slug: {slug})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
