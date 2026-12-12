"""Daily autopilot — the Unsited-free website agency, Jessica's Dec 11 specs.

Throughput, exactly as she set it: 300 businesses a day is the TARGET,
5 a day is only the daily MINIMUM, and there is no maximum — the run
processes however many new businesses the list actually has, unlimited
if the list allows, until the cumulative target list of 1,800 clients
(config target_clients) is reached. The code is not the ceiling
(1,800 previews build in under a second); the list, her review time,
and Gmail are. The daily report says plainly which one bound today.

Each run, in order:
  1. FIND/RANK: load businesses.csv (finder.py fills it), rank best
     first — email-addressable businesses first, always.
  2. BUILD: preview site for every new business available (no cap),
     fixed price $300 + $50/month maintenance on the page.
  3. PITCH: a pitch DRAFT per built business that has an email, plus
     drafts for older previews that gained an email since. Drafts only
     — Jessica reads, approves, and sends each one herself.
  3b. AUTO-CHECK (autocheck.py): every draft from steps 3-7 is checked
     before it reaches her — name match, placeholders, exact
     $300 + $50/month price, invoice wording + PayPal link, preview
     link real-or-absent, recipient, already-pitched/opted-out dedupe,
     invented claims, length, duplicated paragraphs. The review queue
     splits PASSED (batch-approve in one decision) from FLAGGED (exact
     failed check named; she reviews only these). Passing never sends
     anything — approval and sending stay hers.
  4. FOLLOW-UP: one follow-up draft if no reply after 3 days.
  5. INVOICE: a business marked closed gets its $350 invoice (her exact
     payment block, PayPal.me/CJohnNwankwo) written automatically.
  6. DELIVER: the payment watchers check PayPal's own records
     (paypal_watch.py) and Stripe's (stripe_watch.py — card, Apple
     Pay, Google Pay, Cash App, Klarna, bank/ACH via the Payment
     Links on each invoice) for client payments and, on a confident
     match from either, mark paid + publish the finished site
     automatically — the client already has the link from their
     invoice, so no post-payment email and no mark-paid tap. They
     share one payments log, so paying once by either route
     delivers exactly once. Ambiguous payments flag in the review
     queue, never guessed. Until Jessica adds her PayPal/Stripe
     keys (ACTIVATION.md) each watcher skips cleanly and manual
     mark-paid is the fallback. Any
     client marked paid but not yet delivered also gets the final
     site + delivery draft prepared (delivery.py).
  7. MAINTAIN: active clients whose $50 month is due get the monthly
     invoice + draft prepared and their site health-checked.
  8. STOP new outreach for the day after 3 closed (her Dec 8 rule;
     delivery and maintenance above still run).
  9. Daily report: built / drafted / contactable / phone-only, target
     vs minimum vs actual, review-queue size, invoices, deliveries,
     maintenance, problems.

Nothing here sends an email, a message, or a call. Nothing contacts a
business. The only outputs are files for Jessica to approve.

Usage:
    python autopilot.py --run          # the daily run (drafts only)
    python autopilot.py --dry-run      # same thing; nothing ever sends
    python autopilot.py --max-new 50   # optional manual cap for one run
"""

import argparse
import datetime
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import autocheck  # noqa: E402
import delivery  # noqa: E402
import paypal_watch  # noqa: E402
import stripe_watch  # noqa: E402
import tracker  # noqa: E402
from finder import contactable, load_businesses  # noqa: E402
from invoice import build_invoice, invoice_exists  # noqa: E402
from pitch_with_site import (businesses_path, draft_email, has_preview,  # noqa: E402
                             load_config, preview_link)
from preview import build_preview  # noqa: E402
from score import rank_businesses  # noqa: E402

REPORTS_DIR = os.path.join(BASE, "daily-reports")
DRAFTS_DIR = os.path.join(BASE, "drafts")

