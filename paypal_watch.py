"""PayPal payment watcher — automatic payment-to-delivery (Dec 12).

Jessica's ask: "once they get paid I have to go to you for the invoice
... it's gotta be fixed on auto" — she does not want to depend on
Phoenix (or on herself remembering a mark-paid tap) after a client
pays. This module is that fix, free:

  client pays the invoice (PayPal.me/CJohnNwankwo/<amount>)
    -> this watcher sees the payment in PayPal's own records
       (REST Transaction Search API — free, no per-transaction cost)
    -> confident match: tracker marked paid, finished site published
       to delivered/<slug>/ (sales section stripped), logged
    -> the client already has that link: the first invoice carries
       the "goes live here" line, so no post-payment email is needed

Matching, never guessing:
  - $350 = first invoice. Candidates: tracker clients marked closed
    with no payment recorded.
  - $50 = monthly maintenance. Candidates: active clients.
  - Payer email matching exactly one candidate settles it.
  - One candidate and no contradicting payer identity settles it.
  - Anything else — same amount, several candidates, no email match;
    a payer identity that contradicts the only candidate; a second
    $350 for an already-delivered client — is FLAGGED in the review
    queue for Jessica. It is never guessed and never auto-delivered.
  - Other amounts are ignored. A payment is never invented: only
    successful USD transactions PayPal itself reports count.
  - Every handled transaction ID is recorded in payments_log.json,
    so re-runs never double-deliver.

Credentials (the ONE step that is Jessica's — see ACTIVATION.md):
PAYPAL_CLIENT_ID and PAYPAL_CLIENT_SECRET in the environment (GitHub
repo secrets). Until they exist the watcher skips cleanly with a clear
log line and manual mark-paid (delivery.py) remains the fallback.
PAYPAL_API_BASE selects the API host; default is live
(https://api-m.paypal.com), sandbox is
https://api-m.sandbox.paypal.com.

Stripe (stripe_watch.py, Dec 12) is the second watcher: clients can
pay by card/wallets/Cash App/Klarna/bank (ACH) at Jessica's Stripe
Payment Links on the invoice. Both watchers share this module's
matching (match_payment), handling (handle_payments), review-queue
flags, and payments_log.json (entries carry a "source"), so a client
paying once — by either route — delivers exactly once; a second
$350 by the other route flags as already-paid, never double-delivers.

Runs hourly Sun-Fri from the workflow (payment-check job) and inside
the daily autopilot run. Nothing here sends an email or contacts a
business; the only outputs are tracker marks, the delivered site
files, the payments log, and review-queue flags.

Usage:
    python paypal_watch.py            # one check (skips if no keys)
"""

import argparse
import base64
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import delivery  # noqa: E402
import tracker  # noqa: E402
from pitch_with_site import load_config  # noqa: E402

PAYMENTS_LOG = os.path.join(BASE, "payments_log.json")
DRAFTS_DIR = os.path.join(BASE, "drafts")

FIRST_INVOICE_USD = 350
MAINTENANCE_USD = 50
DEFAULT_API_BASE = "https://api-m.paypal.com"
LOOKBACK_DAYS = 7  # hourly runs + dedupe make overlap harmless


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


