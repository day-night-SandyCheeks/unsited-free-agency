"""Tests for Stripe payments (Dec 12).

Jessica: "we'll need to do a version of stripe that allows all
payment methods like stripe and takes really small fee." Covered
here, all offline with mocked Stripe responses:

  - confident $350 Stripe match -> paid + finished site published
  - one payment seen as session + intent + charge -> acted on once
  - ambiguous $350 -> flagged, nothing delivered, never guessed
  - no STRIPE_SECRET_KEY -> watcher skips cleanly, no network
  - wrong amount / unpaid session / processing intent -> ignored
  - duplicate across PayPal + Stripe -> delivers exactly once,
    second $350 flags as already-paid; same Stripe payment
    re-seen -> already_seen
  - $50 maintenance match recorded
  - invoices offer both ways to pay when Stripe links are in
    config (exact PayPal block unchanged), and look exactly as
    before when they are not; autocheck passes the exact link and
    catches a wrong/unconfigured Stripe link; pitches never carry
    a payment link

Fake businesses only (.example emails). No network, nothing sends,
no real business contacted.
"""

import os
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import autocheck  # noqa: E402
import delivery  # noqa: E402
import invoice  # noqa: E402
import paypal_watch  # noqa: E402
import preview  # noqa: E402
import stripe_watch  # noqa: E402
import tracker  # noqa: E402

STRIPE_350 = "https://buy.stripe.com/test350link"
STRIPE_50 = "https://buy.stripe.com/test50link"
HOSTING = {"preview_base_url": "https://sites.example-host.dev/previews",
           "delivered_base_url": "https://sites.example-host.dev/delivered",
           "paypal_me": "https://paypal.me/CJohnNwankwo"}
WITH_STRIPE = dict(HOSTING, stripe_payment_link_350=STRIPE_350,
                   stripe_payment_link_50=STRIPE_50)
ENV = {"STRIPE_SECRET_KEY": "sk_test_fake"}
PAYPAL_ENV = {"PAYPAL_CLIENT_ID": "test-id",
              "PAYPAL_CLIENT_SECRET": "test-secret"}
DATE = "2026-12-12"
EPOCH = 1797100000  # 2026-12-12-ish


def session(sid="cs_test_1", cents=35000, email="joe@example.com",
            name="Joe Alvarez", status="paid", currency="usd",
            intent="pi_test_1"):
    return {"id": sid, "payment_status": status,
            "amount_total": cents, "currency": currency,
            "created": EPOCH, "payment_intent": intent,
            "customer_details": {"email": email, "name": name}}


def intent(iid="pi_test_1", cents=35000, email="joe@example.com",
           name="Joe Alvarez", status="succeeded", currency="usd"):
    return {"id": iid, "status": status, "amount": cents,
            "amount_received": cents, "currency": currency,
            "created": EPOCH, "receipt_email": email,
            "charges": {"data": [
                {"billing_details": {"email": email,
                                     "name": name}}]}}


def charge(cid="ch_test_1", cents=35000, email="joe@example.com",
           name="Joe Alvarez", intent_id="pi_test_1", paid=True,
           status="succeeded", refunded=0):
    return {"id": cid, "paid": paid, "status": status,
            "amount": cents, "amount_refunded": refunded,
            "currency": "usd", "created": EPOCH,
            "payment_intent": intent_id,
            "billing_details": {"email": email, "name": name}}


def mock_fetch(sessions=(), intents=(), charges=()):
    calls = []

    def fetch(url, headers=None, data=None):
        calls.append(url)
        assert headers["Authorization"] == "Bearer sk_test_fake"
        if "/v1/checkout/sessions" in url:
            return {"data": list(sessions), "has_more": False}
        if "/v1/payment_intents" in url:
            return {"data": list(intents), "has_more": False}
        if "/v1/charges" in url:
            return {"data": list(charges), "has_more": False}
        raise AssertionError(f"unexpected URL {url}")
    fetch.calls = calls
    return fetch


