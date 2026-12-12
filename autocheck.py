"""Auto-checker — every draft checked before it reaches Jessica.

Jessica, Dec 12: "For 300 to approve that's crazy there should be
something in the automation that auto checks it for me." This is that
something. The daily run writes up to 300 pitch drafts plus follow-ups,
invoices, delivery notes and maintenance drafts; this module checks
EVERY one of them against the tracker and her fixed specs, then splits
the review queue in two:

  PASSED   every check green — she batch-approves the whole set in ONE
           decision instead of reading 300 drafts.
  FLAGGED  at least one check failed, with the exact failed check named
           — she reviews only these.

Checks (each failure names its check):
  name-match       the draft is actually about this business (name in
                   subject/body, slug in filename, Bill-to on invoices)
  no-placeholders  no [Name] / TODO / lorem / {unfilled} / None artifacts
  price            exactly $300 + $50/month wherever money appears;
                   no other amount, none missing, $50 tied to "month"
  invoice-block    her exact payment wording, PayPal.me/CJohnNwankwo
                   link amount == Amount due == expected total,
                   Reference names the client; first invoice also
                   carries the finished-site line with the client's
                   correct delivered URL (when hosting is configured);
                   maintenance invoice carries the updates-included
                   line with the client's correct request link (when
                   the request form is configured); a Stripe payment
                   link, when configured for that amount, must be
                   present and exact — a wrong or unconfigured Stripe
                   link flags, and pitches never carry payment links
  link             preview/delivered link is the real configured URL
                   for this business, or absent — never fake/broken
  recipient        To: email exists, is well-formed, and is the
                   tracker's email for this business
  dedupe/state     not already pitched / closed / opted out (pitch),
                   actually pitched before (follow-up), not already
                   paid (invoice), actually paid (delivery — never
                   deliver unpaid), active client (maintenance);
                   no duplicate draft or shared inbox in today's batch
  invented-claims  no fake reviews, ratings, stars, awards or
                   guarantees about the business
  length/dup       sane length for the kind; no duplicated paragraph
                   (the duplicate-draft bug class); signature present

What it cannot verify, stated plainly: whether a service list matches
reality, or whether the business truly has no website. Templates only
use real public info (name/category/city/hours/phone); the checker
verifies the draft stayed inside that and inside her specs.

SENDS STAY GATED. Nothing here sends anything, and passing every check
does not send a draft either — batch approval is still Jessica's
decision, and she sends. Bulk auto-sending cold email from her Gmail
risks spam flags and a locked account; that is exactly what this pack
refuses to do. The speed-up is one approval decision, not auto-send.

Usage:
    python autocheck.py --file drafts/2026-12-12-joes-tacos-with-site.md \
        --business "Joe's Tacos" --kind pitch
    # exit 0 = passed every check; exit 1 = flagged, reasons printed
"""

import argparse
import html as html_lib
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from pitch_with_site import load_config, slugify  # noqa: E402

WEBSITE_PRICE_USD = 300
MAINTENANCE_MONTHLY_USD = 50
FIRST_INVOICE_USD = WEBSITE_PRICE_USD + MAINTENANCE_MONTHLY_USD  # 350
DEFAULT_PAYPAL_HANDLE = "CJohnNwankwo"

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
URL_RE = re.compile(r"https?://[^\s)>\]\"'<]+")
MONEY_RE = re.compile(r"\$\s?([\d,]+(?:\.\d{1,2})?)")
MD_LINK_RE = re.compile(r"\[[^\]]*\]\([^)]*\)")

# Sane character bounds per draft kind — catches truncation and the
# duplicated-body bug without policing her wording.
LENGTH_BOUNDS = {
    "pitch": (300, 3000),
    "followup": (250, 2500),
    "whatsapp": (80, 1000),
    "invoice": (350, 5000),
    "maintenance": (200, 2500),
    "delivery": (250, 2500),
}

# Money allowed / required per kind. Her fixed price (Dec 11) is the
# only money that may ever appear; anything else is invented or stale.
def _price_rules(kind, expected_total):
    if kind in ("pitch", "followup", "whatsapp"):
        return {300, 50}, {300, 50}, True   # $50 must say "month"
    if kind == "invoice" and expected_total == FIRST_INVOICE_USD:
        return {300, 50, 350}, {300, 50, 350}, False
    if kind == "invoice":
        return {expected_total}, {expected_total}, False
    if kind == "maintenance":
        return {50}, {50}, False
    if kind == "delivery":
        return {50}, {50}, True
    return set(), set(), False


