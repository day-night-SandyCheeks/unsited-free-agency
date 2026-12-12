"""Invoice generator — built in, Jessica's exact payment block (Dec 11).

Every invoice carries her wording verbatim, with the amount and the
client/project filled in:

    Pay securely with Paypal: Pay online here
    Amount due: $[Amount] USD
    Reference: [Client / Project Name]

"Pay online here" is the link, pointing at PayPal.me/CJohnNwankwo with
the amount filled in (e.g. https://paypal.me/CJohnNwankwo/350), so the
owner can pay from the invoice alone. Payment method: PayPal.me/
CJohnNwankwo — that is all Jessica had to provide.

Fixed price (Dec 11): $300 website + $50/month maintenance. The first
invoice is $350 (build + first month maintenance); each monthly
maintenance invoice after that is $50 (kind="maintenance").

The monthly maintenance invoice also carries one plain line:
website updates are included, request changes anytime at the
client's request link (the free Cloudflare Worker form once Jessica
deploys it — config maintenance_request_url; until then the line
says reply to the email). Her exact payment block is unchanged.

Stripe (Dec 12): when Jessica's Stripe Payment Links are in config
(stripe_payment_link_350 / stripe_payment_link_50), every invoice
also offers paying by card, Apple Pay, Google Pay, Cash App,
Klarna, or bank (ACH) at that link — both ways to pay, plainly.
Her exact PayPal block above stays unchanged. Empty links =
invoices look exactly as before. stripe_watch.py then detects the
Stripe payment and delivers automatically, same as PayPal.

The autopilot writes the first invoice automatically for any business
marked closed, and a $50 invoice automatically when a client's monthly
maintenance comes due. The first invoice also carries one plain line
telling the client their finished website goes live at their delivered
URL once payment clears (delivered_base_url + their slug) — so the
client already has the link before paying and no post-payment email is
needed. Run one by hand:

    python invoice.py --business "Joe's Tacos" --email owner@example.com
    python invoice.py --business "Joe's Tacos" --maintenance

Writes invoices/INV-YYYY-NNNN-DATE-<slug>.md and .html (open the .html
in a browser, print to PDF). Numbers run in one sequence per year.
Nothing here sends anything — Jessica approves and sends each invoice.
PayPal and Stripe both take a fee, so the amount that lands is a
little under the invoice total (Stripe bank/ACH is the smallest:
0.8% capped at $5 — see README fee math).
"""

import argparse
import datetime
import html as html_lib
import os
import re

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE, "config.json")
INVOICES_DIR = os.path.join(BASE, "invoices")

DEFAULT_PAYPAL_ME = "https://paypal.me/CJohnNwankwo"
WEBSITE_PRICE_USD = 300
MAINTENANCE_MONTHLY_USD = 50


