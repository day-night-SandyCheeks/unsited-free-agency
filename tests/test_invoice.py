"""Tests for the Dec 11 rebuild: throughput specs + invoice.

NOTE: the 300-cap test below was superseded the same day by Jessica's
clarification (5/day minimum, 300/day target, no maximum, 1,800-client
target) — see tests/test_specs_dec11.py for the current spec tests.
The invoice tests here still apply; exact-wording tests are in the
spec file too.

Run: python3 -m unittest discover -s tests -q
All tests are offline. No network, no sends, no real businesses contacted.
"""

import os
import re
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import autopilot  # noqa: E402
import invoice  # noqa: E402
import pitch_with_site  # noqa: E402
import preview  # noqa: E402
import tracker  # noqa: E402


def _biz(i):
    return {"name": f"Biz {i:03d}", "city": "Riverside",
            "phone": "+19515551234", "address": f"{i} Main St, Riverside, CA",
            "category": "bakery", "hours": "Mon-Sat 8 AM-4 PM",
            "email": f"biz{i:03d}@example.com", "website": "",
            "status": "new"}


class InvoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.invoices = os.path.join(self.tmp.name, "invoices")

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_totals_and_paypal_link(self):
        number, md_path, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config={"paypal_me": "https://paypal.me/CJohnNwankwo",
                                   "invoice_build_usd": 300,
                                   "invoice_hosting_usd": 50,
                                   "invoice_due_days": 14},
            date="2026-12-11", client_email="owner@joestacos.example",
            invoices_dir=self.invoices)
        self.assertEqual(total, 350)
        self.assertEqual(number, "INV-2026-0001")
        text = open(md_path, encoding="utf-8").read()
        self.assertIn("INVOICE INV-2026-0001", text)
        self.assertIn("Joe's Tacos", text)
        self.assertIn("$300", text)
        self.assertIn("$50", text)
        self.assertIn("**$350**", text)
        self.assertIn("https://paypal.me/CJohnNwankwo/350", text)
        self.assertIn("December 25, 2026", text)  # due: 14 days after Dec 11
        html = open(html_path, encoding="utf-8").read()
        self.assertIn("https://paypal.me/CJohnNwankwo/350", html)
        self.assertIn("$350", html)

    def test_custom_amounts_change_total_and_link(self):
        _, _, _, total = invoice.build_invoice(
            "Joe's Tacos", config={"paypal_me": "https://paypal.me/CJohnNwankwo"},
            date="2026-12-11", build_usd=500, hosting_usd=75,
            invoices_dir=self.invoices)
        self.assertEqual(total, 575)
        text = open(os.path.join(
            self.invoices, "INV-2026-0001-2026-12-11-joe-s-tacos.md"),
            encoding="utf-8").read()
        self.assertIn("https://paypal.me/CJohnNwankwo/575", text)

    def test_numbers_run_in_one_sequence(self):
        n1, _, _, _ = invoice.build_invoice(
            "Shop One", config={}, date="2026-12-11",
            invoices_dir=self.invoices)
        n2, _, _, _ = invoice.build_invoice(
            "Shop Two", config={}, date="2026-12-11",
            invoices_dir=self.invoices)
        self.assertEqual(n1, "INV-2026-0001")
        self.assertEqual(n2, "INV-2026-0002")

    def test_invoice_exists_guard(self):
        self.assertFalse(invoice.invoice_exists(
            "Joe's Tacos", "2026-12-11", self.invoices))
        invoice.build_invoice("Joe's Tacos", config={}, date="2026-12-11",
                              invoices_dir=self.invoices)
        self.assertTrue(invoice.invoice_exists(
            "Joe's Tacos", "2026-12-11", self.invoices))


class CapTests(unittest.TestCase):
    def test_throughput_specs_in_code_and_config(self):
        self.assertEqual(autopilot.DAILY_TARGET, 300)
        self.assertEqual(autopilot.DAILY_MINIMUM, 5)
        self.assertEqual(autopilot.TARGET_CLIENTS, 1800)
        config = pitch_with_site.load_config()
        self.assertEqual(config.get("daily_target_businesses"), 300)
        self.assertEqual(config.get("daily_minimum_businesses"), 5)
        self.assertIsNone(config.get("max_new_per_day"))  # no maximum
        self.assertEqual(config.get("target_clients"), 1800)
        self.assertEqual(config.get("website_price_usd"), 300)
        self.assertEqual(config.get("maintenance_monthly_usd"), 50)
        self.assertEqual(config.get("paypal_me"),
                         "https://paypal.me/CJohnNwankwo")


if __name__ == "__main__":
    unittest.main()
