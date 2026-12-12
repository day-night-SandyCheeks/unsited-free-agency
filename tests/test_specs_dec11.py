"""Tests for Jessica's Dec 11 specs, exactly:

- Throughput: 300/day target, 5/day MINIMUM not maximum, unlimited if
  the list allows, 1,800-client target list.
- Price: $300 website + $50/month maintenance.
- Invoice exact format + PayPal.me/CJohnNwankwo.
- Delivery after payment + monthly maintenance.
- Drafts only; nothing sends.

All offline. Fake businesses only (.example emails). No real business
is contacted, no network is touched.
"""

import csv
import os
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import autopilot  # noqa: E402
import delivery  # noqa: E402
import finder  # noqa: E402
import invoice  # noqa: E402
import pitch_with_site  # noqa: E402
import preview  # noqa: E402
import tracker  # noqa: E402


def _biz(i, email=True):
    return {"name": f"Biz {i:04d}", "city": "Riverside",
            "phone": "+19515551234",
            "address": f"{i} Main St, Riverside, CA",
            "category": "bakery", "hours": "Mon-Sat 8 AM-4 PM",
            "email": f"biz{i:04d}@example.com" if email else "",
            "website": "", "status": "new"}


class Sandbox(unittest.TestCase):
    """Point every module's output dirs at a temp folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.saved = {}
        patches = [
            (tracker, "TRACKER_CSV", os.path.join(t, "tracker.csv")),
            (preview, "PREVIEWS_DIR", os.path.join(t, "previews")),
            (pitch_with_site, "DRAFTS_DIR", os.path.join(t, "drafts")),
            (autopilot, "DRAFTS_DIR", os.path.join(t, "drafts")),
            (autopilot, "REPORTS_DIR", os.path.join(t, "reports")),
            (invoice, "INVOICES_DIR", os.path.join(t, "invoices")),
            (delivery, "DELIVERED_DIR", os.path.join(t, "delivered")),
            (delivery, "DRAFTS_DIR", os.path.join(t, "drafts")),
        ]
        for mod, attr, val in patches:
            self.saved[(mod.__name__, attr)] = getattr(mod, attr)
            setattr(mod, attr, val)
        self.orig_load = autopilot.load_businesses
        self.orig_path = autopilot.businesses_path
        autopilot.businesses_path = lambda: "fake.csv"

    def tearDown(self):
        for mod in (tracker, preview, pitch_with_site, autopilot,
                    invoice, delivery):
            for attr in list(vars(mod)):
                key = (mod.__name__, attr)
                if key in self.saved:
                    setattr(mod, attr, self.saved[key])
        autopilot.load_businesses = self.orig_load
        autopilot.businesses_path = self.orig_path
        self.tmp.cleanup()

    def feed(self, businesses):
        autopilot.load_businesses = lambda path: businesses


class ThroughputTests(Sandbox):
    def test_no_maximum_305_all_built(self):
        # 5 is the minimum, 300 the target — 305 available means 305
        # built, not capped at 300.
        self.feed([_biz(i) for i in range(305)])
        result = autopilot.run(date="2026-12-11")
        self.assertEqual(len(result["built"]), 305)
        self.assertEqual(len(result["pitched"]), 305)
        self.assertIn("target met", result["bound"])
        self.assertTrue(os.path.exists(result["review_queue"]))

    def test_minimum_shortfall_names_the_list(self):
        self.feed([_biz(i) for i in range(3)])
        result = autopilot.run(date="2026-12-11")
        self.assertEqual(len(result["built"]), 3)
        self.assertIn("THE LIST", result["bound"])
        self.assertIn("minimum", result["bound"])

    def test_1800_target_list_stops_new_prospects(self):
        rows = []
        for i in range(1799):
            row = {k: "" for k in tracker.FIELDS}
            row["business"] = f"Old {i}"
            row["outcome"] = "resting"
            rows.append(row)
        tracker.save_tracker(rows)
        self.feed([_biz(i) for i in range(10)])
        result = autopilot.run(date="2026-12-11")
        self.assertEqual(len(result["built"]), 1)  # room for 1 of 1,800
        self.assertEqual(sum(result["counts"].values()), 1800)

    def test_phone_only_built_but_not_pitched(self):
        self.feed([_biz(1, email=True), _biz(2, email=False)])
        result = autopilot.run(date="2026-12-11")
        self.assertEqual(len(result["built"]), 2)
        self.assertEqual(len(result["pitched"]), 1)

    def test_manual_cap_still_available(self):
        self.feed([_biz(i) for i in range(20)])
        result = autopilot.run(date="2026-12-11", max_new=5)
        self.assertEqual(len(result["built"]), 5)


class InvoiceExactFormatTests(Sandbox):
    def test_exact_payment_block_350(self):
        number, md_path, html_path, total = invoice.build_invoice(
            "Joe's Tacos", date="2026-12-11",
            client_email="owner@joestacos.example")
        self.assertEqual(total, 350)
        md = open(md_path, encoding="utf-8").read()
        self.assertIn(
            "Pay securely with Paypal: [Pay online here]"
            "(https://paypal.me/CJohnNwankwo/350)", md)
        self.assertIn("Amount due: $350 USD", md)
        self.assertIn("Reference: Joe's Tacos — website build + first "
                      "month maintenance", md)
        html = open(html_path, encoding="utf-8").read()
        self.assertIn('Pay securely with Paypal: <a href="https://'
                      'paypal.me/CJohnNwankwo/350">Pay online here</a>',
                      html)
        self.assertIn("Amount due: $350 USD", html)
        self.assertIn("Reference: Joe&#x27;s Tacos", html)  # HTML-escaped

    def test_maintenance_invoice_50_exact_block(self):
        number, md_path, html_path, total = invoice.build_invoice(
            "Joe's Tacos", date="2026-12-11", kind="maintenance")
        self.assertEqual(total, 50)
        md = open(md_path, encoding="utf-8").read()
        self.assertIn("(https://paypal.me/CJohnNwankwo/50)", md)
        self.assertIn("Amount due: $50 USD", md)
        self.assertIn("Reference: Joe's Tacos — monthly website "
                      "maintenance", md)
        self.assertTrue(md_path.endswith("-maintenance.md"))
        # Build and maintenance invoices never block each other.
        self.assertTrue(invoice.invoice_exists(
            "Joe's Tacos", "2026-12-11", kind="maintenance"))
        self.assertFalse(invoice.invoice_exists(
            "Joe's Tacos", "2026-12-11", kind="build"))

    def test_autopilot_invoices_closed_today_once(self):
        self.feed([])
        tracker.upsert({"name": "Closed Cafe", "city": "Riverside",
                        "category": "cafe", "phone": "",
                        "email": "hi@closed.example"})
        tracker.mark_outcome("Closed Cafe", "closed", date="2026-12-11")
        result = autopilot.run(date="2026-12-11")
        self.assertEqual(len(result["invoices"]), 1)
        name, number, total, path = result["invoices"][0]
        self.assertEqual((name, total), ("Closed Cafe", 350))
        result2 = autopilot.run(date="2026-12-11")
        self.assertEqual(len(result2["invoices"]), 0)


class DeliveryMaintenanceTests(Sandbox):
    def _paid_client(self):
        self.feed([_biz(1)])
        autopilot.run(date="2026-12-11")
        name = "Biz 0001"
        tracker.mark_outcome(name, "closed", date="2026-12-11")
        return name

    def test_mark_paid_delivers_final_site_without_sales_section(self):
        name = self._paid_client()
        result = delivery.mark_paid_and_deliver(
            name, 350, date="2026-12-12")
        self.assertTrue(os.path.exists(result["site_path"]))
        site = open(result["site_path"], encoding="utf-8").read()
        self.assertIn(name, site)
        self.assertNotIn("Make this website yours", site)
        self.assertNotIn("SALES-START", site)
        self.assertNotIn("$300", site)
        draft = open(result["draft_path"], encoding="utf-8").read()
        self.assertIn("payment received", draft)
        self.assertIn("$50/month maintenance", draft)
        row = tracker.load_tracker()[0]
        self.assertEqual(row["outcome"], "active")
        self.assertEqual(row["paid_date"], "2026-12-12")
        self.assertEqual(row["delivered_date"], "2026-12-12")
        self.assertEqual(row["next_maintenance_due"], "2027-01-12")
        self.assertEqual(delivery.health_check(row), [])

    def test_paid_queue_cleared_by_autopilot(self):
        name = self._paid_client()
        tracker.mark_paid(name, 350, date="2026-12-12")
        self.feed([])
        result = autopilot.run(date="2026-12-12")
        self.assertEqual(len(result["deliveries"]), 1)
        self.assertEqual(tracker.paid_not_delivered(
            tracker.load_tracker()), [])

    def test_monthly_maintenance_invoice_and_advance(self):
        name = self._paid_client()
        delivery.mark_paid_and_deliver(name, 350, date="2026-12-12")
        # Not due yet.
        early = delivery.maintenance_run(date="2027-01-01")
        self.assertEqual(early["invoices"], [])
        # Due Jan 12: $50 invoice + draft with exact block, due advances.
        due = delivery.maintenance_run(date="2027-01-12")
        self.assertEqual(len(due["invoices"]), 1)
        self.assertEqual(due["invoices"][0]["total"], 50)
        draft = open(due["invoices"][0]["draft"], encoding="utf-8").read()
        self.assertIn("Pay securely with Paypal: [Pay online here]"
                      "(https://paypal.me/CJohnNwankwo/50)", draft)
        self.assertIn("Amount due: $50 USD", draft)
        self.assertIn(f"Reference: {name} — monthly website "
                      f"maintenance", draft)
        row = tracker.load_tracker()[0]
        self.assertEqual(row["next_maintenance_due"], "2027-02-12")
        # Same-day re-run does not double-invoice.
        again = delivery.maintenance_run(date="2027-01-12")
        self.assertEqual(again["invoices"], [])

    def test_add_month_clamps_month_end(self):
        self.assertEqual(delivery.add_month("2026-01-31"), "2026-02-28")
        self.assertEqual(delivery.add_month("2026-12-12"), "2027-01-12")


class FinderTests(Sandbox):
    def test_overpass_parse_drops_website_and_unreachable(self):
        data = {"elements": [
            {"tags": {"name": "No Site Bakery", "shop": "bakery",
                      "phone": "+19515550001",
                      "addr:city": "Riverside"}},
            {"tags": {"name": "Has Site", "shop": "bakery",
                      "phone": "+19515550002",
                      "website": "https://example.com"}},
            {"tags": {"name": "Unreachable", "shop": "bakery"}},
            {"tags": {"shop": "bakery", "phone": "+19515550003"}},
        ]}
        rows = finder.parse_overpass(data)
        self.assertEqual([r["name"] for r in rows], ["No Site Bakery"])

    def test_query_has_no_200_cap_and_tiles_cover_region(self):
        q = finder._overpass_query(finder.REGIONS["riverside"])
        self.assertNotIn("out tags 200", q)
        tiles = finder.tiles_for_bbox(finder.REGIONS["inland-empire"])
        self.assertGreater(len(tiles), 4)

    def test_import_csv_filters_websites(self):
        path = os.path.join(self.tmp.name, "import.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["name", "phone", "email", "website", "city",
                        "category"])
            w.writerow(["Import Bakery", "+19515550001",
                        "hi@import.example", "", "Riverside", "bakery"])
            w.writerow(["Has Website", "+19515550002",
                        "hi@has.example", "https://example.com",
                        "Riverside", "cafe"])
            w.writerow(["Phone Only", "+19515550003", "", "",
                        "Riverside", "cafe"])
        rows = finder.parse_import_csv(path)
        self.assertEqual([r["name"] for r in rows],
                         ["Import Bakery", "Phone Only"])
        self.assertEqual(len(finder.contactable(rows)), 1)


if __name__ == "__main__":
    unittest.main()
