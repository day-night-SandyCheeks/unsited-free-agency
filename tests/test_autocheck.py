"""Tests for autocheck.py — Jessica's Dec 12 ask: "there should be
something in the automation that auto checks it for me."

Every check gets a pass case and a fail case. Valid drafts are built
with the pack's real templates, then mutated to seed each defect.
Batch split, review-queue rendering, autopilot wiring, and a
300-draft scale run with seeded defects are covered end to end.

All offline. Fake businesses only (.example emails). No real business
is contacted, no network is touched, nothing sends.
"""

import os
import sys
import tempfile
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import autocheck  # noqa: E402
import autopilot  # noqa: E402
import delivery  # noqa: E402
import invoice  # noqa: E402
import pitch_with_site  # noqa: E402
import preview  # noqa: E402
import tracker  # noqa: E402

NO_HOSTING = {"preview_base_url": "", "delivered_base_url": "",
              "paypal_me": "https://paypal.me/CJohnNwankwo"}
HOSTING = {"preview_base_url": "https://previews.example-host.dev",
           "delivered_base_url": "https://sites.example-host.dev",
           "paypal_me": "https://paypal.me/CJohnNwankwo"}


def biz(name="Joe's Tacos", email="joe@example.com", **kw):
    b = {"name": name, "city": "Riverside", "phone": "+19515551234",
         "address": "1 Main St, Riverside, CA", "category": "bakery",
         "hours": "Mon-Sat 8 AM-4 PM", "email": email,
         "website": "", "status": "new"}
    b.update(kw)
    return b


def row(name="Joe's Tacos", outcome="new", email="joe@example.com", **kw):
    r = {k: "" for k in tracker.FIELDS}
    r.update({"business": name, "outcome": outcome, "email": email,
              "city": "Riverside", "category": "bakery",
              "phone": "+19515551234", "followups": "0"})
    r.update(kw)
    return r


def pitch_item(b=None, config=NO_HOSTING, text=None, **kw):
    b = b or biz()
    link = pitch_with_site.preview_link(b, config)
    if text is None:
        text = (f"To: {b['email']}\n"
                f"Subject: {pitch_with_site.email_subject(b)}\n\n"
                f"{pitch_with_site.email_body(b, link)}")
    item = {"kind": "pitch", "business": b["name"], "text": text,
            "path": f"drafts/2026-12-12-{pitch_with_site.slugify(b['name'])}-with-site.md",
            "email": b["email"], "phone": b["phone"],
            "category": b["category"], "city": b["city"],
            "tracker_row": row(b["name"], email=b["email"])}
    item.update(kw)
    return item


def followup_item(text=None, **kw):
    r = row(outcome="pitched", pitch_sent="2026-12-09")
    if text is None:
        text = ("To: joe@example.com\n"
                "Subject: Following up — your website preview for "
                "Joe's Tacos\n\n"
                + autopilot.followup_body(
                    {"business": "Joe's Tacos"}, None))
    item = {"kind": "followup", "business": "Joe's Tacos",
            "text": text, "path": "drafts/2026-12-12-joe-s-tacos-followup.md",
            "email": "joe@example.com", "tracker_row": r}
    item.update(kw)
    return item


def delivery_item(text=None, config=NO_HOSTING, **kw):
    base = (config.get("delivered_base_url") or "").rstrip("/")
    line = (f"Your website is live here: {base}/joe-s-tacos/"
            if base else
            "Your website is ready — the file is attached "
            "(/tmp/delivered/joe-s-tacos/index.html).")
    if text is None:
        text = f"""To: joe@example.com
Subject: Your website is ready — Joe's Tacos

Hi there,

Thank you — payment received. {line}

Your $50/month maintenance is running: hosting, updates and small
changes are handled for you, and I'll check the site every month.
Your next maintenance invoice ($50) will come around 2027-01-12.

Anything you'd like changed — hours, phone, wording — just reply to
this email and I'll take care of it.

Thanks for your business,
Jessica John-Nwankwo
Riverside, CA
"""
    item = {"kind": "delivery", "business": "Joe's Tacos",
            "text": text, "path": "drafts/2026-12-12-joe-s-tacos-delivery.md",
            "email": "joe@example.com",
            "tracker_row": row(outcome="closed",
                               paid_date="2026-12-12",
                               paid_amount="350")}
    item.update(kw)
    return item


