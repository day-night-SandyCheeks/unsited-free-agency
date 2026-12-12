"""Lead tracker for the Unsited-free website-seller loop.

One row per business: what was built, what was pitched, what happened.
The tracker is the "live tracker" piece of Unsited (their Google Sheet),
done here as a plain CSV so it costs $0 and lives in the repo.

Fields: business, city, category, phone, email, address, preview (file
path), preview_url, pitch_sent (date), pitch_channel, followups (count),
last_contact, outcome (new/pitched/replied/closed/active/resting/
opted_out), notes — plus the paid-client fields: paid_date, paid_amount,
delivered_date, site_url, maintenance_start, next_maintenance_due,
plan_status (active/paused/cancelled). Old tracker files without the
new columns still load; missing fields read as empty.

The tracker never invents an outcome: a business is 'pitched' only when
Jessica marks the pitch sent, 'replied' only when she marks a reply,
'closed' only when the owner agreed AND booked onboarding.
"""

import csv
import datetime
import os

BASE = os.path.dirname(os.path.abspath(__file__))
TRACKER_CSV = os.path.join(BASE, "tracker.csv")

FIELDS = ["business", "city", "category", "phone", "email", "address",
          "preview", "preview_url", "pitch_sent", "pitch_channel",
          "followups", "last_contact", "outcome", "notes",
          "paid_date", "paid_amount", "delivered_date", "site_url",
          "maintenance_start", "next_maintenance_due", "plan_status"]


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


def load_tracker(path=None):
    path = path or TRACKER_CSV
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save_tracker(rows, path=None):
    path = path or TRACKER_CSV
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def upsert(business, preview_path="", preview_url="", date=None):
    """Add the business if new, else update its preview info. Returns row."""
    date = date or _today()
    rows = load_tracker()
    name = business.get("name", "")
    row = next((r for r in rows if r.get("business") == name), None)
    if row is None:
        row = {k: "" for k in FIELDS}
        row["business"] = name
        row["outcome"] = "new"
        rows.append(row)
    row["city"] = business.get("city", "") or row["city"]
    row["category"] = business.get("category", "") or row["category"]
    row["phone"] = business.get("phone", "") or row["phone"]
    row["email"] = business.get("email", "") or row["email"]
    row["address"] = business.get("address", "") or row.get("address", "")
    if preview_path:
        row["preview"] = preview_path
    if preview_url:
        row["preview_url"] = preview_url
    save_tracker(rows)
    return row


def mark_pitched(name, channel, date=None):
    date = date or _today()
    rows = load_tracker()
    row = next((r for r in rows if r.get("business") == name), None)
    if row is None:
        return None
    row["pitch_sent"] = date
    row["pitch_channel"] = channel
    row["last_contact"] = date
    row["outcome"] = "pitched"
    save_tracker(rows)
    return row


def mark_followup(name, date=None):
    date = date or _today()
    rows = load_tracker()
    row = next((r for r in rows if r.get("business") == name), None)
    if row is None:
        return None
    try:
        row["followups"] = str(int(row.get("followups") or 0) + 1)
    except ValueError:
        row["followups"] = "1"
    row["last_contact"] = date
    save_tracker(rows)
    return row


def mark_outcome(name, outcome, notes="", date=None):
    date = date or _today()
    rows = load_tracker()
    row = next((r for r in rows if r.get("business") == name), None)
    if row is None:
        return None
    row["outcome"] = outcome
    row["last_contact"] = date
    if notes:
        row["notes"] = notes
    save_tracker(rows)
    return row


def needs_followup(rows, date=None, days=3, max_followups=1):
    """Pitched businesses with no reply after `days`, under the cap."""
    date = date or _today()
    today = datetime.date.fromisoformat(date)
    due = []
    for r in rows:
        if (r.get("outcome") or "") != "pitched":
            continue
        try:
            sent = datetime.date.fromisoformat(r.get("pitch_sent") or "")
        except ValueError:
            continue
        try:
            n = int(r.get("followups") or 0)
        except ValueError:
            n = 0
        if (today - sent).days >= days and n < max_followups:
            due.append(r)
    return due


def closed_today(rows, date=None):
    date = date or _today()
    return sum(1 for r in rows
               if (r.get("outcome") or "") == "closed"
               and (r.get("last_contact") or "") == date)


def summary(rows):
    counts = {}
    for r in rows:
        counts[r.get("outcome") or "new"] = counts.get(r.get("outcome") or "new", 0) + 1
    return counts


def _row_for(rows, name):
    return next((r for r in rows if r.get("business") == name), None)


def mark_paid(name, amount, date=None):
    """Jessica confirmed the PayPal payment arrived. Records it; delivery
    is delivery.py's job and runs off this mark."""
    date = date or _today()
    rows = load_tracker()
    row = _row_for(rows, name)
    if row is None:
        return None
    row["paid_date"] = date
    row["paid_amount"] = str(amount)
    row["last_contact"] = date
    if row.get("outcome") not in ("active",):
        row["outcome"] = "closed"
    save_tracker(rows)
    return row


def mark_delivered(name, site_url="", maintenance_start=None,
                   next_maintenance_due="", date=None):
    date = date or _today()
    rows = load_tracker()
    row = _row_for(rows, name)
    if row is None:
        return None
    row["delivered_date"] = date
    if site_url:
        row["site_url"] = site_url
    row["maintenance_start"] = maintenance_start or date
    if next_maintenance_due:
        row["next_maintenance_due"] = next_maintenance_due
    row["plan_status"] = "active"
    row["outcome"] = "active"
    row["last_contact"] = date
    save_tracker(rows)
    return row


def set_next_maintenance_due(name, due):
    rows = load_tracker()
    row = _row_for(rows, name)
    if row is None:
        return None
    row["next_maintenance_due"] = due
    save_tracker(rows)
    return row


def active_clients(rows):
    return [r for r in rows
            if (r.get("plan_status") or "") == "active"
            or (r.get("outcome") or "") == "active"]


def maintenance_due(rows, date=None):
    """Active clients whose next $50 maintenance invoice is due."""
    date = date or _today()
    due = []
    for r in active_clients(rows):
        nxt = (r.get("next_maintenance_due") or "").strip()
        if nxt and nxt <= date:
            due.append(r)
    return due


def paid_not_delivered(rows):
    """Paid but the final site has not been delivered yet — the queue
    delivery.py clears on every run so no paying client is left waiting."""
    return [r for r in rows
            if (r.get("paid_date") or "").strip()
            and not (r.get("delivered_date") or "").strip()]


def upsert_many(items, date=None):
    """Batch upsert [(business, preview_path, preview_url), ...] with one
    load + one save, so an unlimited-size daily run stays fast."""
    date = date or _today()
    rows = load_tracker()
    by_name = {r.get("business"): r for r in rows}
    for business, preview_path, preview_url in items:
        name = business.get("name", "")
        row = by_name.get(name)
        if row is None:
            row = {k: "" for k in FIELDS}
            row["business"] = name
            row["outcome"] = "new"
            rows.append(row)
            by_name[name] = row
        for field in ("city", "category", "phone", "email", "address"):
            row[field] = business.get(field, "") or row.get(field, "")
        if preview_path:
            row["preview"] = preview_path
        if preview_url:
            row["preview_url"] = preview_url
    save_tracker(rows)
    return rows