def load_config():
    if os.path.exists(CONFIG_PATH):
        import json
        with open(CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return slug or "business"


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


def next_invoice_number(invoices_dir=None, year=None):
    """Next sequential number for the year: INV-YYYY-NNNN."""
    invoices_dir = invoices_dir or INVOICES_DIR
    year = year or datetime.date.today().year
    highest = 0
    if os.path.isdir(invoices_dir):
        for name in os.listdir(invoices_dir):
            m = re.match(rf"INV-{year}-(\d+)", name)
            if m:
                highest = max(highest, int(m.group(1)))
    return f"INV-{year}-{highest + 1:04d}"


def invoice_exists(business, date=None, invoices_dir=None, kind="build"):
    """True if an invoice of this kind was already written for this
    business on this date (the autopilot never double-invoices)."""
    invoices_dir = invoices_dir or INVOICES_DIR
    slug = slugify(business)
    suffix = f"-{slug}-maintenance.md" if kind == "maintenance" \
        else f"-{slug}.md"
    if not os.path.isdir(invoices_dir):
        return False
    for name in os.listdir(invoices_dir):
        if name.endswith(suffix) and (date is None or date in name):
            if kind == "build" and name.endswith("-maintenance.md"):
                continue
            return True
    return False


def pay_link(paypal_me, total):
    """PayPal.me link with the amount filled in, e.g. .../CJohnNwankwo/350."""
    base = (paypal_me or DEFAULT_PAYPAL_ME).rstrip("/")
    return f"{base}/{int(total)}"


def payment_block_md(total, reference, link):
    """Jessica's exact invoice payment wording, filled in (markdown)."""
    return (f"Pay securely with Paypal: [Pay online here]({link})\n"
            f"Amount due: ${int(total)} USD\n"
            f"Reference: {reference}")


def payment_block_html(total, reference, link):
    """Jessica's exact invoice payment wording, filled in (HTML)."""
    return (f'Pay securely with Paypal: '
            f'<a href="{html_lib.escape(link)}">Pay online here</a><br>\n'
            f"Amount due: ${int(total)} USD<br>\n"
            f"Reference: {html_lib.escape(reference)}")


def stripe_link(config, total):
    """Jessica's Stripe Payment Link for this amount, or "" until
    she creates the links and they land in config (never invent
    one). Keys are stripe_payment_link_350 / stripe_payment_link_50."""
    return ((config or {}).get(f"stripe_payment_link_{int(total)}")
            or "").strip()


def stripe_line_md(config, total):
    """One plain line offering the Stripe way to pay (card, wallets,
    Cash App, Klarna, bank/ACH), or "" when not configured — then
    the invoice looks exactly as it did before Stripe."""
    link = stripe_link(config, total)
    if not link:
        return ""
    return ("Or pay by card, Apple Pay, Google Pay, Cash App, "
            f"Klarna, or bank (ACH) here: {link}")


def stripe_line_html(config, total):
    link = stripe_link(config, total)
    if not link:
        return ""
    return ('<p>Or pay by card, Apple Pay, Google Pay, Cash App, '
            f'Klarna, or bank (ACH) here: '
            f'<a href="{html_lib.escape(link)}">{html_lib.escape(link)}</a></p>\n')


def delivered_url(config, business):
    """The client's finished-site URL, or "" if delivered hosting is
    not configured yet (never invent a link)."""
    base = ((config or {}).get("delivered_base_url") or "").rstrip("/")
    return f"{base}/{slugify(business)}/" if base else ""


def delivered_line_md(config, business):
    """One plain line on the first invoice: where the finished site
    goes live once payment clears. "" when hosting is not set up."""
    url = delivered_url(config, business)
    if not url:
        return ""
    return (f"Once your payment clears, your finished website goes "
            f"live here: {url}")


def request_url(config, business):
    """Client's maintenance change-request form URL, or "" until the
    free Cloudflare Worker is deployed (fallback: reply by email)."""
    base = ((config or {}).get("maintenance_request_url") or "").strip()
    if not base:
        return ""
    sep = "&" if "?" in base else "?"
    return f"{base.rstrip('/')}{sep}client={slugify(business)}"


def updates_line_md(config, business):
    """One plain line on the maintenance invoice: updates included."""
    url = request_url(config, business)
    if url:
        return ("Website updates are included in your maintenance — "
                f"request changes anytime here: {url}")
    return ("Website updates are included in your maintenance — "
            "reply to this email with the changes you'd like and "
            "they'll be made for you.")


def build_invoice(business, config=None, date=None, build_usd=None,
                  hosting_usd=None, maintenance_usd=None, kind="build",
                  reference=None, client_email="", client_address="",
                  invoices_dir=None):
    """Write the .md and .html invoice. Returns (number, md, html, total).

    kind="build": $300 website + $50 first month maintenance = $350.
    kind="maintenance": the monthly $50 maintenance invoice.
    hosting_usd is accepted as a legacy alias for maintenance_usd.
    """
    config = config or load_config()
    date = date or _today()
    if build_usd is None:
        build_usd = int(config.get("invoice_build_usd")
                        or config.get("website_price_usd")
                        or WEBSITE_PRICE_USD)
    if maintenance_usd is None:
        maintenance_usd = hosting_usd
    if maintenance_usd is None:
        maintenance_usd = int(config.get("invoice_maintenance_usd")
                              or config.get("maintenance_monthly_usd")
                              or config.get("invoice_hosting_usd")
                              or MAINTENANCE_MONTHLY_USD)
    build_usd, maintenance_usd = int(build_usd), int(maintenance_usd)
    if kind == "maintenance":
        total = maintenance_usd
        default_reference = f"{business} — monthly website maintenance"
        line_items = [("Website maintenance — hosting, updates and "
                       "small changes, one month", maintenance_usd)]
    else:
        total = build_usd + maintenance_usd
        default_reference = (f"{business} — website build + first month "
                             f"maintenance")
        line_items = [
            ("Website build — your site, delivered live under your name "
             "once this invoice is paid", build_usd),
            ("Website maintenance — first month (hosting, updates and "
             "small changes)", maintenance_usd),
        ]
    reference = reference or default_reference
    due_days = int(config.get("invoice_due_days") or 14)
    paypal_me = config.get("paypal_me") or DEFAULT_PAYPAL_ME
    link = pay_link(paypal_me, total)

    issued = datetime.date.fromisoformat(date)
    due = issued + datetime.timedelta(days=due_days)
    number = next_invoice_number(invoices_dir, year=issued.year)
    slug = slugify(business)

    invoices_dir = invoices_dir or INVOICES_DIR
    os.makedirs(invoices_dir, exist_ok=True)
    stem = f"{number}-{date}-{slug}" + \
        ("-maintenance" if kind == "maintenance" else "")
    md_path = os.path.join(invoices_dir, f"{stem}.md")
    html_path = os.path.join(invoices_dir, f"{stem}.html")

    md_rows = "\n".join(
        f"| {desc} | 1 | ${amt} | ${amt} |" for desc, amt in line_items)
    # First invoice only: the client gets their finished-site link
    # before paying, so delivery needs no post-payment email. Her
    # exact payment block above/below is unchanged.
    live_line = delivered_line_md(config, business) \
        if kind == "build" else ""
    live_md = f"\n{live_line}\n" if live_line else ""
    live_html = (f"<p>{html_lib.escape(live_line)}</p>\n"
                 if live_line else "")
    # Maintenance invoice only: updates are included, here is where
    # to ask. Exact payment block unchanged.
    updates_line = updates_line_md(config, business) \
        if kind == "maintenance" else ""
    updates_md = f"\n{updates_line}\n" if updates_line else ""
    updates_html = (f"<p>{html_lib.escape(updates_line)}</p>\n"
                    if updates_line else "")
    # Both ways to pay, plainly, when her Stripe links are in config:
    # her exact PayPal block first, then the Stripe line. Empty
    # config = no Stripe line, invoice unchanged.
    stripe_line = stripe_line_md(config, total)
    stripe_md = f"\n{stripe_line}\n" if stripe_line else ""
    stripe_html = stripe_line_html(config, total)
    md = f"""# INVOICE {number}

**From:** Jessica John-Nwankwo — Riverside, CA
jessicajohnnwankwo@gmail.com

**Bill to:** {business}
{client_email}
{client_address}

**Invoice date:** {issued.strftime('%B %d, %Y')}
**Payment due:** {due.strftime('%B %d, %Y')} ({due_days} days)

## What this is for

| Description | Qty | Rate | Amount |
|---|---|---|---|
{md_rows}
| **Total due** | | | **${total}** |

## How to pay

{payment_block_md(total, reference, link)}
{stripe_md}{live_md}{updates_md}
Thank you for your business — Jessica
"""

    html_rows = "\n".join(
        f"<tr><td>{html_lib.escape(desc)}</td><td>1</td>"
        f"<td>${amt}</td><td>${amt}</td></tr>"
        for desc, amt in line_items)
    html_doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Invoice {number} — {html_lib.escape(business)}</title>
<style>
body {{ font-family: Arial, Helvetica, sans-serif; max-width: 640px;
  margin: 40px auto; padding: 0 20px; color: #111; }}
h1 {{ font-size: 26px; }} h2 {{ font-size: 16px; margin-top: 28px; }}
table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
th, td {{ text-align: left; padding: 8px; border-bottom: 1px solid #ccc; }}
td:last-child, th:last-child {{ text-align: right; }}
.total td {{ font-weight: bold; border-top: 2px solid #111; }}
.pay {{ background: #f2f2f2; padding: 14px; margin-top: 24px; line-height: 1.7; }}
.pay a {{ font-size: 17px; }}
</style></head><body>
<h1>INVOICE {number}</h1>
<p><strong>From:</strong> Jessica John-Nwankwo — Riverside, CA<br>
jessicajohnnwankwo@gmail.com</p>
<p><strong>Bill to:</strong> {html_lib.escape(business)}<br>{html_lib.escape(client_email)}<br>{html_lib.escape(client_address)}</p>
<p><strong>Invoice date:</strong> {issued.strftime('%B %d, %Y')}<br>
<strong>Payment due:</strong> {due.strftime('%B %d, %Y')} ({due_days} days)</p>
<h2>What this is for</h2>
<table>
<tr><th>Description</th><th>Qty</th><th>Rate</th><th>Amount</th></tr>
{html_rows}
<tr class="total"><td colspan="3">Total due</td><td>${total}</td></tr>
</table>
<div class="pay">{payment_block_html(total, reference, link)}</div>
{stripe_html}{live_html}{updates_html}<p>Thank you for your business — Jessica</p>
</body></html>
"""
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_doc)
    return number, md_path, html_path, total


def main():
    ap = argparse.ArgumentParser(
        description="Write an invoice (never sends; Jessica approves/sends)")
    ap.add_argument("--business", required=True)
    ap.add_argument("--email", default="")
    ap.add_argument("--address", default="")
    ap.add_argument("--maintenance", action="store_true",
                    help="monthly $50 maintenance invoice instead of $350")
    ap.add_argument("--build", type=int, default=None,
                    help="website amount (default 300)")
    ap.add_argument("--maintenance-amount", type=int, default=None,
                    help="maintenance amount (default 50)")
    ap.add_argument("--hosting", type=int, default=None,
                    help="legacy alias for --maintenance-amount")
    ap.add_argument("--reference", default="",
                    help="Reference line (default: business + project)")
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    number, md_path, html_path, total = build_invoice(
        args.business, date=args.date or None, build_usd=args.build,
        maintenance_usd=(args.maintenance_amount
                         if args.maintenance_amount is not None
                         else args.hosting),
        kind="maintenance" if args.maintenance else "build",
        reference=args.reference or None,
        client_email=args.email, client_address=args.address)
    print(f"Invoice {number} for {args.business}: ${total} due.")
    print(f"  {md_path}")
    print(f"  {html_path}  (open in a browser, print to PDF)")
    print("Send it yourself. Nothing here sends anything.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