def maintenance_item(invoice_text=None, text=None, **kw):
    reference = "Joe's Tacos — monthly website maintenance"
    link = invoice.pay_link("https://paypal.me/CJohnNwankwo", 50)
    if text is None:
        text = f"""To: joe@example.com
Subject: Website maintenance invoice INV-2026-0002 — Joe's Tacos

Hi there,

Your monthly website maintenance is due. Your site is hosted, checked
and kept up to date for you.

{invoice.payment_block_md(50, reference, link)}

The full invoice is attached (invoices/INV-2026-0002.md). Anything
you'd like changed on the site this month, just reply and I'll take
care of it.

Thank you,
Jessica John-Nwankwo
Riverside, CA
"""
    item = {"kind": "maintenance", "business": "Joe's Tacos",
            "text": text,
            "path": "drafts/2026-12-12-joe-s-tacos-maintenance-invoice.md",
            "email": "joe@example.com", "expected_total": 50,
            "tracker_row": row(outcome="active", plan_status="active",
                               paid_date="2026-11-12")}
    if invoice_text is not None:
        item["invoice_text"] = invoice_text
        item["invoice_path"] = \
            "invoices/INV-2026-0002-2026-12-12-joe-s-tacos-maintenance.md"
    item.update(kw)
    return item


class Sandbox(unittest.TestCase):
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
        for (mod_name, attr), val in self.saved.items():
            setattr(sys.modules[mod_name], attr, val)
        autopilot.load_businesses = self.orig_load
        autopilot.businesses_path = self.orig_path
        self.tmp.cleanup()

    def feed(self, businesses):
        autopilot.load_businesses = lambda path: businesses


class TestValidDraftsPass(Sandbox):
    def test_pitch_passes_no_hosting(self):
        self.assertEqual(
            autocheck.check_item(pitch_item(), NO_HOSTING), [])

    def test_pitch_passes_with_hosting_link(self):
        self.assertEqual(
            autocheck.check_item(pitch_item(config=HOSTING), HOSTING),
            [])

    def test_followup_passes(self):
        self.assertEqual(
            autocheck.check_item(followup_item(), NO_HOSTING), [])

    def test_delivery_passes(self):
        self.assertEqual(
            autocheck.check_item(delivery_item(), NO_HOSTING), [])
        self.assertEqual(
            autocheck.check_item(delivery_item(config=HOSTING),
                                 HOSTING), [])

    def test_maintenance_passes(self):
        self.assertEqual(
            autocheck.check_item(maintenance_item(), NO_HOSTING), [])

    def test_whatsapp_passes(self):
        b = biz()
        text = ("WhatsApp draft for Joe's Tacos (+19515551234)\n\n"
                + pitch_with_site.whatsapp_body(b, None))
        item = pitch_item(b, text=text, kind="whatsapp",
                          path="drafts/2026-12-12-joe-s-tacos-whatsapp.md")
        self.assertEqual(autocheck.check_item(item, NO_HOSTING), [])

    def test_build_invoice_md_and_html_pass(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=NO_HOSTING, date="2026-12-12",
            client_email="joe@example.com")
        for path in (md, html_path):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            item = {"kind": "invoice", "business": "Joe's Tacos",
                    "text": text, "path": path,
                    "email": "joe@example.com", "expected_total": 350,
                    "tracker_row": row(outcome="closed")}
            self.assertEqual(
                autocheck.check_item(item, NO_HOSTING), [], path)

    def test_maintenance_invoice_passes(self):
        number, md, html_path, total = invoice.build_invoice(
            "Joe's Tacos", config=NO_HOSTING, date="2026-12-12",
            kind="maintenance", client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        item = {"kind": "invoice", "business": "Joe's Tacos",
                "text": text, "path": md, "email": "joe@example.com",
                "expected_total": 50,
                "tracker_row": row(outcome="active",
                                   plan_status="active")}
        self.assertEqual(autocheck.check_item(item, NO_HOSTING), [])
        # And as the attachment on a maintenance draft.
        self.assertEqual(
            autocheck.check_item(maintenance_item(invoice_text=text),
                                 NO_HOSTING), [])


class TestNameAndPlaceholders(Sandbox):
    def test_wrong_business_in_draft_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace("Joe's Tacos",
                                            "Maria's Bakery")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("name-match")
                            for f in failures), failures)

    def test_filename_mismatch_flagged(self):
        item = pitch_item(path="drafts/2026-12-12-other-biz-with-site.md")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("filename" in f for f in failures),
                        failures)

    def test_placeholders_flagged(self):
        for bad in ("Hi [Name],", "TODO finish this",
                    "lorem ipsum dolor", "Hi {name},",
                    "made for your None business"):
            item = pitch_item()
            item["text"] = item["text"].replace("Hi there,", bad)
            failures = autocheck.check_item(item, NO_HOSTING)
            self.assertTrue(
                any(f.startswith("no-placeholders") for f in failures),
                (bad, failures))