PLACEHOLDER_PATTERNS = [
    (re.compile(r"\[[^\]]{1,60}\]"), "bracketed placeholder"),
    (re.compile(r"(?i)\bTODO\b|\bTBD\b|\bFIXME\b"), "TODO/TBD marker"),
    (re.compile(r"(?i)lorem\s+ipsum"), "lorem ipsum filler"),
    (re.compile(r"\{\{[^}]*\}\}|\{[a-z_][a-z0-9_]*\}"),
     "unfilled template field"),
    (re.compile(r"(?i)<insert[^>]*>"), "<insert ...> placeholder"),
    (re.compile(r"\bX{3,}\b"), "XXX placeholder"),
    (re.compile(r"\bNone\b"), "'None' artifact (empty field leaked in)"),
]

CLAIM_PATTERNS = [
    (re.compile(r"\b\d(?:\.\d)?\s*(?:/|out of)\s*5\b"), "star rating"),
    (re.compile(r"★|⭐"), "star symbol"),
    (re.compile(r"(?i)\b(?:five|\d)[-\s]star\b"), "star claim"),
    (re.compile(r"(?i)\b\d+\s+(?:google\s+)?reviews?\b"),
     "review-count claim"),
    (re.compile(r"(?i)\btestimonials?\b"), "testimonial claim"),
    (re.compile(r"(?i)award[-\s]winning"), "award claim"),
    (re.compile(r"(?i)best in town"), "'best in town' claim"),
    (re.compile(r"(?i)\btop[-\s]rated\b|\bhighly rated\b"),
     "rated claim"),
    (re.compile(r"(?i)customers love"), "'customers love' claim"),
    (re.compile(r"(?i)\bvoted best\b"), "'voted best' claim"),
    (re.compile(r"#1\b"), "'#1' claim"),
    (re.compile(r"(?i)\bguarantee[ds]?\b"), "guarantee claim"),
]

FAKE_LINK_MARKERS = ("example.com", "example.org", "localhost",
                     "127.0.0.1", "yoursite", "your-site",
                     "placeholder", "domain.com")


def _amounts(text):
    out = []
    for raw in MONEY_RE.findall(text):
        try:
            out.append(int(float(raw.replace(",", ""))))
        except ValueError:
            continue
    return out


def _paypal_handle(config):
    me = (config or {}).get("paypal_me") or ""
    m = re.search(r"paypal\.me/([^/\s]+)", me)
    return m.group(1) if m else DEFAULT_PAYPAL_HANDLE


def _stripe_link(config, total):
    """Configured Stripe Payment Link for this amount, or ""."""
    return ((config or {}).get(f"stripe_payment_link_{int(total)}")
            or "").strip()


def _stripe_urls(text):
    return [u for u in URL_RE.findall(text)
            if u.startswith("https://buy.stripe.com/")]


def _check_name(item, text):
    failures = []
    name = (item.get("business") or "").strip()
    if not name:
        return ["name-match: no business name on the draft item"]
    if name.lower() not in text.lower():
        failures.append(
            f"name-match: draft never mentions \"{name}\" — wrong "
            f"business or empty template field")
    path = item.get("path") or ""
    if path and slugify(name) not in os.path.basename(path):
        failures.append(
            f"name-match: filename {os.path.basename(path)} does not "
            f"match business \"{name}\"")
    if item.get("kind") == "invoice":
        m = re.search(r"\*\*Bill to:\*\*\s*(.+)", text)
        if m and m.group(1).strip().lower() != name.lower():
            failures.append(
                f"name-match: invoice Bill-to is "
                f"\"{m.group(1).strip()}\", not \"{name}\"")
    return failures


def _check_placeholders(text):
    # Markdown links legitimately use brackets ([Pay online here](url));
    # strip them before hunting for leftover [placeholder] text.
    stripped = MD_LINK_RE.sub("", text)
    failures = []
    for pattern, label in PLACEHOLDER_PATTERNS:
        m = pattern.search(stripped)
        if m:
            failures.append(
                f"no-placeholders: {label} found: \"{m.group(0)}\"")
    return failures


