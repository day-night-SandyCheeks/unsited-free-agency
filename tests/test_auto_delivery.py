"""Tests for automatic payment-to-delivery (Dec 12).

Jessica: after a client pays she should not have to go through
Phoenix (or a manual mark-paid tap) for the client to get their
site. Covered here, all offline with mocked PayPal responses:

  - confident $350 match -> paid + finished site published
  - ambiguous $350 (several waiting, no email match) -> flagged in
    the review queue, nothing delivered, never guessed
  - no credentials -> watcher skips cleanly, manual fallback intact
  - wrong amount -> ignored
  - duplicate payment -> never double-delivered (same transaction
    re-seen, and a second $350 after delivery)
  - $50 maintenance match recorded without re-delivering
  - first invoice carries the finished-site line with the correct
    delivered URL; autocheck passes it and catches a wrong/missing
    URL; her exact payment block is unchanged

Fake businesses only (.example emails). No network, nothing sends,
no real business contacted.
"""

import json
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
import tracker  # noqa: E402

HOSTING = {"preview_base_url": "https://sites.example-host.dev/previews",
           "delivered_base_url": "https://sites.example-host.dev/delivered",
           "paypal_me": "https://paypal.me/CJohnNwankwo"}
NO_HOSTING = {"preview_base_url": "", "delivered_base_url": "",
              "paypal_me": "https://paypal.me/CJohnNwankwo"}
ENV = {"PAYPAL_CLIENT_ID": "test-id", "PAYPAL_CLIENT_SECRET": "test-secret"}
DATE = "2026-12-12"


def txn(tid="TXN1", amount="350.00", email="joe@example.com",
        name="Joe Alvarez", status="S", currency="USD"):
    return {"transaction_info": {
                "transaction_id": tid,
                "transaction_status": status,
                "transaction_amount": {"value": amount,
                                       "currency_code": currency},
                "transaction_initiation_date": "2026-12-12T10:00:00-0800"},
            "payer_info": {"email_address": email,
                           "payer_name": {"alternate_full_name": name}}}


def mock_fetch(details):
    """Fake PayPal: token endpoint, then transaction search."""
    calls = []

    def fetch(url, headers=None, data=None):
        calls.append(url)
        if "/v1/oauth2/token" in url:
            return {"access_token": "fake-token"}
        if "/v1/reporting/transactions" in url:
            return {"transaction_details": details,
                    "total_pages": 1, "page": 1}
        raise AssertionError(f"unexpected URL {url}")
    fetch.calls = calls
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


class TestConfidentMatch(Sandbox):
    def test_email_match_publishes_finished_site(self):
        self.seed([row()])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn()]))
        self.assertEqual(len(result["delivered"]), 1)
        self.assertEqual(result["delivered"][0]["business"],
                         "Joe's Tacos")
        self.assertEqual(
            result["delivered"][0]["site_url"],
            "https://sites.example-host.dev/delivered/joe-s-tacos/")
        site = self.delivered_site()
        self.assertIsNotNone(site)
        self.assertIn("Joe&#x27;s Tacos", site)
        self.assertNotIn("SALES-START", site)
        self.assertNotIn("Make this website yours", site)
        r = self.tracker_row()
        self.assertEqual(r["paid_date"], DATE)
        self.assertEqual(r["outcome"], "active")
        self.assertEqual(r["delivered_date"], DATE)
        log = paypal_watch.load_payments_log()
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["action"], "deliver")
        self.assertEqual(log[0]["transaction_id"], "TXN1")

    def test_single_waiting_client_no_payer_email(self):
        self.seed([row()])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn(email="", name="")]))
        self.assertEqual(len(result["delivered"]), 1)
        self.assertIsNotNone(self.delivered_site())

    def test_maintenance_payment_recorded_not_redelivered(self):
        self.seed([row(outcome="active", plan_status="active",
                       paid_date="2026-11-12",
                       delivered_date="2026-11-12",
                       next_maintenance_due="2026-12-12")])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn(amount="50.00")]))
        self.assertEqual(len(result["maintenance"]), 1)
        self.assertEqual(result["delivered"], [])
        self.assertIsNone(self.delivered_site())
        self.assertIn("maintenance $50 paid",
                      self.tracker_row()["notes"])


class TestAmbiguousFlags(Sandbox):
    def test_two_waiting_no_email_match_flagged(self):
        self.seed([row(),
                   row(name="Maria's Bakery",
                       email="maria@example.com")])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn(email="stranger@example.com",
                                  name="Pat Stranger")]))
        self.assertEqual(result["delivered"], [])
        self.assertEqual(len(result["flagged"]), 1)
        self.assertIsNone(self.delivered_site())
        self.assertEqual(self.tracker_row()["paid_date"], "")
        queue = os.path.join(self.drafts_dir,
                             f"REVIEW-QUEUE-{DATE}.md")
        with open(queue, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("PAYMENT FLAGS", text)
        self.assertIn("stranger@example.com", text)
        self.assertIn("Joe's Tacos", text)
        self.assertIn("Maria's Bakery", text)

    def test_contradicting_payer_flagged(self):
        self.seed([row()])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn(email="someone@else.example.com",
                                  name="Pat Stranger")]))
        self.assertEqual(result["delivered"], [])
        self.assertEqual(len(result["flagged"]), 1)
        self.assertIsNone(self.delivered_site())

    def test_payment_with_nobody_waiting_flagged(self):
        self.seed([row(outcome="pitched")])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn()]))
        self.assertEqual(result["delivered"], [])
        self.assertEqual(len(result["flagged"]), 1)