class TestPrice(Sandbox):
    def test_wrong_price_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace("$300", "$250")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("price") and "$250" in f
                            for f in failures), failures)

    def test_missing_maintenance_price_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace(
            "plus $50 a month maintenance", "maintenance included")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("price") for f in failures),
                        failures)

    def test_50_without_month_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace("plus $50 a month maintenance",
                                            "plus $50 maintenance")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("per month" in f for f in failures),
                        failures)

    def test_invented_discount_flagged(self):
        item = pitch_item()
        item["text"] += "\nSpecial: normally $500, today only.\n"
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("$500" in f for f in failures), failures)


class TestInvoiceBlock(Sandbox):
    def _invoice_item(self, mutate=None, kind="build", total=350):
        number, md, html_path, _ = invoice.build_invoice(
            "Joe's Tacos", config=NO_HOSTING, date="2026-12-12",
            kind=kind, client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        if mutate:
            text = mutate(text)
        return {"kind": "invoice", "business": "Joe's Tacos",
                "text": text, "path": md, "email": "joe@example.com",
                "expected_total": total,
                "tracker_row": row(outcome="closed")}

    def test_wrong_paypal_handle_flagged(self):
        item = self._invoice_item(
            lambda t: t.replace("paypal.me/CJohnNwankwo",
                                "paypal.me/SomeoneElse"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("invoice-block" in f and "SomeoneElse" in f
                            for f in failures), failures)

    def test_link_amount_mismatch_flagged(self):
        item = self._invoice_item(
            lambda t: t.replace("paypal.me/CJohnNwankwo/350",
                                "paypal.me/CJohnNwankwo/300"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("link amount" in f for f in failures),
                        failures)

    def test_amount_due_mismatch_flagged(self):
        item = self._invoice_item(
            lambda t: t.replace("Amount due: $350 USD",
                                "Amount due: $300 USD"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("Amount due" in f for f in failures),
                        failures)

    def test_reference_without_client_flagged(self):
        item = self._invoice_item(
            lambda t: t.replace(
                "Reference: Joe's Tacos — website build + first month "
                "maintenance", "Reference: website project"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("Reference" in f for f in failures),
                        failures)

    def test_altered_wording_flagged(self):
        item = self._invoice_item(
            lambda t: t.replace("Pay securely with Paypal:",
                                "Pay here:"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("invoice-block")
                            for f in failures), failures)


class TestLinks(Sandbox):
    def test_unconfigured_hosting_with_link_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace(
            "The preview is ready — I'll send you the link as soon as "
            "it's published (today).",
            "Here it is: https://previews.example-host.dev/joe-s-tacos/")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("link") for f in failures),
                        failures)

    def test_wrong_preview_slug_flagged(self):
        item = pitch_item(config=HOSTING)
        item["text"] = item["text"].replace("/joe-s-tacos/",
                                            "/marias-bakery/")
        failures = autocheck.check_item(item, HOSTING)
        self.assertTrue(any(f.startswith("link") for f in failures),
                        failures)

    def test_fake_link_flagged(self):
        item = pitch_item()
        item["text"] += "\nSee https://example.com/joe-s-tacos\n"
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("fake" in f for f in failures), failures)

    def test_pitch_with_paypal_link_flagged(self):
        item = pitch_item()
        item["text"] += "\nPay here: https://paypal.me/CJohnNwankwo/350\n"
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("PayPal" in f for f in failures), failures)


class TestRecipient(Sandbox):
    def test_malformed_email_flagged(self):
        item = pitch_item(biz(email="not-an-email"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("recipient")
                            for f in failures), failures)

    def test_missing_to_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace("To: joe@example.com\n", "")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("recipient")
                            for f in failures), failures)

    def test_recipient_mismatch_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace("To: joe@example.com",
                                            "To: wrong@example.com")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("tracker has" in f for f in failures),
                        failures)


