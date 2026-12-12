"""Stripe payment watcher — card/wallet/bank payment-to-delivery.

Jessica's ask (Dec 12): "we'll need to do a version of stripe that
allows all payment methods like stripe and takes really small fee.
i tried wise but it wouldn't let me set up without paying more than
fee." So Stripe itself is the version: no setup fee, no monthly fee,
and her invoices carry Stripe Payment Links (config
stripe_payment_link_350 / stripe_payment_link_50) next to the exact
PayPal block, so a client can pay by card, Apple Pay, Google Pay,
Cash App, Klarna, or bank (ACH). Bank/ACH is the really-small-fee
route (0.8% capped at $5); cards are 2.9% + 30c because the card
networks charge that much underneath — nobody legit offers all card
methods near 1%. Fee math is in README.md. Wise is a money-transfer
service, not a card checkout for clients, which is why it would not
set up for this.

This module mirrors paypal_watch.py:

  client pays the Stripe link on their invoice
    -> this watcher sees it in Stripe's own records (Checkout
       Sessions + Payment Intents + Charges, stdlib only)
    -> confident match: tracker marked paid, finished site
       published to delivered/<slug>/ — the client already has
       that link from their first invoice
    -> ambiguous: FLAGGED in the review queue, never guessed

One Stripe payment shows up as a session AND a payment intent AND
a charge; they are merged by payment-intent ID (session wins — it
carries the customer's email/name) so it is acted on exactly once.
Matching, flagging, the payments log, and delivery are shared with
the PayPal watcher (paypal_watch.handle_payments), so a client
paying once by either route delivers exactly once; a second $350
by the other route flags as already-paid. Only successful USD
payments Stripe itself reports count; other amounts are ignored; a
payment is never invented. Bank/ACH payments only count once Stripe
reports them succeeded — ACH can take a few business days to clear,
so delivery follows the clearing, not the click.

Credentials (Jessica's setup step — see ACTIVATION.md):
STRIPE_SECRET_KEY in the environment (GitHub repo secret). Until it
exists the watcher skips cleanly with a clear log line and the
PayPal watcher / manual mark-paid remain the fallbacks.
STRIPE_API_BASE overrides the API host (tests); a test-mode key
(sk_test_...) against the default host is Stripe's sandbox.

Runs hourly Sun-Fri from the workflow (hourly-check job, next to
the PayPal watcher) and inside the daily autopilot run. Nothing
here sends an email or contacts a business.

Usage:
    python stripe_watch.py            # one check (skips if no key)
"""

import argparse
import datetime
import json
import os
import sys
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import paypal_watch  # noqa: E402
from pitch_with_site import load_config  # noqa: E402

DEFAULT_API_BASE = "https://api.stripe.com"
LOOKBACK_DAYS = 7  # hourly runs + dedupe make overlap harmless
MAX_PAGES = 10


def _today():
    return (datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(hours=8)).date().isoformat()


def _http_json(url, headers=None, data=None):
    """Real HTTP (stdlib only). Tests inject a mock fetch instead."""
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _list_all(fetch, api_base, secret_key, path, since_epoch):
    """One Stripe list endpoint, paged. Returns the data list."""
    items, starting_after = [], None
    for _ in range(MAX_PAGES):
        query = {"limit": 100, "created[gte]": since_epoch}
        if starting_after:
            query["starting_after"] = starting_after
        body = fetch(
            f"{api_base}{path}?{urllib.parse.urlencode(query)}",
            headers={"Authorization": f"Bearer {secret_key}"})
        data = body.get("data") or []
        items.extend(data)
        if not body.get("has_more") or not data:
            return items
        starting_after = data[-1].get("id")
    return items


def fetch_stripe(secret_key, api_base, date, fetch=None,
                 lookback_days=LOOKBACK_DAYS):
    """Checkout Sessions + Payment Intents + Charges Stripe reports
    for the lookback window, as (sessions, intents, charges)."""
    fetch = fetch or _http_json
    api_base = (api_base or DEFAULT_API_BASE).rstrip("/")
    end = datetime.date.fromisoformat(date) + datetime.timedelta(days=1)
    start = end - datetime.timedelta(days=lookback_days)
    since = int(datetime.datetime(
        start.year, start.month, start.day,
        tzinfo=datetime.timezone.utc).timestamp())
    sessions = _list_all(fetch, api_base, secret_key,
                         "/v1/checkout/sessions", since)
    intents = _list_all(fetch, api_base, secret_key,
                        "/v1/payment_intents", since)
    charges = _list_all(fetch, api_base, secret_key,
                        "/v1/charges", since)
    return sessions, intents, charges


def _date_of(epoch):
    if not epoch:
        return ""
    try:
        dt = datetime.datetime.fromtimestamp(
            int(epoch), tz=datetime.timezone.utc)
    except (TypeError, ValueError, OSError):
        return ""
    return (dt - datetime.timedelta(hours=8)).date().isoformat()


def _dollars(cents):
    try:
        return round(int(cents) / 100.0, 2)
    except (TypeError, ValueError):
        return None