def _check_price(item, text):
    kind = item.get("kind")
    expected_total = item.get("expected_total")
    if kind == "invoice" and expected_total is None:
        expected_total = FIRST_INVOICE_USD
    if kind == "maintenance" and expected_total is None:
        expected_total = MAINTENANCE_MONTHLY_USD
    allowed, required, month_context = _price_rules(kind, expected_total)
    amounts = _amounts(text)
    failures = []
    for amt in sorted(set(amounts) - allowed):
        failures.append(
            f"price: found ${amt} — only $300 + $50/month may appear")
    for amt in sorted(required - set(amounts)):
        failures.append(f"price: ${amt} is missing from the draft")
    if month_context and 50 in amounts:
        if not re.search(r"\$50\s*(?:/|a\s+|per\s+)month", text):
            failures.append(
                "price: $50 appears without saying it is per month")
    return failures


def _check_invoice_block(item, text, config):
    """Her exact payment wording, right handle, right amount/reference."""
    kind = item.get("kind")
    if kind not in ("invoice", "maintenance"):
        return []
    expected_total = item.get("expected_total")
    if expected_total is None:
        expected_total = (FIRST_INVOICE_USD if kind == "invoice"
                          else MAINTENANCE_MONTHLY_USD)
    handle = _paypal_handle(config)
    name = (item.get("business") or "").strip()
    failures = []
    is_html = "<html" in text[:300].lower()
    if is_html:
        link_m = re.search(
            r'Pay securely with Paypal:\s*<a href="'
            r'(https://paypal\.me/([^/"]+)/(\d+))">Pay online here</a>',
            text)
        due_m = re.search(r"Amount due:\s*\$(\d+)\s*USD", text)
        ref_m = re.search(r"Reference:\s*([^<]+)", text)
    else:
        link_m = re.search(
            r"^Pay securely with Paypal: \[Pay online here\]"
            r"\((https://paypal\.me/([^/)\s]+)/(\d+))\)\s*$",
            text, re.M)
        due_m = re.search(r"^Amount due:\s*\$(\d+)\s*USD\s*$",
                          text, re.M)
        ref_m = re.search(r"^Reference:\s*(.+)$", text, re.M)
    if not link_m:
        failures.append(
            "invoice-block: exact line 'Pay securely with Paypal: "
            "Pay online here' with a paypal.me link is missing or "
            "altered")
    else:
        if link_m.group(2) != handle:
            failures.append(
                f"invoice-block: PayPal link goes to "
                f"paypal.me/{link_m.group(2)}, not "
                f"paypal.me/{handle}")
        if int(link_m.group(3)) != expected_total:
            failures.append(
                f"invoice-block: PayPal link amount "
                f"${link_m.group(3)} != expected ${expected_total}")
    if not due_m:
        failures.append(
            "invoice-block: 'Amount due: $<amount> USD' line missing")
    elif int(due_m.group(1)) != expected_total:
        failures.append(
            f"invoice-block: Amount due ${due_m.group(1)} != "
            f"expected ${expected_total}")
    if not ref_m:
        failures.append("invoice-block: Reference line missing")
    elif name and name.lower() not in ref_m.group(1).lower():
        failures.append(
            f"invoice-block: Reference \"{ref_m.group(1).strip()}\" "
            f"does not name the client \"{name}\"")
    # Stripe: when her Payment Link for this amount is configured,
    # the invoice must offer it exactly (both ways to pay); any
    # other Stripe link — wrong amount's link, someone else's link,
    # or a Stripe link before she configured one — flags. Money
    # must never route to a link she did not set.
    configured_stripe = _stripe_link(config, expected_total)
    stripe_urls = _stripe_urls(text)
    if configured_stripe:
        if configured_stripe not in stripe_urls:
            failures.append(
                "invoice-block: Stripe payment link missing or "
                f"wrong (expected {configured_stripe}) — the "
                f"invoice must offer card/wallet/bank payment at "
                f"her exact link for ${expected_total}")
        wrong = [u for u in stripe_urls if u != configured_stripe]
        if wrong:
            failures.append(
                f"invoice-block: unexpected Stripe link {wrong[0]} "
                f"— only her configured link for "
                f"${expected_total} belongs here")
    elif stripe_urls:
        failures.append(
            f"invoice-block: Stripe link {stripe_urls[0]} present "
            f"but no Stripe link is configured for "
            f"${expected_total} — unconfigured payment links never "
            f"go out")
    # First invoice: the client must already hold their finished-site
    # link, so delivery needs no post-payment email. Required exactly
    # when delivered hosting is configured — never a fake URL before.
    invoice_kind = item.get("invoice_kind") or (
        "maintenance" if expected_total == MAINTENANCE_MONTHLY_USD
        else "build")
    base = ((config or {}).get("delivered_base_url") or "").rstrip("/")
    if kind == "invoice" and invoice_kind == "build" and base and name:
        expected_url = f"{base}/{slugify(name)}/"
        line = ("Once your payment clears, your finished website "
                f"goes live here: {expected_url}")
        if line not in text:
            if "goes live here:" in text:
                failures.append(
                    "invoice-block: finished-site line has the wrong "
                    f"delivered URL (expected {expected_url}) — the "
                    f"client would get someone else's link or a dead "
                    f"one")
            else:
                failures.append(
                    "invoice-block: finished-site line missing — the "
                    "first invoice must tell the client their site "
                    f"goes live at {expected_url} once payment clears")
    # Maintenance invoice: updates are included and the client must
    # be told where to ask. With the request form configured, the
    # link must be this client's own; before that, the reply-by-
    # email wording is the honest fallback.
    if kind == "invoice" and invoice_kind == "maintenance" and name:
        if "Website updates are included in your maintenance" \
                not in text:
            failures.append(
                "invoice-block: updates-included line missing — the "
                "maintenance invoice must tell the client website "
                "updates are included and where to request them")
        req_base = ((config or {}).get("maintenance_request_url")
                    or "").strip()
        if req_base:
            sep = "&" if "?" in req_base else "?"
            expected_req = (f"{req_base.rstrip('/')}{sep}"
                            f"client={slugify(name)}")
            if expected_req not in text:
                failures.append(
                    "invoice-block: request-changes link is wrong "
                    f"or missing (expected {expected_req}) — the "
                    f"client could not ask for their included "
                    f"updates, or would ask on someone else's site")
    return failures


