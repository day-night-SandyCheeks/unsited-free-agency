"""Tests for maintenance website updates (Dec 12).

Jessica: "for maintenance it should update the website to whatever
the client wants too" — no Phoenix in the loop, free only, nothing
auto-sends, ambiguous/complex flags instead of guessing. Covered,
all offline with mocked GitHub:

  - each supported edit applies and publishes (hours, phone,
    address, email, brand color, text replace, photo, banner
    add/remove, add/remove standard sections, explicit price)
  - complex/unclear requests flag and publish NOTHING (free-text
    redesign, missing find-text, testimonial content not provided,
    price touched without an explicit price change)
  - non-client / unknown slug flags, never publishes
  - validation failure blocks publish (placeholder introduced)
  - duplicate request/issue never applied twice
  - no GitHub token / no worker = clean skip; fallback intake is a
    prefilled email + the queue file, same engine
  - maintenance invoice carries the updates-included line with the
    client's request link; autocheck passes it and catches a wrong
    link; her exact payment block is unchanged
  - delivered site carries the Request-a-change link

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
import maintenance  # noqa: E402
import preview  # noqa: E402
import tracker  # noqa: E402

WORKER = {"preview_base_url": "https://sites.example-host.dev/previews",
          "delivered_base_url": "https://sites.example-host.dev/delivered",
          "paypal_me": "https://paypal.me/CJohnNwankwo",
          "maintenance_request_url":
              "https://maintenance-form.example-host.dev",
          "maintenance_form_token": "test-token",
          "github_repo": "day-night-SandyCheeks/unsited-free-agency"}
NO_WORKER = dict(WORKER, maintenance_request_url="",
                 maintenance_form_token="")
DATE = "2026-12-12"
SLUG = "joe-s-tacos"


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        patches = [
            (tracker, "TRACKER_CSV", os.path.join(t, "tracker.csv")),
            (preview, "PREVIEWS_DIR", os.path.join(t, "previews")),
            (delivery, "DELIVERED_DIR", os.path.join(t, "delivered")),
            (delivery, "DRAFTS_DIR", os.path.join(t, "drafts")),
            (maintenance, "DELIVERED_DIR", os.path.join(t, "delivered")),
            (maintenance, "DRAFTS_DIR", os.path.join(t, "drafts")),
            (maintenance, "LOG_PATH",
             os.path.join(t, "maintenance_log.json")),
            (maintenance, "QUEUE_PATH",
             os.path.join(t, "maintenance_requests.json")),
            (invoice, "INVOICES_DIR", os.path.join(t, "invoices")),
        ]
        self._saved = [(m, a, getattr(m, a)) for m, a, _ in patches]
        for mod, attr, val in patches:
            setattr(mod, attr, val)
        self.addCleanup(self._restore)
        self.addCleanup(self.tmp.cleanup)
        # One active, paying client with a delivered site.
        row = {k: "" for k in tracker.FIELDS}
        row.update({"business": "Joe's Tacos", "city": "Riverside",
                    "category": "restaurant", "phone": "+19515551234",
                    "email": "joe@example.com",
                    "address": "123 Main St, Riverside, CA",
                    "outcome": "closed"})
        tracker.save_tracker([row])
        preview.build_preview("Joe's Tacos", "Riverside", "+19515551234",
                              "123 Main St, Riverside, CA",
                              "restaurant", "Mon-Sat 9 AM-6 PM")
        delivery.mark_paid_and_deliver("Joe's Tacos", 350,
                                       config=WORKER, date=DATE)
        self.site_path = os.path.join(t, "delivered", SLUG, "index.html")

    def _restore(self):
        for mod, attr, val in self._saved:
            setattr(mod, attr, val)

    def site(self):
        with open(self.site_path, encoding="utf-8") as f:
            return f.read()

    def apply(self, changes, request_id="req-1", slug=SLUG, note="",
              config=WORKER):
        return maintenance.apply_request(
            {"request_id": request_id, "client_slug": slug,
             "changes": changes, "note": note},
            config=config, date=DATE)


class TestSupportedEdits(Sandbox):
    def test_delivered_site_carries_request_link(self):
        self.assertIn("Request a website change", self.site())
        self.assertIn(
            "https://maintenance-form.example-host.dev"
            f"?client={SLUG}", self.site())

    def test_hours(self):
        r = self.apply([{"type": "hours", "value": "Mon-Fri 8 AM-9 PM"}])
        self.assertEqual(r["status"], "applied")
        self.assertIn("Hours: Mon-Fri 8 AM-9 PM", self.site())
        self.assertNotIn("Mon-Sat 9 AM-6 PM", self.site())

    def test_phone_updates_site_and_tracker(self):
        r = self.apply([{"type": "phone", "value": "(951) 555-9876"}])
        self.assertEqual(r["status"], "applied")
        self.assertIn("tel:+19515559876", self.site())
        self.assertIn("(951) 555-9876", self.site())
        self.assertNotIn("555-1234", self.site())
        row = tracker.load_tracker()[0]
        self.assertEqual(row["phone"], "(951) 555-9876")

    def test_address_and_email(self):
        r = self.apply([
            {"type": "address", "value": "9 Oak Ave, Riverside, CA"},
            {"type": "email", "value": "hello@joestacos.example"}])
        self.assertEqual(r["status"], "applied")
        self.assertIn("9 Oak Ave, Riverside, CA", self.site())
        self.assertIn("hello@joestacos.example", self.site())

    def test_brand_color(self):
        r = self.apply([{"type": "brand_color", "value": "#b91c1c"}])
        self.assertEqual(r["status"], "applied")
        self.assertIn("header{background:#b91c1c", self.site())
        self.assertNotIn("#0f766e", self.site())

    def test_text_replace(self):
        r = self.apply([{"type": "text_replace",
                         "find": "Friendly restaurant",
                         "replace": "Family-run taco shop"}])
        self.assertEqual(r["status"], "applied")
        self.assertIn("Family-run taco shop", self.site())

    def test_photo_add_then_swap(self):
        r = self.apply([{"type": "photo",
                         "url": "https://cdn.example-host.dev/a.jpg"}])
        self.assertEqual(r["status"], "applied")
        self.assertIn("https://cdn.example-host.dev/a.jpg", self.site())
        r = self.apply([{"type": "photo",
                         "url": "https://cdn.example-host.dev/b.jpg"}],
                       request_id="req-2")
        self.assertEqual(r["status"], "applied")
        self.assertIn("https://cdn.example-host.dev/b.jpg", self.site())
        self.assertNotIn("a.jpg", self.site())

    def test_banner_add_replace_remove(self):
        r = self.apply([{"type": "banner", "text": "Now open Sundays!"}])
        self.assertEqual(r["status"], "applied")
        self.assertIn("Now open Sundays!", self.site())
        r = self.apply([{"type": "banner_remove"}], request_id="req-2")
        self.assertEqual(r["status"], "applied")
        self.assertNotIn("Now open Sundays!", self.site())

    def test_add_and_remove_sections(self):
        r = self.apply([
            {"type": "add_section", "section": "services",
             "items": ["Catering", "Food truck Fridays"]},
            {"type": "add_section", "section": "testimonials",
             "items": ["Best tacos in Riverside — Maria"]},
            {"type": "add_section", "section": "contact"}])
        self.assertEqual(r["status"], "applied")
        site = self.site()
        self.assertIn("Catering", site)
        self.assertIn("Best tacos in Riverside — Maria", site)
        self.assertIn("Contact us", site)
        r = self.apply([{"type": "remove_section",
                         "section": "services"}], request_id="req-2")
        self.assertEqual(r["status"], "applied")
        self.assertNotIn("Catering", self.site())

    def test_explicit_price_change(self):
        self.apply([{"type": "add_section", "section": "services",
                     "items": ["Taco plate $10"]}])
        r = self.apply([{"type": "price", "find": "$10",
                         "replace": "$12"}], request_id="req-2")
        self.assertEqual(r["status"], "applied")
        self.assertIn("Taco plate $12", self.site())


class TestFlagsPublishNothing(Sandbox):
    def assert_flagged_unchanged(self, result, before):
        self.assertEqual(result["status"], "flagged")
        self.assertTrue(result["reasons"])
        self.assertEqual(self.site(), before)
        queue = os.path.join(maintenance.DRAFTS_DIR,
                             f"REVIEW-QUEUE-{DATE}.md")
        with open(queue, encoding="utf-8") as f:
            self.assertIn("MAINTENANCE FLAGS", f.read())

    def test_free_text_redesign_flags(self):
        before = self.site()
        r = self.apply([], note="Make it look like Apple, add online "
                                "ordering and a loyalty program")
        self.assert_flagged_unchanged(r, before)

    def test_unknown_change_type_flags(self):
        before = self.site()
        r = self.apply([{"type": "online_ordering", "value": "yes"}])
        self.assert_flagged_unchanged(r, before)

    def test_missing_find_text_flags(self):
        before = self.site()
        r = self.apply([{"type": "text_replace", "find": "Sushi nights",
                         "replace": "Taco nights"}])
        self.assert_flagged_unchanged(r, before)
        self.assertIn("could not find", r["reasons"][0])

    def test_testimonials_without_client_words_flag(self):
        before = self.site()
        r = self.apply([{"type": "add_section",
                         "section": "testimonials"}])
        self.assert_flagged_unchanged(r, before)
        self.assertIn("never invent", r["reasons"][0])

    def test_price_touched_without_explicit_change_flags(self):
        self.apply([{"type": "add_section", "section": "services",
                     "items": ["Taco plate $10"]}])
        before = self.site()
        r = self.apply([{"type": "text_replace", "find": "Taco plate $10",
                         "replace": "Taco plate $99"}],
                       request_id="req-2")
        self.assert_flagged_unchanged(r, before)

    def test_one_bad_change_flags_whole_request(self):
        before = self.site()
        r = self.apply([
            {"type": "hours", "value": "Open 24 hours"},
            {"type": "text_replace", "find": "not on the site",
             "replace": "x"}])
        self.assert_flagged_unchanged(r, before)
        self.assertNotIn("Open 24 hours", self.site())

    def test_validation_failure_blocks_publish(self):
        before = self.site()
        r = self.apply([{"type": "banner", "text": "TODO add specials"}])
        self.assert_flagged_unchanged(r, before)
        self.assertIn("placeholder", " ".join(r["reasons"]))

    def test_unknown_slug_flags(self):
        before = self.site()
        r = self.apply([{"type": "hours", "value": "x"}],
                       slug="someone-elses-shop")
        self.assert_flagged_unchanged(r, before)

    def test_non_paying_client_flags(self):
        rows = tracker.load_tracker()
        rows[0]["plan_status"] = "cancelled"
        rows[0]["outcome"] = "closed"
        tracker.save_tracker(rows)
        before = self.site()
        r = self.apply([{"type": "hours", "value": "Open 24 hours"}])
        self.assert_flagged_unchanged(r, before)
        self.assertIn("not an active maintenance client",
                      r["reasons"][0])


class TestDedupeAndIntake(Sandbox):
    def test_duplicate_request_not_applied_twice(self):
        change = [{"type": "banner", "text": "Now open Sundays!"}]
        self.assertEqual(self.apply(change)["status"], "applied")
        again = self.apply(change)
        self.assertEqual(again["status"], "duplicate")
        self.assertEqual(self.site().count("Now open Sundays!"), 1)

    def test_queue_file_fallback(self):
        with open(maintenance.QUEUE_PATH, "w", encoding="utf-8") as f:
            json.dump([{"request_id": "queue-1", "client_slug": SLUG,
                        "changes": [{"type": "hours",
                                     "value": "Tue-Sun 10 AM-8 PM"}]}],
                      f)
        result = maintenance.process_queue(config=NO_WORKER, date=DATE)
        self.assertEqual(len(result["applied"]), 1)
        self.assertIn("Tue-Sun 10 AM-8 PM", self.site())
        with open(maintenance.QUEUE_PATH, encoding="utf-8") as f:
            self.assertEqual(json.load(f), [])

    def test_no_queue_file_clean_skip(self):
        result = maintenance.process_queue(config=NO_WORKER, date=DATE)
        self.assertTrue(result["skipped"])

    def test_fallback_link_is_prefilled_email(self):
        link = maintenance.request_link(NO_WORKER, "Joe's Tacos")
        self.assertTrue(link.startswith("mailto:"))
        link = maintenance.request_link(WORKER, "Joe's Tacos")
        self.assertEqual(
            link,
            "https://maintenance-form.example-host.dev"
            f"?client={SLUG}")


def mock_github(issues):
    calls = []

    def fetch(url, headers=None, data=None, method=None):
        calls.append((method or "GET", url,
                      json.loads(data) if data else None))
        if "/issues?" in url:
            return issues
        return {}
    fetch.calls = calls
    return fetch


def issue(number, request):
    return {"number": number,
            "body": "form request\n\n```json\n"
                    + json.dumps(request) + "\n```\n"}


class TestIssuePolling(Sandbox):
    ENV = {"GITHUB_TOKEN": "test-token",
           "GITHUB_REPOSITORY":
               "day-night-SandyCheeks/unsited-free-agency"}

    def test_applied_issue_commented_and_closed(self):
        fetch = mock_github([issue(7, {
            "client_slug": SLUG,
            "changes": [{"type": "hours",
                         "value": "Mon-Fri 8 AM-9 PM"}]})])
        result = maintenance.poll_issues(config=WORKER, date=DATE,
                                         env=self.ENV, fetch=fetch)
        self.assertEqual(len(result["applied"]), 1)
        self.assertIn("Mon-Fri 8 AM-9 PM", self.site())
        kinds = [(m, u.rsplit("/", 1)[-1]) for m, u, _ in fetch.calls]
        self.assertIn(("POST", "comments"), kinds)
        patch = [c for c in fetch.calls if c[0] == "PATCH"]
        self.assertEqual(patch[0][2], {"state": "closed"})

    def test_flagged_issue_commented_left_open(self):
        fetch = mock_github([issue(8, {
            "client_slug": SLUG, "changes": [],
            "note": "redesign everything"})])
        result = maintenance.poll_issues(config=WORKER, date=DATE,
                                         env=self.ENV, fetch=fetch)
        self.assertEqual(len(result["flagged"]), 1)
        self.assertFalse([c for c in fetch.calls if c[0] == "PATCH"])
        # Second poll: duplicate, no second comment.
        fetch2 = mock_github([issue(8, {
            "client_slug": SLUG, "changes": [],
            "note": "redesign everything"})])
        result2 = maintenance.poll_issues(config=WORKER, date=DATE,
                                          env=self.ENV, fetch=fetch2)
        self.assertEqual(result2["duplicate"], 1)
        self.assertEqual(len(fetch2.calls), 1)  # list only

    def test_no_token_clean_skip(self):
        def fetch(*a, **k):
            raise AssertionError("network touched without a token")
        result = maintenance.poll_issues(config=WORKER, date=DATE,
                                         env={}, fetch=fetch)
        self.assertTrue(result["skipped"])


class TestMaintenanceInvoiceLine(Sandbox):
    def build_maintenance_invoice(self, config):
        number, md_path, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=config, date=DATE,
            kind="maintenance", client_email="joe@example.com")
        with open(md_path, encoding="utf-8") as f:
            md = f.read()
        with open(html_path, encoding="utf-8") as f:
            html_doc = f.read()
        return md, html_doc, md_path

    def autocheck_invoice(self, md, md_path, config):
        row = tracker.load_tracker()[0]
        item = {"kind": "invoice", "invoice_kind": "maintenance",
                "business": "Joe's Tacos", "text": md, "path": md_path,
                "expected_total": 50, "tracker_row": row}
        return autocheck.check_item(item, config)

    def test_line_with_worker_link_and_exact_block(self):
        md, html_doc, md_path = self.build_maintenance_invoice(WORKER)
        self.assertIn("Website updates are included in your "
                      "maintenance — request changes anytime here: "
                      "https://maintenance-form.example-host.dev"
                      f"?client={SLUG}", md)
        self.assertIn("Website updates are included", html_doc)
        self.assertIn("Pay securely with Paypal: [Pay online here]"
                      "(https://paypal.me/CJohnNwankwo/50)", md)
        self.assertIn("Amount due: $50 USD", md)
        self.assertEqual(self.autocheck_invoice(md, md_path, WORKER), [])

    def test_line_fallback_without_worker(self):
        md, _, md_path = self.build_maintenance_invoice(NO_WORKER)
        self.assertIn("Website updates are included in your "
                      "maintenance — reply to this email", md)
        self.assertEqual(
            self.autocheck_invoice(md, md_path, NO_WORKER), [])

    def test_wrong_request_link_flagged(self):
        md, _, md_path = self.build_maintenance_invoice(WORKER)
        bad = md.replace(f"client={SLUG}", "client=someone-else")
        failures = self.autocheck_invoice(bad, md_path, WORKER)
        self.assertTrue(any("request-changes link" in f
                            for f in failures), failures)

    def test_missing_updates_line_flagged(self):
        md, _, md_path = self.build_maintenance_invoice(WORKER)
        bad = "\n".join(l for l in md.splitlines()
                        if "Website updates are included" not in l)
        failures = self.autocheck_invoice(bad, md_path, WORKER)
        self.assertTrue(any("updates-included line missing" in f
                            for f in failures), failures)


if __name__ == "__main__":
    unittest.main()
