"""Delivery after payment + monthly maintenance — the Dec 11 spec.

"The automation should maintain the website and make sure that the
clients actually get the website once they are paid." This module is
that guarantee, as far as free automation honestly goes:

  1. PAYMENT: automatic since Dec 12 — paypal_watch.py checks
     PayPal's own records (free Transaction Search API) and
     stripe_watch.py checks Stripe's (card/wallet/Cash App/Klarna/
     bank-ACH Payment Links on the invoice), hourly and in the
     daily run; a confident match from either marks paid and
     delivers with no human tap, an ambiguous one flags for
     Jessica. They share one payments log, so paying once by
     either route delivers exactly once. Each needs her keys in
     the repo secrets (ACTIVATION.md); until then, or for a flagged
     payment she identifies, one command records it:
         python delivery.py --mark-paid --business "Joe's Tacos" --amount 350
     That manual path is the fallback, not the normal path.
  2. DELIVERY (same run, automatic): the preview is turned into the
     client's final site (sales section stripped, "preview" wording
     removed) in delivered/<slug>/, a delivery email DRAFT is written
     for Jessica to approve and send (live link if delivered hosting is
     set up, otherwise the file to attach), and the tracker flips the
     client to active with the maintenance schedule started. The daily
     autopilot also clears any paid-not-delivered client it finds, so a
     paying client is never left waiting because a step was forgotten.
  3. MAINTENANCE (monthly, automatic prep): when a client's $50 month
     comes due, the run writes the maintenance invoice (her exact
     payment block) plus a send-ready draft, health-checks the delivered
     site (file present, business name/phone intact, no sales section
     left in), and advances the next due date. Jessica approves/sends.

What this cannot do, stated plainly: publish to hosting it has no
credentials for, or make content changes the client never asked for.
Hosting publish is GitHub Pages (live since Dec 12, see hosting.md);
delivered/ is what gets published, and the client already holds that
link from their first invoice.
"""

import argparse
import calendar
import datetime
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import maintenance  # noqa: E402
import tracker  # noqa: E402
from invoice import build_invoice, invoice_exists, payment_block_md, \
    pay_link, stripe_line_md  # noqa: E402
from pitch_with_site import load_config  # noqa: E402
from preview import build_preview, slugify  # noqa: E402
import preview as preview_mod  # noqa: E402

DELIVERED_DIR = os.path.join(BASE, "delivered")
DRAFTS_DIR = os.path.join(BASE, "drafts")


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


def add_month(date_iso, months=1):
    d = datetime.date.fromisoformat(date_iso)
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return datetime.date(year, month, day).isoformat()


def final_site_html(preview_html, business_name):
    """Preview HTML -> client's final site: sales sections out."""
    out = re.sub(r"<!--SALES-START-->.*?<!--SALES-END-->", "",
                 preview_html, flags=re.S)
    # Fallback for previews built before the markers existed.
    out = re.sub(r'<div class="mine">.*?</div>\s*</main>', "</main>",
                 out, flags=re.S)
    out = out.replace(f" · Preview made for {business_name}", "")
    out = out.replace("Preview made for", "Website for")
    return out


def _preview_html_for(row):
    path = row.get("preview") or ""
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read()
    slug = slugify(row.get("business", ""))
    candidate = os.path.join(preview_mod.PREVIEWS_DIR, slug, "index.html")
    if os.path.exists(candidate):
        with open(candidate, encoding="utf-8") as f:
            return f.read()
    # No preview on disk: rebuild one from the tracker row, then finalise.
    path, _ = build_preview(
        row.get("business", ""), row.get("city") or "Riverside",
        row.get("phone") or "", row.get("address") or "",
        row.get("category") or "local business", "")
    with open(path, encoding="utf-8") as f:
        return f.read()


def deliver(row, config=None, date=None):
    """Prepare the paid client's final site + delivery draft.

    Returns dict(site_path, draft_path, site_url, next_maintenance_due).
    Idempotent per client: re-running rewrites the same files.
    """
    config = config or load_config()
    date = date or _today()
    name = row.get("business", "")
    slug = slugify(name)
    final = final_site_html(_preview_html_for(row), name)
    # Updates are included: the delivered site itself carries the
    # change-request link (worker form, or prefilled email fallback).
    final = maintenance.ensure_request_block(final, config, name)
    dest_dir = os.path.join(DELIVERED_DIR, slug)
    os.makedirs(dest_dir, exist_ok=True)
    site_path = os.path.join(dest_dir, "index.html")
    with open(site_path, "w", encoding="utf-8") as f:
        f.write(final)

    base = (config.get("delivered_base_url") or "").rstrip("/")
    site_url = f"{base}/{slug}/" if base else ""
    paid_date = (row.get("paid_date") or date).strip() or date
    next_due = add_month(paid_date, 1)

    os.makedirs(DRAFTS_DIR, exist_ok=True)
    draft_path = os.path.join(DRAFTS_DIR, f"{date}-{slug}-delivery.md")
    if site_url:
        delivery_line = f"Your website is live here: {site_url}"
    else:
        delivery_line = (f"Your website is ready — the file is attached "
                         f"({site_path}). It goes live at its web address "
                         f"as soon as hosting is published; I'll send the "
                         f"link the same day.")
    draft = f"""To: {row.get('email', '')}
Subject: Your website is ready — {name}

Hi there,

Thank you — payment received. {delivery_line}

Your $50/month maintenance is running: hosting, updates and small
changes are handled for you, and I'll check the site every month.
Your next maintenance invoice ($50) will come around {next_due}.

Website updates are included in your maintenance — hours, phone,
wording, colors, a banner, new sections. Request changes anytime
here: {maintenance.request_link(config, name)}

Thanks for your business,
Jessica John-Nwankwo
Riverside, CA
"""
    with open(draft_path, "w", encoding="utf-8") as f:
        f.write(draft)

    tracker.mark_delivered(name, site_url=site_url,
                           maintenance_start=paid_date,
                           next_maintenance_due=next_due, date=date)
    return {"site_path": site_path, "draft_path": draft_path,
            "site_url": site_url, "next_maintenance_due": next_due}