DAILY_TARGET = 300
DAILY_MINIMUM = 5
TARGET_CLIENTS = 1800
FOLLOWUP_DAYS = 3
MAX_FOLLOWUPS = 1
DAILY_CLOSED_STOP = 3


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


def followup_body(business, link):
    name = business.get("name") or business.get("business") \
        or "your business"
    link_line = (f"Here's the preview again: {link}\n\n"
                 if link else
                 "The preview is ready — happy to send the link over.\n\n")
    return f"""Hi there,

Just following up on my note about {name} — I built a preview of what your
website could look like, and I wanted to make sure you saw it.

{link_line}If you like it, it's $300 for the website plus $50 a month
maintenance — hosting, updates and small changes handled for you. I send
the invoice, you pay it, and the site is delivered live and maintained
every month. If it's not for you, no worries at all, just let me know
and I won't follow up again.

Thanks,
Jessica John-Nwankwo
Riverside, CA
"""


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") \
        or "business"


def write_followup_draft(business, config, date):
    slug = _slug(business.get("business", "business"))
    os.makedirs(DRAFTS_DIR, exist_ok=True)
    path = os.path.join(DRAFTS_DIR, f"{date}-{slug}-followup.md")
    base = (config.get("preview_base_url") or "").rstrip("/")
    link = f"{base}/{slug}/" if base else None
    text = (f"To: {business.get('email', '')}\n"
            f"Subject: Following up — your website preview for "
            f"{business.get('business', 'your business')}\n\n"
            f"{followup_body(business, link)}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def write_review_queue(passed, flagged, date):
    """Today's drafts split by the auto-checker: batch-approve the
    passed set in one decision, eyeball only the flagged ones."""
    os.makedirs(DRAFTS_DIR, exist_ok=True)
    path = os.path.join(DRAFTS_DIR, f"REVIEW-QUEUE-{date}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(autocheck.render_review_queue(passed, flagged, date))
    return path


def auto_check_drafts(pitched, followups, invoices, deliveries,
                      maintenance, rows_before, config):
    """Run every draft the run produced through autocheck.py.

    State checks read the pre-run tracker snapshot (rows_before), so
    marks this run itself made — follow-up counted, delivery flipped
    to active — do not self-flag. A business built and pitched today
    is not in the snapshot yet; it is new by construction (the run
    only pitches status=new, never-pitched businesses), so its row is
    synthesized as new. An older business that was opted out / closed
    in the tracker IS in the snapshot and gets flagged, which is the
    safety net working.
    """
    rows_by_name = {r.get("business"): r for r in rows_before}

    def row_for(name, business=None):
        row = rows_by_name.get(name)
        if row is None and business is not None:
            row = {"business": name, "outcome": "new",
                   "pitch_sent": "", "followups": "0",
                   "email": business.get("email", "")}
        return row

    items = []
    for b, draft in pitched:
        items.append({
            "kind": "pitch", "business": b.get("name"),
            "text": _read(draft), "path": draft,
            "email": b.get("email", ""), "phone": b.get("phone", ""),
            "category": b.get("category") or "business",
            "city": b.get("city") or "",
            "tracker_row": row_for(b.get("name"), b)})
    for r, draft in followups:
        items.append({
            "kind": "followup", "business": r.get("business"),
            "text": _read(draft), "path": draft,
            "email": r.get("email", ""), "phone": r.get("phone", ""),
            "category": r.get("category") or "business",
            "city": r.get("city") or "",
            "tracker_row": row_for(r.get("business"))})
    for name, number, total, md_path in invoices:
        row = row_for(name) or {}
        items.append({
            "kind": "invoice", "invoice_kind": "build",
            "business": name,
            "text": _read(md_path), "path": md_path,
            "email": row.get("email", ""),
            "category": row.get("category") or "business",
            "city": row.get("city") or "",
            "expected_total": total,
            "tracker_row": row_for(name)})
    for d in deliveries:
        row = row_for(d["business"]) or {}
        items.append({
            "kind": "delivery", "business": d["business"],
            "text": _read(d["draft_path"]), "path": d["draft_path"],
            "email": row.get("email", ""),
            "category": row.get("category") or "business",
            "city": row.get("city") or "",
            "site_path": d["site_path"],
            "tracker_row": row_for(d["business"])})
    for inv in maintenance["invoices"]:
        row = row_for(inv["business"]) or {}
        items.append({
            "kind": "maintenance", "business": inv["business"],
            "text": _read(inv["draft"]), "path": inv["draft"],
            "invoice_text": _read(inv["invoice"]),
            "invoice_path": inv["invoice"],
            "email": row.get("email", ""),
            "category": row.get("category") or "business",
            "city": row.get("city") or "",
            "expected_total": inv["total"],
            "tracker_row": row_for(inv["business"])})
    return autocheck.check_batch(items, config)


def run(date=None, max_new=None, dry_run=True):
    date = date or _today()
    config = load_config()
    target = int(config.get("daily_target_businesses") or DAILY_TARGET)
    minimum = int(config.get("daily_minimum_businesses") or DAILY_MINIMUM)
    target_clients = int(config.get("target_clients") or TARGET_CLIENTS)
    if max_new is None:
        cfg_max = config.get("max_new_per_day")
        max_new = int(cfg_max) if cfg_max is not None else None  # unlimited
    closed_stop = int(config.get("daily_closed_stop")
                      or DAILY_CLOSED_STOP)

    businesses = load_businesses(businesses_path())
    rows_before = tracker.load_tracker()
    closed = tracker.closed_today(rows_before, date)
    room = max(0, target_clients - len(rows_before))

    # 1-2. Rank + build. No cap unless one was explicitly passed; the
    # only stops are the 1,800-client target and 3-closed-today.
    ranked = rank_businesses(
        [b for b in businesses
         if (b.get("status") or "").strip().lower() == "new"])
    available_new = [b for b in ranked if not has_preview(b)]
    built = []
    for b in available_new:
        if closed >= closed_stop:
            break
        if len(built) >= room:
            break
        if max_new is not None and len(built) >= max_new:
            break
        path, slug = build_preview(
            b.get("name", ""), b.get("city") or "Riverside",
            b.get("phone") or "", b.get("address") or "",
            b.get("category") or "local business",
            b.get("hours") or "")
        link = preview_link(b, config)
        built.append((b, path, link or ""))
    tracker.upsert_many(built, date=date)
    built = [(b, path) for b, path, _ in built]

    # 3. Pitch drafts: today's builds + older previews with an email,
    # never twice for the same business.
    pitched_names = {r.get("business") for r in tracker.load_tracker()
                     if (r.get("pitch_sent") or "").strip()}
    pitched = []
    candidates = [b for b, _ in built] + [
        b for b in businesses
        if (b.get("status") or "").strip().lower() == "new"
        and has_preview(b)]
    for b in candidates:
        if b.get("name") in pitched_names:
            continue
        if not (b.get("email") or "").strip():
            continue
        draft = draft_email(b, config, date)
        pitched.append((b, draft))
        pitched_names.add(b.get("name"))

    # 4. Follow-ups.
    followups = []
    for r in tracker.needs_followup(tracker.load_tracker(), date,
                                    FOLLOWUP_DAYS, MAX_FOLLOWUPS):
        draft = write_followup_draft(r, config, date)
        tracker.mark_followup(r.get("business"), date)
        followups.append((r, draft))

    # 5. First invoices for businesses closed today ($350, exact block).
    invoices = []
    for r in tracker.load_tracker():
        if (r.get("outcome") or "") != "closed":
            continue
        if (r.get("last_contact") or "") != date:
            continue
        if invoice_exists(r.get("business"), date):
            continue
        number, md_path, html_path, total = build_invoice(
            r.get("business"), config=config, date=date,
            client_email=r.get("email") or "")
        invoices.append((r.get("business"), number, total, md_path))

    # 6. PAYMENTS + DELIVER: both watchers first (confident PayPal
    # or Stripe match -> marked paid + finished site published
    # automatically; ambiguous -> review-queue flag, never guessed;
    # no keys yet -> that watcher skips cleanly; one watcher failing
    # never blocks the other). They share one payments log, so a
    # client paying once by either route delivers exactly once.
    # Then clear anyone paid-not-delivered (manual mark-paid path)
    # so a paying client is never left waiting.
    payments = {"skipped": False, "delivered": [], "maintenance": [],
                "flagged": [], "ignored": 0, "already_seen": 0,
                "log": []}
    for label, watcher in (("PayPal", paypal_watch),
                           ("Stripe", stripe_watch)):
        try:
            got = watcher.watch(config=config, date=date)
        except Exception as exc:
            got = {"skipped": False, "delivered": [],
                   "maintenance": [], "flagged": [], "ignored": 0,
                   "already_seen": 0,
                   "log": [f"{label} watcher could not check: {exc} "
                           f"— nothing delivered or marked paid "
                           f"from {label}; manual mark-paid still "
                           f"works."]}
        for key in ("delivered", "maintenance", "flagged", "log"):
            payments[key].extend(got.get(key) or [])
        payments["ignored"] += got.get("ignored") or 0
        payments["already_seen"] += got.get("already_seen") or 0
    deliveries = delivery.deliver_paid_queue(config=config, date=date)

    # 7. Monthly maintenance invoices + health checks.
    maintenance = delivery.maintenance_run(config=config, date=date)

    # 7b. AUTO-CHECK every draft before it reaches Jessica, then write
    # the split review queue: PASSED batch-approve in one decision,
    # FLAGGED (exact failed check named) are the only ones she reads.
    # Passing never sends anything.
    passed, flagged = auto_check_drafts(
        pitched, followups, invoices, deliveries, maintenance,
        rows_before, config)
    review_queue = (write_review_queue(passed, flagged, date)
                    if passed or flagged else "")

    # 8. Report — target/minimum/actual and what actually bound today.
    counts = tracker.summary(tracker.load_tracker())
    phone_only = len(built) - len(contactable([b for b, _ in built]))
    if len(built) >= target:
        bound = f"target met ({target}/day)"
    elif room == 0:
        bound = f"1,800-client target list reached ({target_clients})"
    elif closed >= closed_stop:
        bound = f"stopped after {closed_stop} closed today (her rule)"
    elif len(available_new) < minimum:
        bound = ("THE LIST — fewer than the 5/day minimum of new "
                 "businesses were available; finder.py needs to run / "
                 "the list needs seeding")
    elif len(available_new) < target:
        bound = ("THE LIST — every available new business was processed; "
                 "300/day needs 300 new rows a day in businesses.csv")
    else:
        bound = "manual --max-new cap"
    os.makedirs(REPORTS_DIR, exist_ok=True)
    report = os.path.join(REPORTS_DIR, f"daily-report-{date}.md")
    lines = [f"# Website agency daily run — {date}\n",
             f"Mode: {'dry-run' if dry_run else 'run'} "
             f"(drafts only, nothing sends either way)\n",
             f"Previews built today: {len(built)} "
             f"(target {target}/day, minimum {minimum}/day, no maximum)\n",
             f"What bound today: {bound}\n",
             f"Pitch drafts written: {len(pitched)}\n",
             f"Auto-check: {len(passed)} drafts PASSED every check "
             f"(batch-approve in one decision), {len(flagged)} "
             f"FLAGGED for her eyes (1-2 min each, roughly "
             f"{len(flagged)}-{2 * len(flagged)} min) — review queue: "
             f"{review_queue or 'none'}\n",
             f"Built but phone-only (no email to pitch): {phone_only}\n",
             f"Follow-up drafts: {len(followups)}\n",
             f"Closed today: {closed} (stop at {closed_stop})\n",
             f"Tracker total: {sum(counts.values())} of "
             f"{target_clients} target clients — {counts}\n"]
    for b, path in built:
        lines.append(f"- built: {b.get('name')} -> {path}")
    for b, path in pitched:
        lines.append(f"- draft: {b.get('name')} -> {path}")
    for r, path in followups:
        lines.append(f"- follow-up: {r.get('business')} -> {path}")
    lines.append(f"\nInvoices written: {len(invoices)}")
    for name, number, total, path in invoices:
        lines.append(f"- {name}: {number}, ${total} -> {path}")
    lines.append(f"\nPayments (PayPal + Stripe watchers): "
                 f"{len(payments['delivered'])} delivered "
                 f"automatically, {len(payments['maintenance'])} "
                 f"maintenance matched, {len(payments['flagged'])} "
                 f"flagged for Jessica (never guessed)")
    for line in payments["log"]:
        lines.append(f"- {line}")
    lines.append(f"\nDeliveries prepared (paid clients): {len(deliveries)}")
    for d in deliveries:
        lines.append(f"- {d['business']}: site {d['site_path']}, "
                     f"draft {d['draft_path']}")
    lines.append(f"\nMaintenance invoices prepared: "
                 f"{len(maintenance['invoices'])}")
    for inv in maintenance["invoices"]:
        lines.append(f"- {inv['business']}: {inv['number']} "
                     f"${inv['total']} -> draft {inv['draft']}")
    for problem in maintenance["problems"]:
        lines.append(f"- PROBLEM: {problem}")
    lines.append(f"\nAuto-check flagged drafts: {len(flagged)}")
    for entry in flagged:
        lines.append(
            f"- FLAGGED [{entry.get('kind')}] {entry.get('business')} "
            f"-> {entry.get('path')}")
        for failure in entry["failures"]:
            lines.append(f"  - FAILED {failure}")
    lines.append("\nNext: batch-approve the PASSED set in the review "
                 "queue in one decision, read only the FLAGGED ones, "
                 "send what you approve yourself, mark sent so the "
                 "tracker knows. Passing the auto-check never sends "
                 "anything. When a client pays by PayPal or Stripe, "
                 "the watchers deliver automatically once her keys "
                 "are in (ACTIVATION.md); until then, mark paid "
                 "(delivery.py) and the final site + delivery draft "
                 "prepare themselves.")
    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return {"date": date, "built": built, "pitched": pitched,
            "followups": followups, "invoices": invoices,
            "payments": payments,
            "deliveries": deliveries, "maintenance": maintenance,
            "closed": closed, "report": report, "counts": counts,
            "review_queue": review_queue, "bound": bound,
            "autocheck_passed": passed, "autocheck_flagged": flagged,
            "available_new": len(available_new)}


def main():
    ap = argparse.ArgumentParser(
        description="Website agency daily autopilot (drafts only)")
    ap.add_argument("--dry-run", action="store_true", default=True)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--max-new", type=int, default=None,
                    help="optional manual cap for this run "
                         "(default: unlimited, target 300/day, "
                         "minimum 5/day)")
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    result = run(date=args.date or None, max_new=args.max_new,
                 dry_run=not args.run)
    print(f"Run {result['date']}: {len(result['built'])} previews built "
          f"(target 300/day, minimum 5/day, no maximum), "
          f"{len(result['pitched'])} pitch drafts, "
          f"{len(result['followups'])} follow-ups, "
          f"{len(result['invoices'])} invoices, "
          f"{len(result['deliveries'])} deliveries, "
          f"{len(result['maintenance']['invoices'])} maintenance "
          f"invoices, {result['closed']} closed today.")
    print(f"What bound today: {result['bound']}")
    print(f"Auto-check: {len(result['autocheck_passed'])} drafts "
          f"passed every check (batch-approve in one decision), "
          f"{len(result['autocheck_flagged'])} flagged for her eyes.")
    print(f"Report: {result['report']}")
    if result["review_queue"]:
        print(f"Review queue: {result['review_queue']}")
    print("Nothing was sent. Approve and send the drafts yourself.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