def _http_json(url, headers=None, data=None):
    """Real HTTP (stdlib only). Tests inject a mock fetch instead."""
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_transactions(client_id, client_secret, api_base, date,
                       fetch=None, lookback_days=LOOKBACK_DAYS):
    """OAuth client-credentials, then Transaction Search. Returns the
    list of transaction_details dicts PayPal reports."""
    fetch = fetch or _http_json
    api_base = (api_base or DEFAULT_API_BASE).rstrip("/")
    basic = base64.b64encode(
        f"{client_id}:{client_secret}".encode()).decode()
    token = fetch(
        f"{api_base}/v1/oauth2/token",
        headers={"Authorization": f"Basic {basic}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        data=b"grant_type=client_credentials")
    access = token.get("access_token") or ""
    if not access:
        raise RuntimeError("PayPal OAuth returned no access token")
    end = datetime.date.fromisoformat(date) + datetime.timedelta(days=1)
    start = end - datetime.timedelta(days=lookback_days)
    details, page = [], 1
    while True:
        query = urllib.parse.urlencode({
            "start_date": f"{start.isoformat()}T00:00:00-0800",
            "end_date": f"{end.isoformat()}T00:00:00-0800",
            "fields": "all", "page_size": 100, "page": page})
        body = fetch(
            f"{api_base}/v1/reporting/transactions?{query}",
            headers={"Authorization": f"Bearer {access}",
                     "Content-Type": "application/json"})
        details.extend(body.get("transaction_details") or [])
        if page >= int(body.get("total_pages") or 1):
            return details
        page += 1


def normalize_payment(detail):
    """One PayPal transaction_details entry -> plain payment dict, or
    None if it is not a successful USD payment received."""
    info = detail.get("transaction_info") or {}
    if (info.get("transaction_status") or "") != "S":
        return None
    amount = info.get("transaction_amount") or {}
    if (amount.get("currency_code") or "") != "USD":
        return None
    try:
        value = float(amount.get("value"))
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    payer = detail.get("payer_info") or {}
    name = payer.get("payer_name") or {}
    payer_name = (name.get("alternate_full_name") or " ".join(
        x for x in [name.get("given_name"), name.get("surname")] if x)
    ).strip()
    return {
        "transaction_id": info.get("transaction_id") or "",
        "source": "paypal",
        "amount": value,
        "date": (info.get("transaction_initiation_date") or "")[:10],
        "payer_email": (payer.get("email_address") or "").strip(),
        "payer_name": payer_name,
    }


def _name_matches(payer_name, business):
    """Payer name plausibly is this business (or its owner): a shared
    distinctive word, or one name containing the other."""
    def tokens(text):
        return {t for t in re.sub(r"[^a-z0-9 ]", " ",
                                  (text or "").lower()).split()
                if len(t) >= 3}
    payer_tokens, biz_tokens = tokens(payer_name), tokens(business)
    if not payer_tokens or not biz_tokens:
        return False
    generic = {"the", "and", "llc", "inc", "company", "shop", "store"}
    return bool((payer_tokens & biz_tokens) - generic)


def _candidates(rows, amount):
    if amount == FIRST_INVOICE_USD:
        return [r for r in rows
                if (r.get("outcome") or "") == "closed"
                and not (r.get("paid_date") or "").strip()]
    if amount == MAINTENANCE_USD:
        return tracker.active_clients(rows)
    return []


def match_payment(payment, rows):
    """Decide one payment. Returns (action, row_or_candidates, why):
    action is "deliver" ($350), "maintenance" ($50), "flag", or
    "ignore". Ambiguity always flags — never guessed."""
    amount = payment["amount"]
    if amount not in (FIRST_INVOICE_USD, MAINTENANCE_USD):
        return "ignore", [], f"${amount:g} is not an invoice amount"
    candidates = _candidates(rows, amount)
    payer_email = payment["payer_email"].lower()
    email_hits = [r for r in candidates
                  if payer_email
                  and (r.get("email") or "").strip().lower()
                  == payer_email]
    action = "deliver" if amount == FIRST_INVOICE_USD else "maintenance"
    if len(email_hits) == 1:
        return action, email_hits[0], "payer email matches the client"
    if len(email_hits) > 1:
        return "flag", email_hits, \
            "payer email matches more than one client"
    if not candidates:
        if amount == FIRST_INVOICE_USD:
            already = [r for r in rows
                       if (r.get("paid_date") or "").strip()
                       and payer_email
                       and (r.get("email") or "").strip().lower()
                       == payer_email]
            if already:
                return "flag", already, (
                    "second $350 from a client who already paid and "
                    "was delivered — not double-delivering")
        return "flag", [], (
            f"${amount:g} received but no client is waiting on that "
            f"invoice — Jessica to identify the payer")
    if len(candidates) > 1:
        if not payer_email:
            name_hits = [r for r in candidates
                         if _name_matches(payment["payer_name"],
                                          r.get("business"))]
            if len(name_hits) == 1:
                return action, name_hits[0], \
                    "payer name matches one waiting client"
        return "flag", candidates, (
            f"${amount:g} could belong to {len(candidates)} clients "
            f"and the payer email matches none of them")
    only = candidates[0]
    if payer_email and not _name_matches(payment["payer_name"],
                                         only.get("business")):
        return "flag", candidates, (
            "payer email/name does not match the one client waiting "
            "on this invoice")
    return action, only, "one client waiting on this invoice amount"


def load_payments_log(path=None):
    path = path or PAYMENTS_LOG
    if not os.path.exists(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save_payments_log(entries, path=None):
    path = path or PAYMENTS_LOG
    with open(path, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2)
        f.write("\n")


def _flag_in_review_queue(flagged, date, label="PayPal"):
    """Append payment flags to today's review queue (create it if the
    daily run has not). Returns the path."""
    os.makedirs(DRAFTS_DIR, exist_ok=True)
    path = os.path.join(DRAFTS_DIR, f"REVIEW-QUEUE-{date}.md")
    lines = []
    if not os.path.exists(path):
        lines.append(f"# Review queue — {date}\n")
    lines.append(f"\n## PAYMENT FLAGS — needs your eyes "
                 f"({len(flagged)})\n")
    lines.append(
        f"{label} received money the automation could not safely "
        "match to one client, so it did NOT deliver anything for "
        "these. When you know who paid, mark them paid and delivery "
        "prepares itself: `python delivery.py --mark-paid "
        "--business \"Name\" --amount 350`\n")
    for flag in flagged:
        p = flag["payment"]
        who = p["payer_email"] or p["payer_name"] or "unknown payer"
        lines.append(
            f"- [ ] ${p['amount']:g} from {who} on {p['date'] or date} "
            f"({label} transaction {p['transaction_id']})")
        lines.append(f"  - Why flagged: {flag['why']}")
        names = [r.get("business") for r in flag["candidates"]]
        if names:
            lines.append(f"  - Could be: {', '.join(names)}")
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def handle_payments(payments, config=None, date=None,
                    source="paypal", label="PayPal"):
    """Match + act on normalized payments from either watcher.

    Shared by paypal_watch.watch and stripe_watch.watch so the two
    routes can never double-deliver: one payments_log.json (entries
    carry "source"; older entries without one are PayPal), one
    matcher, one review-queue flag path. Confident match delivers /
    records; ambiguous flags, never guessed; other amounts ignored.
    Returns the result dict; never sends anything.
    """
    config = config if config is not None else load_config()
    date = date or _today()
    result = {"skipped": False, "delivered": [], "maintenance": [],
              "flagged": [], "ignored": 0, "already_seen": 0,
              "log": []}
    log_entries = load_payments_log()
    seen = {((e.get("source") or "paypal"), e.get("transaction_id"))
            for e in log_entries}

    for payment in payments:
        payment.setdefault("source", source)
        if (payment["source"], payment["transaction_id"]) in seen:
            result["already_seen"] += 1
            continue
        rows = tracker.load_tracker()
        action, target, why = match_payment(payment, rows)
        if action == "ignore":
            result["ignored"] += 1
            continue  # not logged: other money is not ours to track
        entry = {"transaction_id": payment["transaction_id"],
                 "source": payment["source"],
                 "amount": payment["amount"],
                 "payer_email": payment["payer_email"],
                 "payer_name": payment["payer_name"],
                 "payment_date": payment["date"] or date,
                 "action": action, "why": why,
                 "handled_date": date}
        if action == "deliver":
            name = target.get("business")
            delivered = delivery.mark_paid_and_deliver(
                name, payment["amount"], config=config, date=date)
            entry["business"] = name
            entry["site_url"] = delivered.get("site_url", "")
            result["delivered"].append(
                {"business": name, "amount": payment["amount"],
                 "site_url": entry["site_url"],
                 "site_path": delivered.get("site_path", "")})
            result["log"].append(
                f"Payment matched: {name} paid "
                f"${payment['amount']:g} via {label} — finished site "
                f"published"
                + (f" at {entry['site_url']}" if entry["site_url"]
                   else " (delivered hosting URL not configured)"))
        elif action == "maintenance":
            name = target.get("business")
            entry["business"] = name
            rows = tracker.load_tracker()
            row = next((r for r in rows
                        if r.get("business") == name), None)
            if row is not None:
                note = (f"maintenance ${payment['amount']:g} paid "
                        f"{payment['date'] or date} via {label} "
                        f"{payment['transaction_id']}")
                row["notes"] = "; ".join(
                    x for x in [(row.get("notes") or "").strip(), note]
                    if x)
                tracker.save_tracker(rows)
            result["maintenance"].append(
                {"business": name, "amount": payment["amount"]})
            result["log"].append(
                f"Maintenance payment matched: {name} paid "
                f"${payment['amount']:g}.")
        else:  # flag — never guessed, never delivered
            entry["candidates"] = [r.get("business") for r in target]
            result["flagged"].append(
                {"payment": payment, "candidates": target,
                 "why": why})
            who = (payment["payer_email"] or payment["payer_name"]
                   or "unknown payer")
            result["log"].append(
                f"Payment flagged for Jessica: "
                f"${payment['amount']:g} from {who} — {why}.")
        log_entries.append(entry)
        seen.add((payment["source"],
                  payment["transaction_id"]))

    if result["flagged"]:
        result["review_queue"] = _flag_in_review_queue(
            result["flagged"], date, label=label)
    save_payments_log(log_entries)
    if not (result["delivered"] or result["maintenance"]
            or result["flagged"]):
        result["log"].append(
            f"{label} watcher: no new client payments to act on.")
    return result


def watch(config=None, date=None, env=None, fetch=None):
    """One PayPal payment check. Returns a result dict; never sends
    anything. No credentials -> {"skipped": True, ...} and a clear
    log line; manual mark-paid stays the fallback until Jessica
    adds the keys."""
    config = config if config is not None else load_config()
    date = date or _today()
    env = env if env is not None else os.environ
    client_id = (env.get("PAYPAL_CLIENT_ID") or "").strip()
    client_secret = (env.get("PAYPAL_CLIENT_SECRET") or "").strip()
    if not client_id or not client_secret:
        return {"skipped": True, "delivered": [], "maintenance": [],
                "flagged": [], "ignored": 0, "already_seen": 0,
                "log": [
                    "PayPal watcher skipped: PAYPAL_CLIENT_ID / "
                    "PAYPAL_CLIENT_SECRET not set yet — automatic "
                    "delivery is built but not switched on; manual "
                    "mark-paid (delivery.py) remains the fallback."]}
    details = fetch_transactions(
        client_id, client_secret, env.get("PAYPAL_API_BASE"), date,
        fetch=fetch)
    payments = [p for p in (normalize_payment(d) for d in details)
                if p and p["transaction_id"]]
    return handle_payments(payments, config=config, date=date,
                           source="paypal", label="PayPal")


def main():
    ap = argparse.ArgumentParser(
        description="Watch PayPal for client payments and deliver "
                    "automatically (never sends anything)")
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    try:
        result = watch(date=args.date or None)
    except Exception as exc:  # API down / bad keys: say so, exit clean
        print(f"PayPal watcher could not check: {exc}")
        print("Nothing was delivered or marked paid. Manual mark-paid "
              "(delivery.py) still works.")
        return 0
    for line in result["log"]:
        print(line)
    if result.get("review_queue"):
        print(f"Flags written to {result['review_queue']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