class TestSkipsAndIgnores(Sandbox):
    def test_no_credentials_skips_cleanly(self):
        self.seed([row()])
        fetch = mock_fetch([txn()])
        result = paypal_watch.watch(config=HOSTING, date=DATE, env={},
                                    fetch=fetch)
        self.assertTrue(result["skipped"])
        self.assertEqual(fetch.calls, [])  # never touched the network
        self.assertIn("manual mark-paid", result["log"][0])
        self.assertEqual(self.tracker_row()["paid_date"], "")

    def test_wrong_amount_ignored(self):
        self.seed([row()])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn(amount="200.00")]))
        self.assertEqual(result["ignored"], 1)
        self.assertEqual(result["delivered"], [])
        self.assertEqual(result["flagged"], [])
        self.assertEqual(self.tracker_row()["paid_date"], "")

    def test_pending_and_non_usd_ignored(self):
        self.seed([row()])
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn(tid="T1", status="P"),
                              txn(tid="T2", currency="EUR")]))
        self.assertEqual(result["delivered"], [])
        self.assertEqual(self.tracker_row()["paid_date"], "")


class TestNoDoubleDelivery(Sandbox):
    def test_same_transaction_seen_twice_delivers_once(self):
        self.seed([row()])
        first = paypal_watch.watch(config=HOSTING, date=DATE, env=ENV,
                                   fetch=mock_fetch([txn()]))
        second = paypal_watch.watch(config=HOSTING, date=DATE, env=ENV,
                                    fetch=mock_fetch([txn()]))
        self.assertEqual(len(first["delivered"]), 1)
        self.assertEqual(second["delivered"], [])
        self.assertEqual(second["already_seen"], 1)
        self.assertEqual(len(paypal_watch.load_payments_log()), 1)

    def test_second_350_after_delivery_flagged(self):
        self.seed([row()])
        paypal_watch.watch(config=HOSTING, date=DATE, env=ENV,
                           fetch=mock_fetch([txn(tid="TXN1")]))
        result = paypal_watch.watch(
            config=HOSTING, date=DATE, env=ENV,
            fetch=mock_fetch([txn(tid="TXN2")]))
        self.assertEqual(result["delivered"], [])
        self.assertEqual(len(result["flagged"]), 1)
        self.assertIn("already paid", result["flagged"][0]["why"])


class TestInvoiceDeliveredLine(Sandbox):
    def _invoice_item(self, text, path):
        return {"kind": "invoice", "business": "Joe's Tacos",
                "text": text, "path": path,
                "email": "joe@example.com", "expected_total": 350,
                "tracker_row": row()}

    def test_line_present_and_exact_block_unchanged(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=HOSTING, date=DATE,
            client_email="joe@example.com")
        line = ("Once your payment clears, your finished website "
                "goes live here: "
                "https://sites.example-host.dev/delivered/joe-s-tacos/")
        for path in (md, html_path):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            self.assertIn(line, text, path)
            self.assertIn("Pay securely with Paypal:", text)
            self.assertIn("Amount due: $350 USD", text)
            self.assertIn("Reference:", text)
            self.assertIn("website build + first month", text)
            self.assertEqual(
                autocheck.check_item(self._invoice_item(text, path),
                                     HOSTING), [], path)

    def test_no_line_without_hosting_and_autocheck_ok(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=NO_HOSTING, date=DATE,
            client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("goes live here", text)
        self.assertEqual(
            autocheck.check_item(self._invoice_item(text, md),
                                 NO_HOSTING), [])

    def test_autocheck_catches_wrong_delivered_url(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=HOSTING, date=DATE,
            client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        wrong = text.replace("/delivered/joe-s-tacos/",
                             "/delivered/maria-s-bakery/")
        failures = autocheck.check_item(
            self._invoice_item(wrong, md), HOSTING)
        self.assertTrue(any("wrong" in f and "delivered URL" in f
                            for f in failures), failures)

    def test_autocheck_catches_missing_line(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=HOSTING, date=DATE,
            client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        stripped = "\n".join(
            ln for ln in text.splitlines()
            if "goes live here" not in ln)
        failures = autocheck.check_item(
            self._invoice_item(stripped, md), HOSTING)
        self.assertTrue(any("finished-site line missing" in f
                            for f in failures), failures)

    def test_maintenance_invoice_has_no_live_line(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=HOSTING, date=DATE,
            kind="maintenance", client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("goes live here", text)


if __name__ == "__main__":
    unittest.main()