def _request_url(config, slug):
    """Client's change-request form URL, or "" in fallback mode."""
    base = ((config or {}).get("maintenance_request_url") or "").strip()
    if not base:
        return ""
    sep = "&" if "?" in base else "?"
    return f"{base.rstrip('/')}{sep}client={slug}"

def _check_links(item, text, config):
    kind = item.get("kind")
    name = item.get("business") or ""
    slug = slugify(name)
    urls = URL_RE.findall(text)
    failures = []
    for url in urls:
        if any(marker in url.lower() for marker in FAKE_LINK_MARKERS):
            failures.append(f"link: fake/placeholder link: {url}")
    real_urls = [u for u in urls
                 if not any(m in u.lower() for m in FAKE_LINK_MARKERS)]
    handle = _paypal_handle(config)
    paypal_urls = [u for u in real_urls
                   if u.startswith(f"https://paypal.me/{handle}/")]
    stripe_urls = [u for u in real_urls
                   if u.startswith("https://buy.stripe.com/")]
    other_urls = [u for u in real_urls
                  if u not in paypal_urls and u not in stripe_urls]

    if kind in ("pitch", "followup", "whatsapp"):
        base = ((config or {}).get("preview_base_url") or "").rstrip("/")
        expected = f"{base}/{slug}/" if base else None
        if paypal_urls:
            failures.append(
                "link: pitch contains a PayPal payment link — pitches "
                "never ask for payment")
        if stripe_urls:
            failures.append(
                "link: pitch contains a Stripe payment link — "
                "pitches never ask for payment")
        if expected is None and other_urls:
            failures.append(
                f"link: preview hosting is not set up yet but the "
                f"draft contains a link ({other_urls[0]}) — it would "
                f"be fake or broken")
        elif expected is not None:
            if not other_urls:
                failures.append(
                    f"link: preview link missing (expected {expected})")
            elif other_urls != [expected]:
                failures.append(
                    f"link: preview link {other_urls} is not this "
                    f"business's preview ({expected})")
    elif kind == "delivery":
        base = ((config or {}).get("delivered_base_url") or "").rstrip("/")
        expected = f"{base}/{slug}/" if base else None
        if paypal_urls:
            failures.append(
                "link: delivery note contains a PayPal payment link — "
                "the client already paid")
        if stripe_urls:
            failures.append(
                "link: delivery note contains a Stripe payment "
                "link — the client already paid")
        # Allowed besides the delivered link: this client's own
        # change-request form link (updates included).
        req = _request_url(config, slug)
        allowed = {u for u in (expected, req) if u}
        unexpected = [u for u in other_urls if u not in allowed]
        if expected is None and unexpected:
            failures.append(
                f"link: delivered hosting is not set up yet but the "
                f"draft contains a link ({unexpected[0]}) — it would "
                f"be fake or broken")
        elif expected is not None and expected not in other_urls:
            failures.append(
                f"link: delivered-site link {other_urls} is not this "
                f"client's site ({expected})")
        elif unexpected:
            failures.append(
                f"link: unexpected link in delivery note: "
                f"{unexpected[0]} (only the client's delivered-site "
                f"and change-request links belong here)")
    elif kind in ("invoice", "maintenance"):
        # Non-payment links allowed: this client's own delivered-site
        # URL (first invoice) and their change-request form link
        # (maintenance). PayPal/Stripe link exactness is checked in
        # _check_invoice_block. Nothing else belongs here.
        base = ((config or {}).get("delivered_base_url")
                or "").rstrip("/")
        allowed = {f"{base}/{slug}/"} if base else set()
        invoice_kind = item.get("invoice_kind") or (
            "maintenance" if kind == "maintenance" else "build")
        if invoice_kind == "maintenance":
            req = _request_url(config, slug)
            if req:
                allowed.add(req)
        unexpected = [u for u in other_urls if u not in allowed]
        if unexpected:
            failures.append(
                f"link: unexpected link in invoice draft: "
                f"{unexpected[0]} (only the PayPal link, her exact "
                f"Stripe link, the client's own delivered-site "
                f"link, and their change-request link belong here)")
    return failures