def paypal_txn(tid="TXN1", amount="350.00", email="joe@example.com"):
    return {"transaction_info": {
                "transaction_id": tid, "transaction_status": "S",
                "transaction_amount": {"value": amount,
                                       "currency_code": "USD"},
                "transaction_initiation_date":
                    "2026-12-12T10:00:00-0800"},
            "payer_info": {"email_address": email,
                           "payer_name": {
                               "alternate_full_name": "Joe Alvarez"}}}


def mock_paypal(details):
    def fetch(url, headers=None, data=None):
        if "/v1/oauth2/token" in url:
            return {"access_token": "fake-token"}
        return {"transaction_details": details, "total_pages": 1}
    return fetch


def row(name="Joe's Tacos", outcome="closed", email="joe@example.com",
        **kw):
    r = {k: "" for k in tracker.FIELDS}
    r.update({"business": name, "outcome": outcome, "email": email,
              "city": "Riverside", "category": "bakery",
              "phone": "+19515551234", "followups": "0"})
    r.update(kw)
    return r


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.saved = {}
        patches = [
            (tracker, "TRACKER_CSV", os.path.join(t, "tracker.csv")),
            (preview, "PREVIEWS_DIR", os.path.join(t, "previews")),
            (invoice, "INVOICES_DIR", os.path.join(t, "invoices")),
            (delivery, "DELIVERED_DIR", os.path.join(t, "delivered")),
            (delivery, "DRAFTS_DIR", os.path.join(t, "drafts")),
            (paypal_watch, "PAYMENTS_LOG",
             os.path.join(t, "payments_log.json")),
            (paypal_watch, "DRAFTS_DIR", os.path.join(t, "drafts")),
        ]
        for mod, attr, val in patches:
            self.saved[(mod.__name__, attr)] = getattr(mod, attr)
            setattr(mod, attr, val)
        self.delivered_dir = os.path.join(t, "delivered")
        self.drafts_dir = os.path.join(t, "drafts")

    def tearDown(self):
        for (mod_name, attr), val in self.saved.items():
            setattr(sys.modules[mod_name], attr, val)
        self.tmp.cleanup()

    def seed(self, rows):
        tracker.save_tracker(rows)

    def tracker_row(self, name="Joe's Tacos"):
        return next(r for r in tracker.load_tracker()
                    if r.get("business") == name)

    def delivered_site(self, slug="joe-s-tacos"):
        path = os.path.join(self.delivered_dir, slug, "index.html")
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read()


class TestStripeDelivery(Sandbox):
    def test_email_match_publishes_finished_site(self):
        self.seed([row()])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[session()]))
        self.assertEqual(len(result["delivered"]), 1)
        self.assertEqual(
            result["delivered"][0]["site_url"],
            "https://sites.example-host.dev/delivered/joe-s-tacos/")
        site = self.delivered_site()
        self.assertIsNotNone(site)
        self.assertNotIn("SALES-START", site)
        r = self.tracker_row()
        self.assertEqual(r["paid_date"], DATE)
        self.assertEqual(r["outcome"], "active")
        log = paypal_watch.load_payments_log()
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["source"], "stripe")
        self.assertEqual(log[0]["action"], "deliver")

    def test_session_intent_charge_merge_to_one_payment(self):
        self.seed([row()])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[session()],
                             intents=[intent()],
                             charges=[charge()]))
        self.assertEqual(len(result["delivered"]), 1)
        self.assertEqual(len(paypal_watch.load_payments_log()), 1)

    def test_ach_intent_succeeded_delivers(self):
        # Bank/ACH: no session details needed, succeeded intent with
        # receipt email is enough once it has cleared.
        self.seed([row()])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(intents=[intent()]))
        self.assertEqual(len(result["delivered"]), 1)

    def test_maintenance_payment_recorded(self):
        self.seed([row(outcome="active", plan_status="active",
                       paid_date="2026-11-12",
                       delivered_date="2026-11-12",
                       next_maintenance_due="2026-12-12")])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[
                session(cents=5000, intent="pi_test_50")]))
        self.assertEqual(len(result["maintenance"]), 1)
        self.assertEqual(result["delivered"], [])
        self.assertIn("maintenance $50 paid",
                      self.tracker_row()["notes"])
        self.assertIn("via Stripe", self.tracker_row()["notes"])


