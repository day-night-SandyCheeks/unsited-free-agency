"""Tests for the Unsited-free automation (reel DguSzsLoqx2).

Run: python3 -m pytest tests/ -q   (or: python3 tests/test_unsited_free.py)
All tests are offline. No network, no sends, no real businesses contacted.
"""

import csv
import os
import re
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import autopilot  # noqa: E402
import pitch_with_site  # noqa: E402
import preview  # noqa: E402
import tracker  # noqa: E402


def _biz(name="Test Bakery", **kw):
    b = {"name": name, "city": "Riverside", "phone": "+19515551234",
         "address": "1 Main St, Riverside, CA", "category": "bakery",
         "hours": "Mon-Sat 8 AM-4 PM", "email": "hello@testbakery.example",
         "website": "", "status": "new"}
    b.update(kw)
    return b


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = preview.PREVIEWS_DIR
        preview.PREVIEWS_DIR = os.path.join(self.tmp.name, "previews")

    def tearDown(self):
        preview.PREVIEWS_DIR = self.orig
        self.tmp.cleanup()

    def test_builds_file_with_real_info_only(self):
        path, slug = preview.build_preview(
            "Test Bakery", "Riverside", "+19515551234",
            "1 Main St, Riverside, CA", "bakery", "Mon-Sat 8 AM-4 PM")
        self.assertTrue(os.path.exists(path))
        self.assertEqual(slug, "test-bakery")
        text = open(path, encoding="utf-8").read()
        self.assertIn("Test Bakery", text)
        self.assertIn("(951) 555-1234", text)
        self.assertIn("1 Main St", text)
        self.assertIn("Mon-Sat 8 AM-4 PM", text)

    def test_no_invented_facts(self):
        path, _ = preview.build_preview(
            "Test Bakery", "Riverside", "+19515551234",
            "1 Main St, Riverside, CA", "bakery", "Mon-Sat 8 AM-4 PM")
        text = open(path, encoding="utf-8").read().lower()
        # No fake reviews, ratings, or superlatives anywhere.
        self.assertNotIn("5 star", text)
        self.assertNotIn("★★★★★", text)
        self.assertNotIn("customer review", text)
        self.assertNotIn("best bakery", text)
        # The only dollar figures anywhere are Jessica's fixed price:
        # $300 website + $50/month maintenance (Dec 11). No other price.
        for amount in re.findall(r"\$\d+", text):
            self.assertIn(amount, ("$300", "$50"))

    def test_make_it_mine_section_fixed_price(self):
        path, _ = preview.build_preview(
            "Test Bakery", "Riverside", "+19515551234",
            "1 Main St, Riverside, CA", "bakery", "Mon-Sat 8 AM-4 PM")
        text = open(path, encoding="utf-8").read()
        self.assertIn("Make this website yours", text)
        self.assertIn("$300", text)
        self.assertIn("$50 a month", text)
        self.assertNotIn("$100", text)
        self.assertNotIn("$500", text)
        # Accept is a mailto to Jessica; nothing charges from the page.
        self.assertIn("mailto:jessicajohnnwankwo@gmail.com", text)
        self.assertIn("nothing is charged", text.lower())
        # Sales sections are marked so delivery can strip them.
        self.assertIn("<!--SALES-START-->", text)

    def test_missing_hours_and_phone_do_not_crash(self):
        path, _ = preview.build_preview("No Info Shop", "Riverside", "",
                                        "", "gift", "")
        text = open(path, encoding="utf-8").read()
        self.assertIn("No Info Shop", text)
        self.assertIn("Call for hours", text)

    def test_slugify(self):
        self.assertEqual(preview.slugify("Joe's Tacos & Grill!"), "joe-s-tacos-grill")
        self.assertEqual(preview.slugify(""), "business")


class PitchTests(unittest.TestCase):
    def test_email_carries_preview_link(self):
        b = _biz()
        body = pitch_with_site.email_body(b, "https://example.pages.dev/test-bakery/")
        self.assertIn("https://example.pages.dev/test-bakery/", body)
        self.assertIn("I built you one", body)

    def test_email_without_link_never_fakes_one(self):
        b = _biz()
        body = pitch_with_site.email_body(b, None)
        self.assertNotIn("http", body)
        self.assertIn("preview is ready", body)

    def test_fixed_price_in_pitch(self):
        b = _biz()
        body = pitch_with_site.email_body(b, "https://example.pages.dev/test-bakery/")
        self.assertIn("$300 for the website", body)
        self.assertIn("$50 a month maintenance", body)
        self.assertNotIn("$500", body)
        self.assertNotIn("pick what you'd like to invest", body)

    def test_whatsapp_version(self):
        b = _biz()
        text = pitch_with_site.whatsapp_body(b, "https://example.pages.dev/test-bakery/")
        self.assertIn("https://example.pages.dev/test-bakery/", text)
        self.assertLess(len(text), 600)


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = tracker.TRACKER_CSV
        tracker.TRACKER_CSV = os.path.join(self.tmp.name, "tracker.csv")

    def tearDown(self):
        tracker.TRACKER_CSV = self.orig
        self.tmp.cleanup()

    def test_upsert_and_mark_flow(self):
        b = _biz()
        row = tracker.upsert(b, preview_path="/x/test-bakery/index.html")
        self.assertEqual(row["outcome"], "new")
        self.assertEqual(row["preview"], "/x/test-bakery/index.html")
        tracker.mark_pitched("Test Bakery", "email", "2026-12-10")
        rows = tracker.load_tracker()
        self.assertEqual(rows[0]["outcome"], "pitched")
        self.assertEqual(rows[0]["pitch_sent"], "2026-12-10")
        tracker.mark_followup("Test Bakery", "2026-12-13")
        self.assertEqual(tracker.load_tracker()[0]["followups"], "1")

    def test_followup_due_only_after_3_days_and_under_cap(self):
        b = _biz()
        tracker.upsert(b)
        tracker.mark_pitched("Test Bakery", "email", "2026-12-10")
        rows = tracker.load_tracker()
        self.assertEqual(tracker.needs_followup(rows, "2026-12-12"), [])
        due = tracker.needs_followup(rows, "2026-12-13")
        self.assertEqual(len(due), 1)
        tracker.mark_followup("Test Bakery", "2026-12-13")
        self.assertEqual(
            tracker.needs_followup(tracker.load_tracker(), "2026-12-20"), [])

    def test_closed_today_counts(self):
        b = _biz()
        tracker.upsert(b)
        tracker.mark_outcome("Test Bakery", "closed", date="2026-12-10")
        self.assertEqual(tracker.closed_today(tracker.load_tracker(), "2026-12-10"), 1)
        self.assertEqual(tracker.closed_today(tracker.load_tracker(), "2026-12-11"), 0)


class AutopilotTests(unittest.TestCase):
    def test_followup_body_has_no_fake_link_and_fixed_price(self):
        body = autopilot.followup_body({"name": "Test Bakery"}, None)
        self.assertNotIn("http", body)
        self.assertIn("$300", body)
        self.assertIn("$50 a month", body)

    def test_followup_body_with_link(self):
        body = autopilot.followup_body(
            {"name": "Test Bakery"}, "https://example.pages.dev/test-bakery/")
        self.assertIn("https://example.pages.dev/test-bakery/", body)


if __name__ == "__main__":
    unittest.main()