def _check_recipient(item, text):
    kind = item.get("kind")
    failures = []
    row = item.get("tracker_row") or {}
    if kind == "whatsapp":
        phone = re.sub(r"\D", "", item.get("phone") or
                       row.get("phone") or "")
        if len(phone) < 7:
            failures.append(
                "recipient: no usable phone number for the WhatsApp "
                "draft")
        return failures
    if kind == "invoice":
        m = re.search(r"\*\*Bill to:\*\*[^\n]*\n([^\n]*)", text)
        bill_email = (m.group(1).strip() if m else "")
        if bill_email and not EMAIL_RE.match(bill_email):
            failures.append(
                f"recipient: Bill-to email \"{bill_email}\" is not "
                f"well-formed")
        tracker_email = (row.get("email") or "").strip()
        if bill_email and tracker_email and \
                bill_email.lower() != tracker_email.lower():
            failures.append(
                f"recipient: invoice goes to {bill_email} but the "
                f"tracker has {tracker_email} for this business")
        return failures
    # Email drafts: pitch / followup / delivery / maintenance.
    m = re.search(r"^To:\s*(\S+)\s*$", text, re.M)
    if not m:
        return ["recipient: no 'To:' line — draft has no recipient"]
    to_email = m.group(1).strip()
    if not EMAIL_RE.match(to_email):
        failures.append(
            f"recipient: \"{to_email}\" is not a well-formed email "
            f"address")
    expected = (item.get("email") or row.get("email") or "").strip()
    if expected and to_email.lower() != expected.lower():
        failures.append(
            f"recipient: draft is addressed to {to_email} but the "
            f"tracker has {expected} for this business")
    return failures