def _payment(tid, cents, currency, epoch, email, name):
    amount = _dollars(cents)
    if amount is None or amount <= 0:
        return None
    if (currency or "").lower() != "usd":
        return None
    if not tid:
        return None
    return {"transaction_id": tid, "source": "stripe",
            "amount": amount, "date": _date_of(epoch),
            "payer_email": (email or "").strip(),
            "payer_name": (name or "").strip()}


def normalize_session(session):
    """One Checkout Session -> payment dict, or None unless Stripe
    reports it paid. Payment Links create sessions, so this is the
    normal path; customer_details carries email/name."""
    if (session.get("payment_status") or "") != "paid":
        return None
    details = session.get("customer_details") or {}
    payment = _payment(
        session.get("id"), session.get("amount_total"),
        session.get("currency"), session.get("created"),
        details.get("email") or session.get("customer_email"),
        details.get("name"))
    if payment:
        payment["_intent"] = session.get("payment_intent") or ""
    return payment


def normalize_intent(intent):
    """One Payment Intent -> payment dict, or None unless succeeded
    (ACH sits in processing until it clears — then it counts)."""
    if (intent.get("status") or "") != "succeeded":
        return None
    charge = {}
    charges = (intent.get("charges") or {}).get("data") or []
    if charges:
        charge = charges[0]
    billing = charge.get("billing_details") or {}
    payment = _payment(
        intent.get("id"),
        intent.get("amount_received") or intent.get("amount"),
        intent.get("currency"), intent.get("created"),
        intent.get("receipt_email") or billing.get("email"),
        billing.get("name"))
    if payment:
        payment["_intent"] = intent.get("id") or ""
    return payment


def normalize_charge(charge):
    """One Charge -> payment dict, or None unless paid/succeeded and
    not fully refunded."""
    if not charge.get("paid"):
        return None
    if (charge.get("status") or "") != "succeeded":
        return None
    amount = charge.get("amount") or 0
    if (charge.get("amount_refunded") or 0) >= amount and amount:
        return None
    billing = charge.get("billing_details") or {}
    payment = _payment(
        charge.get("id"), amount, charge.get("currency"),
        charge.get("created"), billing.get("email"),
        billing.get("name"))
    if payment:
        payment["_intent"] = charge.get("payment_intent") or ""
    return payment


def merge_payments(sessions, intents, charges):
    """Sessions + intents + charges -> one payment per real payment.

    The same money appears in all three lists; merge by payment
    intent ID, session first (best customer details), filling any
    missing email/name from the others. Payments with no intent ID
    stand alone under their own ID."""
    merged, order = {}, []
    for payment in ([normalize_session(s) for s in sessions]
                    + [normalize_intent(i) for i in intents]
                    + [normalize_charge(c) for c in charges]):
        if not payment:
            continue
        key = payment.get("_intent") or payment["transaction_id"]
        if key not in merged:
            merged[key] = payment
            order.append(key)
        else:
            kept = merged[key]
            for field in ("payer_email", "payer_name", "date"):
                if not kept.get(field) and payment.get(field):
                    kept[field] = payment[field]
    payments = []
    for key in order:
        payment = merged[key]
        intent = payment.pop("_intent", "")
        if intent:
            # One ID per real payment whichever list reported it, so
            # the shared payments log dedupes across runs too.
            payment["transaction_id"] = intent
        payments.append(payment)
    return payments


def watch(config=None, date=None, env=None, fetch=None):
    """One Stripe payment check. Returns a result dict; never sends
    anything. No key -> {"skipped": True, ...} and a clear log line;
    PayPal watcher / manual mark-paid remain the fallbacks."""
    config = config if config is not None else load_config()
    date = date or _today()
    env = env if env is not None else os.environ
    secret_key = (env.get("STRIPE_SECRET_KEY") or "").strip()
    if not secret_key:
        return {"skipped": True, "delivered": [], "maintenance": [],
                "flagged": [], "ignored": 0, "already_seen": 0,
                "log": [
                    "Stripe watcher skipped: STRIPE_SECRET_KEY not "
                    "set yet — Stripe payment links/auto-delivery "
                    "are built but not switched on; the PayPal "
                    "watcher and manual mark-paid (delivery.py) "
                    "remain the fallbacks."]}
    sessions, intents, charges = fetch_stripe(
        secret_key, env.get("STRIPE_API_BASE"), date, fetch=fetch)
    payments = merge_payments(sessions, intents, charges)
    return paypal_watch.handle_payments(
        payments, config=config, date=date,
        source="stripe", label="Stripe")


def main():
    ap = argparse.ArgumentParser(
        description="Watch Stripe for client payments and deliver "
                    "automatically (never sends anything)")
    ap.add_argument("--date", default="")
    args = ap.parse_args()
    try:
        result = watch(date=args.date or None)
    except Exception as exc:  # API down / bad key: say so, exit clean
        print(f"Stripe watcher could not check: {exc}")
        print("Nothing was delivered or marked paid. The PayPal "
              "watcher and manual mark-paid (delivery.py) still work.")
        return 0
    for line in result["log"]:
        print(line)
    if result.get("review_queue"):
        print(f"Flags written to {result['review_queue']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