class TestState(Sandbox):
    def test_pitch_already_pitched_flagged(self):
        item = pitch_item(tracker_row=row(outcome="pitched",
                                          pitch_sent="2026-12-09"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("dedupe/state")
                            for f in failures), failures)

    def test_pitch_opted_out_flagged(self):
        item = pitch_item(tracker_row=row(outcome="opted_out"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("opted out" in f for f in failures),
                        failures)

    def test_pitch_closed_client_flagged(self):
        item = pitch_item(tracker_row=row(outcome="closed"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("dedupe/state")
                            for f in failures), failures)

    def test_missing_tracker_row_flagged(self):
        item = pitch_item(tracker_row=None)
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("not in the tracker" in f
                            for f in failures), failures)

    def test_followup_not_pitched_flagged(self):
        item = followup_item(tracker_row=row(outcome="new"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("dedupe/state")
                            for f in failures), failures)

    def test_second_followup_flagged(self):
        item = followup_item(
            tracker_row=row(outcome="pitched",
                            pitch_sent="2026-12-01", followups="1"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("one follow-up" in f for f in failures),
                        failures)

    def test_delivery_unpaid_flagged(self):
        item = delivery_item(tracker_row=row(outcome="closed"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("never deliver unpaid" in f
                            for f in failures), failures)

    def test_invoice_already_paid_flagged(self):
        number, md, _, _ = invoice.build_invoice(
            "Joe's Tacos", config=NO_HOSTING, date="2026-12-12",
            client_email="joe@example.com")
        with open(md, encoding="utf-8") as f:
            text = f.read()
        item = {"kind": "invoice", "business": "Joe's Tacos",
                "text": text, "path": md, "email": "joe@example.com",
                "expected_total": 350,
                "tracker_row": row(outcome="closed",
                                   paid_date="2026-12-12")}
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("already paid" in f for f in failures),
                        failures)

    def test_maintenance_cancelled_flagged(self):
        item = maintenance_item(
            tracker_row=row(outcome="active", plan_status="cancelled",
                            paid_date="2026-11-12"))
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any("cancelled" in f for f in failures),
                        failures)


class TestClaimsAndShape(Sandbox):
    def test_invented_claims_flagged(self):
        for claim in ("You're a 5-star bakery!",
                      "With 120 reviews, customers love you.",
                      "Rated 4.9/5 by locals.",
                      "An award-winning spot."):
            item = pitch_item()
            item["text"] = item["text"].replace("Hi there,",
                                                f"Hi there,\n\n{claim}")
            failures = autocheck.check_item(item, NO_HOSTING)
            self.assertTrue(
                any(f.startswith("invented-claims") for f in failures),
                (claim, failures))

    def test_business_name_with_claim_words_passes(self):
        # The business's own name is not an invented claim.
        for name in ("#1 Nails", "Best Cuts Barbershop"):
            b = biz(name=name, email="shop@example.com")
            item = pitch_item(b)
            self.assertEqual(
                autocheck.check_item(item, NO_HOSTING), [], name)

    def test_duplicated_paragraph_flagged(self):
        item = pitch_item()
        # Duplicate a whole real paragraph (the duplicate-draft bug).
        para = item["text"].split("\n\n")[2]
        self.assertGreater(len(para), 40)
        item["text"] = item["text"] + "\n" + para + "\n"
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("duplicated-paragraph")
                            for f in failures), failures)

    def test_truncated_draft_flagged(self):
        item = pitch_item(text="To: joe@example.com\nSubject: hi\n")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("length") for f in failures),
                        failures)

    def test_missing_signature_flagged(self):
        item = pitch_item()
        item["text"] = item["text"].replace("Jessica John-Nwankwo",
                                            "Jessica")
        failures = autocheck.check_item(item, NO_HOSTING)
        self.assertTrue(any(f.startswith("signature")
                            for f in failures), failures)


class TestBatchAndQueue(Sandbox):
    def test_duplicate_in_batch_flagged(self):
        items = [pitch_item(), pitch_item()]
        passed, flagged = autocheck.check_batch(items, NO_HOSTING)
        self.assertEqual((len(passed), len(flagged)), (1, 1))
        self.assertTrue(any("second pitch draft" in f
                            for f in flagged[0]["failures"]))

    def test_shared_inbox_flagged(self):
        a = pitch_item(biz("Joe's Tacos", "owner@example.com"))
        b = pitch_item(biz("Joe's Bakery", "owner@example.com"))
        passed, flagged = autocheck.check_batch([a, b], NO_HOSTING)
        self.assertEqual((len(passed), len(flagged)), (0, 2))
        self.assertTrue(all(any("shared inbox" in f
                                for f in e["failures"])
                            for e in flagged))

    def test_queue_render_split(self):
        good = pitch_item()
        bad = pitch_item(biz("Maria's Bakery", "maria@example.com"))
        bad["text"] = bad["text"].replace("$300", "$199")
        passed, flagged = autocheck.check_batch([good, bad],
                                                NO_HOSTING)
        queue = autocheck.render_review_queue(passed, flagged,
                                              "2026-12-12")
        self.assertIn("PASSED auto-checks (1)", queue)
        self.assertIn("APPROVE ALL 1 PASSED DRAFTS", queue)
        self.assertIn("FLAGGED — needs your eyes (1)", queue)
        self.assertIn("FAILED price: found $199", queue)
        self.assertIn("Nothing sends until you send it", queue)