def _check_state(item):
    """Tracker state must allow this draft. State is read from the
    pre-run snapshot autopilot passes in, so marks the run itself made
    (follow-up counted, delivery flipped active) do not self-flag."""
    kind = item.get("kind")
    row = item.get("tracker_row")
    if row is None:
        return ["dedupe/state: business is not in the tracker — "
                "cannot verify it was not already pitched/opted out"]
    outcome = (row.get("outcome") or "new").strip().lower()
    failures = []
    if kind in ("pitch", "whatsapp"):
        if outcome == "opted_out":
            failures.append(
                "dedupe/state: business opted out — do not pitch")
        elif outcome in ("pitched", "replied"):
            failures.append(
                f"dedupe/state: already {outcome} — pitching again "
                f"would double-contact them")
        elif outcome in ("closed", "active"):
            failures.append(
                f"dedupe/state: already a {outcome} client — a cold "
                f"pitch makes no sense")
        elif outcome == "resting":
            failures.append(
                "dedupe/state: business is resting (follow-up done, "
                "no reply) — leave them alone")
        if (row.get("pitch_sent") or "").strip():
            failures.append(
                f"dedupe/state: pitch already sent on "
                f"{row.get('pitch_sent')}")
    elif kind == "followup":
        if outcome != "pitched":
            failures.append(
                f"dedupe/state: follow-up drafted but tracker outcome "
                f"is \"{outcome}\", not pitched")
        try:
            n = int(row.get("followups") or 0)
        except ValueError:
            n = 0
        if n >= 1:
            failures.append(
                "dedupe/state: follow-up already sent once — her rule "
                "is one follow-up, then rest")
    elif kind == "invoice":
        # A maintenance invoice attached to a maintenance draft is
        # checked as kind="invoice" too, but its state rules differ:
        # that client HAS paid (for the build) — that is exactly who
        # gets a $50 maintenance invoice. Only a build invoice must
        # never go to someone who already paid.
        invoice_kind = item.get("invoice_kind") or (
            "maintenance" if item.get("expected_total") ==
            MAINTENANCE_MONTHLY_USD else "build")
        if invoice_kind == "maintenance":
            plan = (row.get("plan_status") or "").strip().lower()
            if plan in ("paused", "cancelled"):
                failures.append(
                    f"dedupe/state: maintenance plan is {plan} — do "
                    f"not invoice")
            elif plan != "active" and outcome != "active":
                failures.append(
                    "dedupe/state: maintenance invoice for a client "
                    "who is not active")
        else:
            if outcome in ("opted_out", "resting"):
                failures.append(
                    f"dedupe/state: invoicing a business marked "
                    f"\"{outcome}\"")
            if (row.get("paid_date") or "").strip():
                failures.append(
                    f"dedupe/state: client already paid on "
                    f"{row.get('paid_date')} — do not invoice again")
    elif kind == "maintenance":
        plan = (row.get("plan_status") or "").strip().lower()
        if plan in ("paused", "cancelled"):
            failures.append(
                f"dedupe/state: maintenance plan is {plan} — do not "
                f"invoice")
        elif plan != "active" and outcome != "active":
            failures.append(
                "dedupe/state: maintenance invoice for a client who "
                "is not active")
    elif kind == "delivery":
        if not (row.get("paid_date") or "").strip():
            failures.append(
                "dedupe/state: delivery drafted but no payment is "
                "recorded — never deliver unpaid")
        if outcome == "opted_out":
            failures.append(
                "dedupe/state: delivering to a business marked "
                "opted_out")
    return failures


def _check_claims(item, text):
    name = (item.get("business") or "").strip()
    scan = text
    if name:
        # A business may legitimately be called e.g. "Best Cuts" or
        # "#1 Nails" — its own name is not an invented claim.
        scan = re.sub(re.escape(name), " ", scan, flags=re.I)
    failures = []
    for pattern, label in CLAIM_PATTERNS:
        m = pattern.search(scan)
        if m:
            failures.append(
                f"invented-claims: {label} found: \"{m.group(0)}\" — "
                f"drafts may not invent reviews/ratings/awards")
    return failures