class TestStripeFlagsAndSkips(Sandbox):
    def test_ambiguous_flagged_never_guessed(self):
        self.seed([row(),
                   row(name="Maria's Bakery",
                       email="maria@example.com")])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[
                session(email="stranger@example.com",
                        name="Pat Stranger")]))
        self.assertEqual(result["delivered"], [])
        self.assertEqual(len(result["flagged"]), 1)
        self.assertIsNone(self.delivered_site())
        queue = os.path.join(self.drafts_dir,
                             f"REVIEW-QUEUE-{DATE}.md")
        with open(queue, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("PAYMENT FLAGS", text)
        self.assertIn("Stripe received money", text)
        self.assertIn("stranger@example.com", text)

    def test_no_key_skips_cleanly(self):
        self.seed([row()])
        fetch = mock_fetch(sessions=[session()])
        result = stripe_watch.watch(config=WITH_STRIPE, date=DATE,
                                    env={}, fetch=fetch)
        self.assertTrue(result["skipped"])
        self.assertEqual(fetch.calls, [])
        self.assertIn("STRIPE_SECRET_KEY", result["log"][0])
        self.assertEqual(self.tracker_row()["paid_date"], "")

    def test_wrong_amount_ignored(self):
        self.seed([row()])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[session(cents=20000)]))
        self.assertEqual(result["ignored"], 1)
        self.assertEqual(result["delivered"], [])
        self.assertEqual(result["flagged"], [])

    def test_unpaid_and_processing_ignored(self):
        self.seed([row()])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(
                sessions=[session(status="unpaid")],
                intents=[intent(status="processing")],
                charges=[charge(paid=False, status="pending")]))
        self.assertEqual(result["delivered"], [])
        self.assertEqual(result["flagged"], [])
        self.assertEqual(self.tracker_row()["paid_date"], "")

    def test_fully_refunded_charge_ignored(self):
        self.seed([row()])
        result = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(charges=[charge(refunded=35000)]))
        self.assertEqual(result["delivered"], [])


class TestNoDoubleDeliveryAcrossWatchers(Sandbox):
    def test_paypal_then_stripe_delivers_once(self):
        self.seed([row()])
        first = paypal_watch.watch(
            config=WITH_STRIPE, date=DATE, env=PAYPAL_ENV,
            fetch=mock_paypal([paypal_txn()]))
        self.assertEqual(len(first["delivered"]), 1)
        second = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[session()]))
        self.assertEqual(second["delivered"], [])
        self.assertEqual(len(second["flagged"]), 1)
        self.assertIn("already paid", second["flagged"][0]["why"])
        delivers = [e for e in paypal_watch.load_payments_log()
                    if e["action"] == "deliver"]
        self.assertEqual(len(delivers), 1)

    def test_stripe_then_paypal_delivers_once(self):
        self.seed([row()])
        first = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[session()]))
        self.assertEqual(len(first["delivered"]), 1)
        second = paypal_watch.watch(
            config=WITH_STRIPE, date=DATE, env=PAYPAL_ENV,
            fetch=mock_paypal([paypal_txn()]))
        self.assertEqual(second["delivered"], [])
        self.assertEqual(len(second["flagged"]), 1)
        delivers = [e for e in paypal_watch.load_payments_log()
                    if e["action"] == "deliver"]
        self.assertEqual(len(delivers), 1)

    def test_same_stripe_payment_seen_twice(self):
        self.seed([row()])
        stripe_watch.watch(config=WITH_STRIPE, date=DATE, env=ENV,
                           fetch=mock_fetch(sessions=[session()]))
        again = stripe_watch.watch(
            config=WITH_STRIPE, date=DATE, env=ENV,
            fetch=mock_fetch(sessions=[session()],
                             intents=[intent()],
                             charges=[charge()]))
        self.assertEqual(again["delivered"], [])
        self.assertEqual(again["already_seen"], 1)
        self.assertEqual(len(paypal_watch.load_payments_log()), 1)