class TestAutopilotWiring(Sandbox):
    def test_run_splits_queue_and_report(self):
        # One clean business, one with a malformed email, one the
        # tracker says opted out (csv still says new — the safety net).
        tracker.save_tracker([row("Opted Out Gym", outcome="opted_out",
                                  email="gym@example.com")])
        self.feed([
            biz("Good Bakery", "good@example.com"),
            biz("Bad Email Cafe", "not-an-email"),
            biz("Opted Out Gym", "gym@example.com"),
        ])
        result = autopilot.run(date="2026-12-12")
        self.assertEqual(len(result["pitched"]), 3)
        passed = result["autocheck_passed"]
        flagged = result["autocheck_flagged"]
        self.assertEqual([e["business"] for e in passed],
                         ["Good Bakery"])
        self.assertEqual({e["business"] for e in flagged},
                         {"Bad Email Cafe", "Opted Out Gym"})
        reasons = {e["business"]: e["failures"] for e in flagged}
        self.assertTrue(any(f.startswith("recipient")
                            for f in reasons["Bad Email Cafe"]))
        self.assertTrue(any("opted out" in f
                            for f in reasons["Opted Out Gym"]))
        with open(result["review_queue"], encoding="utf-8") as f:
            queue = f.read()
        self.assertIn("PASSED auto-checks (1)", queue)
        self.assertIn("FLAGGED — needs your eyes (2)", queue)
        with open(result["report"], encoding="utf-8") as f:
            report = f.read()
        self.assertIn("Auto-check: 1 drafts PASSED", report)
        self.assertIn("2 FLAGGED", report)

    def test_run_300_clean_all_pass_batch(self):
        self.feed([biz(f"Biz {i:04d}", f"biz{i:04d}@example.com")
                   for i in range(300)])
        result = autopilot.run(date="2026-12-12")
        self.assertEqual(len(result["pitched"]), 300)
        self.assertEqual(len(result["autocheck_passed"]), 300)
        self.assertEqual(len(result["autocheck_flagged"]), 0)
        with open(result["review_queue"], encoding="utf-8") as f:
            queue = f.read()
        self.assertIn("APPROVE ALL 300 PASSED DRAFTS", queue)


class TestScaleSeededDefects(Sandbox):
    def test_300_drafts_15_seeded_defects_caught(self):
        items = []
        for i in range(300):
            items.append(pitch_item(
                biz(f"Biz {i:04d}", f"biz{i:04d}@example.com")))
        # Seed 15 defects, 3 of each class, at known positions.
        defects = {}
        for i in (10, 110, 210):      # wrong price
            items[i]["text"] = items[i]["text"].replace("$300", "$275")
            defects[i] = "price"
        for i in (20, 120, 220):      # placeholder
            items[i]["text"] = items[i]["text"].replace(
                "Hi there,", "Hi [Name],")
            defects[i] = "no-placeholders"
        for i in (30, 130, 230):      # invented claim
            items[i]["text"] = items[i]["text"].replace(
                "Hi there,", "Hi there,\n\nYou're a 5-star business!")
            defects[i] = "invented-claims"
        for i in (40, 140, 240):      # malformed recipient
            items[i]["text"] = items[i]["text"].replace(
                f"To: biz{i:04d}@example.com", "To: not-an-email")
            items[i]["email"] = "not-an-email"
            defects[i] = "recipient"
        for i in (50, 150, 250):      # already pitched in tracker
            items[i]["tracker_row"] = row(
                f"Biz {i:04d}", outcome="pitched",
                email=f"biz{i:04d}@example.com",
                pitch_sent="2026-12-09")
            defects[i] = "dedupe/state"

        start = time.time()
        passed, flagged = autocheck.check_batch(items, NO_HOSTING)
        elapsed = time.time() - start

        self.assertEqual(len(passed), 285)
        self.assertEqual(len(flagged), 15)
        flagged_by_name = {e["business"]: e["failures"]
                           for e in flagged}
        for i, check in defects.items():
            failures = flagged_by_name[f"Biz {i:04d}"]
            self.assertTrue(
                any(f.startswith(check) for f in failures),
                (i, check, failures))
        # Checking 300 drafts must stay effectively instant.
        self.assertLess(elapsed, 5.0)


if __name__ == "__main__":
    unittest.main()