def _check_length_dup_signature(item, text):
    kind = item.get("kind")
    failures = []
    low, high = LENGTH_BOUNDS.get(kind, (100, 5000))
    if len(text) < low:
        failures.append(
            f"length: draft is only {len(text)} characters "
            f"(minimum sane {low}) — truncated?")
    elif len(text) > high:
        failures.append(
            f"length: draft is {len(text)} characters "
            f"(maximum sane {high}) — duplicated or bloated?")
    seen = {}
    for para in re.split(r"\n\s*\n", text):
        norm = re.sub(r"\s+", " ", para).strip().lower()
        if len(norm) < 40:
            continue
        if norm in seen:
            failures.append(
                "duplicated-paragraph: a paragraph appears twice — "
                f"\"{norm[:60]}...\"")
            break
        seen[norm] = True
    if kind == "whatsapp":
        if "jessica" not in text.lower():
            failures.append("signature: draft is not signed as Jessica")
    elif "Jessica John-Nwankwo" not in text:
        failures.append(
            "signature: 'Jessica John-Nwankwo' signature missing")
    if kind in ("pitch", "followup", "delivery", "maintenance"):
        m = re.search(r"^Subject:\s*(.+)$", text, re.M)
        if not m:
            failures.append("subject: no Subject line")
        elif (item.get("business") or "").lower() not in \
                m.group(1).lower():
            failures.append(
                f"subject: \"{m.group(1).strip()}\" does not name "
                f"the business")
    return failures


def _check_delivered_site(item):
    """Delivery only: the final site file itself must be the client's,
    with no sales section left in."""
    if item.get("kind") != "delivery":
        return []
    site_path = item.get("site_path") or ""
    if not site_path:
        return []
    if not os.path.exists(site_path):
        return [f"delivered-site: final site file missing: {site_path}"]
    with open(site_path, encoding="utf-8") as f:
        html = f.read()
    failures = []
    name = (item.get("business") or "").strip()
    if name and name.lower() not in html.lower():
        failures.append(
            f"delivered-site: \"{name}\" does not appear in the final "
            f"site — wrong client's site?")
    if "SALES-START" in html or "Make this website yours" in html:
        failures.append(
            "delivered-site: sales section still in the client's "
            "final site")
    return failures


def check_item(item, config=None):
    """Check one draft. Returns list of failure strings ([] = passed).

    item keys: kind, business, text, path, email, phone, category,
    city, expected_total, invoice_text (maintenance attachment),
    site_path (delivery), tracker_row.
    """
    config = config if config is not None else load_config()
    # Read HTML invoices as rendered (Joe&#x27;s -> Joe's) so name and
    # claim checks see what the client sees.
    text = html_lib.unescape(item.get("text") or "")
    failures = []
    failures += _check_name(item, text)
    failures += _check_placeholders(text)
    failures += _check_price(item, text)
    failures += _check_invoice_block(item, text, config)
    failures += _check_links(item, text, config)
    failures += _check_recipient(item, text)
    failures += _check_state(item)
    failures += _check_claims(item, text)
    failures += _check_length_dup_signature(item, text)
    failures += _check_delivered_site(item)
    # Maintenance drafts carry the invoice as an attachment — check
    # that file too, failures prefixed so she knows which file.
    invoice_text = item.get("invoice_text")
    if invoice_text:
        sub = dict(item, kind="invoice", invoice_kind="maintenance",
                   text=invoice_text,
                   path=item.get("invoice_path") or item.get("path"))
        sub.pop("invoice_text", None)
        sub.pop("invoice_path", None)
        for failure in check_item(sub, config):
            failures.append(f"attached invoice: {failure}")
    return failures


def check_batch(items, config=None):
    """Check a day's drafts. Returns (passed, flagged).

    Each entry is the item dict plus "failures" ([] for passed).
    Batch-level dedupe: same business+kind twice, or two businesses
    pitched at the same inbox, get flagged for her eyes.
    """
    config = config if config is not None else load_config()
    results = []
    for item in items:
        entry = dict(item)
        entry["failures"] = check_item(item, config)
        results.append(entry)

    seen = {}
    for entry in results:
        key = (entry.get("kind"),
               (entry.get("business") or "").strip().lower())
        if key in seen:
            entry["failures"].append(
                "dedupe/batch: second "
                f"{entry.get('kind')} draft for "
                f"\"{entry.get('business')}\" in today's batch")
        else:
            seen[key] = entry

    outreach = [e for e in results
                if e.get("kind") in ("pitch", "followup", "whatsapp")]
    by_email = {}
    for entry in outreach:
        email = (entry.get("email") or
                 (entry.get("tracker_row") or {}).get("email") or "")
        email = email.strip().lower()
        if email:
            by_email.setdefault(email, []).append(entry)
    for email, entries in by_email.items():
        businesses = {(e.get("business") or "").strip().lower()
                      for e in entries}
        if len(businesses) > 1:
            for entry in entries:
                entry["failures"].append(
                    f"dedupe/batch: {email} is also being pitched for "
                    f"another business today — shared inbox or wrong "
                    f"email in the list")

    passed = [e for e in results if not e["failures"]]
    flagged = [e for e in results if e["failures"]]
    return passed, flagged