class TestInvoiceStripeOption(Sandbox):
    def _item(self, text, path, total=350, kind="build"):
        return {"kind": "invoice", "invoice_kind": kind,
                "business": "Joe's Tacos", "text": text,
                "path": path, "email": "joe@example.com",
                "expected_total": total, "tracker_row": row()}

    def test_both_ways_to_pay_when_configured(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=WITH_STRIPE, date=DATE,
            client_email="joe@example.com")
        for path in (md, html_path):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            # Her exact PayPal block, unchanged.
            self.assertIn("Pay securely with Paypal:", text)
            self.assertIn("paypal.me/CJohnNwankwo/350", text)
            self.assertIn("Amount due: $350 USD", text)
            # Plus the Stripe way, plainly.
            self.assertIn("Or pay by card, Apple Pay, Google Pay, "
                          "Cash App, Klarna, or bank (ACH)", text)
            self.assertIn(STRIPE_350, text)
            self.assertNotIn(STRIPE_50, text)
            self.assertEqual(
                autocheck.check_item(self._item(text, path),
                                     WITH_STRIPE), [], path)

    def test_maintenance_invoice_uses_50_link(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=WITH_STRIPE, date=DATE,
            kind="maintenance", client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        self.assertIn(STRIPE_50, text)
        self.assertNotIn(STRIPE_350, text)
        item = self._item(text, md, total=50, kind="maintenance")
        item["tracker_row"] = row(outcome="active",
                                  plan_status="active")
        self.assertEqual(autocheck.check_item(item, WITH_STRIPE), [])

    def test_no_stripe_line_when_not_configured(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=HOSTING, date=DATE,
            client_email="joe@example.com")
        for path in (md, html_path):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertNotIn("buy.stripe.com", text)
            self.assertNotIn("Or pay by card", text)
            self.assertEqual(
                autocheck.check_item(self._item(text, path),
                                     HOSTING), [], path)

    def test_autocheck_catches_wrong_stripe_link(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=WITH_STRIPE, date=DATE,
            client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        wrong = text.replace(STRIPE_350,
                             "https://buy.stripe.com/someoneelse")
        failures = autocheck.check_item(self._item(wrong, md),
                                        WITH_STRIPE)
        self.assertTrue(any("Stripe" in f for f in failures),
                        failures)

    def test_autocheck_catches_missing_stripe_link(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=HOSTING, date=DATE,
            client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        failures = autocheck.check_item(self._item(text, md),
                                        WITH_STRIPE)
        self.assertTrue(any("Stripe payment link missing" in f
                            for f in failures), failures)

    def test_autocheck_catches_unconfigured_stripe_link(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=WITH_STRIPE, date=DATE,
            client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        failures = autocheck.check_item(self._item(text, md),
                                        HOSTING)
        self.assertTrue(any("no Stripe link is configured" in f
                            for f in failures), failures)

    def test_pitch_never_carries_stripe_link(self):
        item = {"kind": "pitch", "business": "Joe's Tacos",
                "text": ("To: joe@example.com\n"
                         "Subject: Your website preview — "
                         "Joe's Tacos\n\n"
                         "Hi, I built Joe's Tacos a preview: "
                         "https://sites.example-host.dev/previews/"
                         "joe-s-tacos/\n"
                         "It is $300 plus $50/month maintenance.\n"
                         f"Pay here: {STRIPE_350}\n"
                         "Thanks, Jessica John-Nwankwo\n"),
                "path": "drafts/2026-12-12-joe-s-tacos-with-site.md",
                "email": "joe@example.com",
                "tracker_row": row(outcome="new")}
        failures = autocheck.check_item(item, WITH_STRIPE)
        self.assertTrue(any("Stripe payment link" in f
                            for f in failures), failures)


if __name__ == "__main__":
    unittest.main()