def mark_paid_and_deliver(name, amount, config=None, date=None):
    """The one human tap: Jessica confirms payment, delivery prepares."""
    date = date or _today()
    row = tracker.mark_paid(name, amount, date=date)
    if row is None:
        return None
    result = deliver(row, config=config, date=date)
    result["business"] = name
    result["amount"] = amount
    return result


def health_check(row):
    """Delivered site still intact? Returns list of problems ([] = ok)."""
    problems = []
    slug = slugify(row.get("business", ""))
    path = os.path.join(DELIVERED_DIR, slug, "index.html")
    if not os.path.exists(path):
        return [f"{row.get('business')}: delivered site file missing"]
    text = open(path, encoding="utf-8").read()
    if (row.get("business") or "") not in text:
        problems.append(f"{row.get('business')}: business name missing")
    if "SALES-START" in text or "Make this website yours" in text:
        problems.append(f"{row.get('business')}: sales section still in "
                        f"the delivered site")
    phone = (row.get("phone") or "").strip()
    if phone and phone[-4:] not in text:
        problems.append(f"{row.get('business')}: phone number missing")
    return problems


def maintenance_run(config=None, date=None):
    """Monthly maintenance prep for every active client now due.

    Writes the $50 invoice + send-ready draft (exact payment block),
    health-checks the site, advances the due date. Never sends.
    Returns dict(invoices=[...], problems=[...]).
    """
    config = config or load_config()
    date = date or _today()
    invoices, problems = [], []
    for row in tracker.maintenance_due(tracker.load_tracker(), date):
        name = row.get("business", "")
        problems.extend(health_check(row))
        if invoice_exists(name, date, kind="maintenance"):
            continue
        number, md_path, html_path, total = build_invoice(
            name, config=config, date=date, kind="maintenance",
            client_email=row.get("email") or "")
        link = pay_link(config.get("paypal_me"), total)
        reference = f"{name} — monthly website maintenance"
        stripe_line = stripe_line_md(config, total)
        stripe_md = f"\n{stripe_line}\n" if stripe_line else ""
        os.makedirs(DRAFTS_DIR, exist_ok=True)
        slug = slugify(name)
        draft_path = os.path.join(
            DRAFTS_DIR, f"{date}-{slug}-maintenance-invoice.md")
        draft = f"""To: {row.get('email', '')}
Subject: Website maintenance invoice {number} — {name}

Hi there,

Your monthly website maintenance is due. Your site is hosted, checked
and kept up to date for you.

{payment_block_md(total, reference, link)}
{stripe_md}
Website updates are included in your maintenance — request changes
anytime here: {maintenance.request_link(config, name)}

The full invoice is attached ({md_path}).

Thank you,
Jessica John-Nwankwo
Riverside, CA
"""
        with open(draft_path, "w", encoding="utf-8") as f:
            f.write(draft)
        tracker.set_next_maintenance_due(
            name, add_month(row.get("next_maintenance_due") or date, 1))
        invoices.append({"business": name, "number": number,
                         "total": total, "invoice": md_path,
                         "draft": draft_path})
    # Health-check every active client monthly, due or not, is the daily
    # report's job; here we only report problems for clients we touched.
    return {"invoices": invoices, "problems": problems}


def deliver_paid_queue(config=None, date=None):
    """Clear paid-not-delivered clients (autopilot calls this daily)."""
    config = config or load_config()
    date = date or _today()
    done = []
    for row in tracker.paid_not_delivered(tracker.load_tracker()):
        result = deliver(row, config=config, date=date)
        result["business"] = row.get("business", "")
        done.append(result)
    return done


def main():
    ap = argparse.ArgumentParser(
        description="Mark paid -> deliver; monthly maintenance prep")
    ap.add_argument("--mark-paid", action="store_true")
    ap.add_argument("--business", default="")
    ap.add_argument("--amount", type=float, default=350)
    ap.add_argument("--maintenance-run", action="store_true")
    ap.add_argument("--health-check", action="store_true")
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    date = args.date or None
    if args.mark_paid:
        if not args.business:
            ap.error("--mark-paid needs --business")
        result = mark_paid_and_deliver(args.business, args.amount,
                                       date=date)
        if result is None:
            print(f"Not in tracker: {args.business}")
            return 1
        print(f"Paid ${args.amount:g} recorded for {args.business}.")
        print(f"Final site: {result['site_path']}")
        print(f"Delivery draft (approve + send): {result['draft_path']}")
        print(f"Maintenance running; next $50 due "
              f"{result['next_maintenance_due']}.")
        return 0
    if args.maintenance_run:
        result = maintenance_run(date=date)
        print(f"Maintenance invoices prepared: {len(result['invoices'])}")
        for inv in result["invoices"]:
            print(f"- {inv['business']}: {inv['number']} ${inv['total']} "
                  f"-> draft {inv['draft']}")
        for problem in result["problems"]:
            print(f"PROBLEM: {problem}")
        return 0
    if args.health_check:
        problems = []
        for row in tracker.active_clients(tracker.load_tracker()):
            problems.extend(health_check(row))
        print("\n".join(problems) if problems
              else "All active client sites healthy.")
        return 0
    ap.error("choose --mark-paid, --maintenance-run, or --health-check")


if __name__ == "__main__":
    raise SystemExit(main())