KIND_LABELS = {"pitch": "pitch", "followup": "follow-up",
               "whatsapp": "WhatsApp", "invoice": "invoice",
               "maintenance": "maintenance invoice",
               "delivery": "delivery"}


def _queue_line(entry):
    label = KIND_LABELS.get(entry.get("kind"), entry.get("kind"))
    where = ", ".join(x for x in [entry.get("category"),
                                  entry.get("city")] if x)
    contact = entry.get("email") or entry.get("phone") or ""
    parts = [f"[{label}] {entry.get('business')}"]
    if where:
        parts.append(f"({where})")
    if contact:
        parts.append(f"— {contact}")
    if entry.get("path"):
        parts.append(f"— draft: {entry['path']}")
    return " ".join(parts)


def render_review_queue(passed, flagged, date):
    """The split review queue: batch-approve passed, eyeball flagged."""
    total = len(passed) + len(flagged)
    lines = [
        f"# Review queue — {date}\n",
        f"The auto-checker checked all {total} drafts before they "
        f"reached you (name, placeholders, $300 + $50/month price, "
        f"invoice wording + PayPal/Stripe payment links, preview "
        f"link, recipient, "
        f"already-pitched/opted-out, invented claims, length, "
        f"duplicated paragraphs).\n",
        f"## PASSED auto-checks ({len(passed)}) — batch approve\n",
        "Every check green. Approve the whole passed set in one "
        "decision; you do not need to read these one by one. "
        "Nothing sends until you send it.\n",
    ]
    for i, entry in enumerate(passed, 1):
        lines.append(f"- [ ] {i}. {_queue_line(entry)}")
    if passed:
        lines.append(
            f"- [ ] APPROVE ALL {len(passed)} PASSED DRAFTS ABOVE "
            f"(one decision)")
    lines.append(
        f"\n## FLAGGED — needs your eyes ({len(flagged)})\n")
    if flagged:
        lines.append(
            f"Only these need reading (1-2 minutes each, roughly "
            f"{len(flagged)}-{2 * len(flagged)} minutes). The exact "
            f"failed check is named under each one. Fix it or skip "
            f"it — do not send a flagged draft as-is.\n")
        for entry in flagged:
            lines.append(f"- [ ] {_queue_line(entry)}")
            for failure in entry["failures"]:
                lines.append(f"  - FAILED {failure}")
    else:
        lines.append("Nothing flagged today.\n")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(
        description="Auto-check one draft (never sends anything)")
    ap.add_argument("--file", required=True)
    ap.add_argument("--business", required=True)
    ap.add_argument("--kind", required=True,
                    choices=sorted(LENGTH_BOUNDS))
    ap.add_argument("--email", default="")
    ap.add_argument("--expected-total", type=int, default=None)
    args = ap.parse_args()
    with open(args.file, encoding="utf-8") as f:
        text = f.read()
    row = None
    try:
        import tracker
        row = next((r for r in tracker.load_tracker()
                    if r.get("business") == args.business), None)
    except Exception:
        row = None
    item = {"kind": args.kind, "business": args.business, "text": text,
            "path": args.file, "email": args.email,
            "expected_total": args.expected_total, "tracker_row": row}
    failures = check_item(item)
    if not failures:
        print(f"PASSED every auto-check: {args.file}")
        print("Still yours to approve and send. Nothing was sent.")
        return 0
    print(f"FLAGGED ({len(failures)} failed checks): {args.file}")
    for failure in failures:
        print(f"  FAILED {failure}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
