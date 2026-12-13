# Website agency automation — free, Jessica's Dec 11 specs

The reel's tool (Unsited) costs $97 + Claude Pro $20/month and its
$1,000/day is a fictional animation (see VERDICT.md). This pack is the
same loop rebuilt for $0, to Jessica's exact specs:

- **Throughput:** 300 businesses a day is the target, **5 a day is only
  the daily minimum, not the maximum** — the run processes however many
  new businesses the list has, unlimited if the list allows, up to a
  **1,800-client target list**.
- **Price:** **$300 per website + $50/month maintenance**, stated on
  every preview and every pitch draft.
- **Invoice built in**, her exact wording, payment method
  **PayPal.me/CJohnNwankwo**:

  ```
  Pay securely with Paypal: Pay online here
  Amount due: $[Amount] USD
  Reference: [Client / Project Name]
  ```

  ("Pay online here" links to paypal.me/CJohnNwankwo/<amount>.)
  When her Stripe Payment Links are in config
  (`stripe_payment_link_350` / `stripe_payment_link_50`), every
  invoice ALSO offers both ways to pay, plainly: "Or pay by card,
  Apple Pay, Google Pay, Cash App, Klarna, or bank (ACH) here:
  <link>". Her exact PayPal block stays unchanged; empty links =
  invoices look exactly as before.
- **Automatic payment-to-delivery (Dec 12):** the first invoice
  carries one plain line — "Once your payment clears, your finished
  website goes live here: <their delivered URL>" — so the client
  already has the link before paying. `paypal_watch.py` checks
  PayPal's own records (free Transaction Search API) hourly Sun-Fri
  and in the daily run; a confident match marks paid and publishes
  the finished site (sales section stripped) with no human tap and
  no post-payment email. Ambiguous payments flag in the review
  queue, never guessed. `stripe_watch.py` does the same for Stripe
  payments (sessions + payment intents + charges, merged so one
  payment counts once), sharing one payments log with the PayPal
  watcher — paying once by either route delivers exactly once, a
  second $350 by the other route flags as already-paid. Then
  maintenance runs monthly: health check + $50 invoice draft.
  Needs Jessica's PayPal keys and/or Stripe secret key in the repo
  secrets (ACTIVATION.md) — built, not switched on until she adds
  them; manual mark-paid is the fallback until then.
- **Maintenance includes website updates (Dec 12):** the $50/month
  updates the client's site to what they ask for, with no Phoenix in
  the loop. The delivered site and the maintenance invoice carry a
  "Request a website change" link to a free Cloudflare Worker form
  (`worker/maintenance-form-worker.js`); the worker opens a GitHub
  issue, the hourly job polls it, and `maintenance.py` applies
  common changes by itself — hours, phone, address, email, wording,
  brand color, photo, announcement banner, add/remove standard
  sections (services, about, testimonials, gallery, contact) from
  the client's own wording, explicit price changes — usually live
  within about an hour. Anything unusual (free-text redesign,
  unclear target, content the client didn't provide) flags in the
  review queue with the exact reason and changes NOTHING; only
  active maintenance clients ever get updates. Needs her one free
  worker deploy (ACTIVATION.md) — built, not switched on until
  then; until then the link is a prefilled email and requests can
  drop into `maintenance_requests.json`, same engine.
- **Completely free. Drafts only** — nothing here sends anything, ever.
  Every draft is auto-checked before it reaches Jessica (below); she
  batch-approves the passed set in one decision and reads only the
  flagged ones. Passing a check never sends a draft.

## The daily loop

1. **Find** (`finder.py`) — no-website businesses from Overture Maps
   Places (free monthly GeoParquet on public S3, DuckDB bbox query;
   primary since Dec 13), OpenStreetMap / Overpass as fallback, a bulk CSV import
   (e.g. an Overture Maps Places export), or hand-seeding from Google
   Maps. Rows with a website are dropped; deduped into `businesses.csv`.
2. **Build** (`preview.py`) — a preview site per business from its real
   public info only, fixed price on the page, accept button = pre-filled
   email to Jessica.
3. **Pitch** (`pitch_with_site.py`) — draft per business with an email,
   carrying the preview link and the $300 + $50/month price.
4. **Auto-check** (`autocheck.py`) — EVERY draft from steps 3-8 is
   checked before it reaches Jessica: business name matches the
   tracker, no placeholder text, price exactly $300 + $50/month
   wherever money appears, invoice block exact with
   PayPal.me/CJohnNwankwo and the right amount/reference, Stripe
   link exact for that amount when configured (a wrong or
   unconfigured Stripe link flags; pitches never carry a payment
   link), preview link
   real-or-absent (never fake), recipient email exists/well-formed/
   matches the tracker, not already pitched/closed/opted out, no
   invented reviews/ratings/claims, sane length, no duplicated
   paragraphs. The review queue
   (`drafts/REVIEW-QUEUE-<date>.md`) splits **PASSED** (batch-approve
   the whole set in one decision) from **FLAGGED** (exact failed check
   named — she reviews only these). Passing never sends anything.
5. **Follow up** — one draft if no reply after 3 days, then it rests.
6. **Invoice** (`invoice.py`) — a business marked closed gets its $350
   invoice ($300 + first month) written automatically, exact payment
   block above, plus the finished-site line with the client's
   delivered URL. The auto-checker requires that line with the
   correct URL.
7. **Deliver** (`paypal_watch.py` + `stripe_watch.py` +
   `delivery.py`) — a watcher sees the payment in PayPal's or
   Stripe's records and, on a confident match ($350 + payer
   email/name, or one client waiting on that invoice), marks
   paid and publishes the finished site at the URL the client
   already has. Same amount with several clients waiting and no
   email match = flagged in the review queue, never guessed; a
   second $350 after delivery flags instead of double-delivering;
   every handled transaction ID is logged (`payments_log.json`) so
   re-runs are harmless. The daily run also clears any
   paid-not-delivered client. The auto-checker refuses a delivery
   draft with no payment recorded.
8. **Maintain** (`delivery.py` + `maintenance.py`) — each month a
   client comes due, the $50 invoice (updates-included line with
   their change-request link) + send-ready draft are prepared and
   the delivered site is health-checked. Between invoices, client
   change requests apply automatically via the hourly job (above):
   validated before publish (no placeholders, prices only move on
   an explicit price change, contact info consistent, links
   valid), atomic (one bad change flags the whole request, site
   untouched), logged, never applied twice.
9. **Report** — built / drafted / phone-only, target vs minimum vs
   actual, auto-check passed/flagged counts, and plainly what bound
   today.

## What 300/day really takes, free (honest ceilings)

**Building is not the bottleneck.** Verified Dec 12: 1,800 previews +
1,080 pitch drafts build in ~0.5 seconds, ~11 MB total. GitHub Actions
on a public repo is free for standard runners (private repo: 2,000
free minutes/month — a daily run uses about a minute). GitHub Pages
free hosting caps a published site at 1 GB / ~100 GB bandwidth a
month; 1,800 previews are ~7 MB. Compute and hosting can do 300/day
easily, and far more.

**Finding 300 new businesses a day is the first real ceiling.**
- Overpass (OpenStreetMap) is free and fair use allows roughly
  <10,000 queries/day and <1 GB/day — a tiled regional run is tens of
  queries. But the main endpoint refused this VM's datacenter IP on
  Dec 8; it usually works from a home IP / GitHub Actions. And OSM
  coverage is finite: the Inland Empire only contains so many
  no-website businesses, so 300 *new* ones a day means widening the
  region (presets up to San Diego / Los Angeles are built in) and
  eventually exhausting each area. A region is a well, not a river.
- Overture Maps Places is the bulk free source (tens of millions of
  places, monthly GeoParquet on S3/Azure, fields include websites,
  phones, emails, socials). It is not a one-click API: someone exports
  a slice to CSV (DuckDB or the BigQuery public dataset) and
  `finder.py --import-csv` ingests it. That export step is the price
  of bulk.
- "No website on record" is not proof of no website. Some prospects
  will turn out to have one; her review catches that.

**Emails are the second ceiling.** A pitch draft needs an email
address, and OSM rarely carries one — most found rows are phone-only.
The daily report counts contactable vs phone-only separately. 300
previews a day is easy; 300 *emailable* businesses a day needs a
source with emails (Overture has some) or hand-adding them.

**Her review was the third ceiling; the auto-checker is the fix.**
Reading 300 drafts a day at 1-2 minutes each is 5-10 hours — crazy,
as Jessica put it Dec 12. So the automation checks every draft itself
(`autocheck.py`, step 4 above) and splits the queue: PASSED drafts are
batch-approved in one decision, FLAGGED drafts name the exact failed
check and are the only ones she reads. On a clean day that is one
decision; on a messy day it is minutes, not hours. What the checker
cannot verify: whether a service list matches reality, or whether the
business truly has no website — templates only use real public info,
and the checker verifies the draft stayed inside that and her specs.
Batch approval is the speed-up; auto-sending is still refused (next
ceiling).

**Sending is the fourth ceiling.** Free Gmail allows ~500 recipients
per rolling 24 hours, and cold outreach at that volume from a personal
account risks spam flags and a locked account long before the cap.
Drafts-only + her sending the best ones is the safe shape; bulk
auto-sending is exactly what this pack refuses to do.

**Payment detection is automated — once her keys are in.**
PayPal.me itself has no webhook, but PayPal's Transaction Search API
is free: `paypal_watch.py` reads her own transaction records hourly
(Sun-Fri) and in the daily run, matches $350 / $50 payments to
waiting clients, and delivers automatically on a confident match.
`stripe_watch.py` does the same with Stripe's records for clients
who pay by card/wallet/Cash App/Klarna/bank at the Payment Links on
the invoice. They share one payments log, so paying once by either
route delivers exactly once. Each needs her keys in the GitHub repo
secrets (PayPal Client ID + Secret; Stripe secret key) — her setup
steps, click-by-click in ACTIVATION.md. Until she does them each
watcher skips cleanly and manual mark-paid
(`delivery.py --mark-paid ...`) is the fallback. Honest edges:
PayPal's records can lag a payment by minutes to a few hours, and
bank/ACH payments only count once Stripe reports them succeeded
(ACH can take a few business days to clear), so "goes live" means
within about an hour of the hourly check seeing a cleared payment,
not the same second; an ambiguous payment waits for her eyes
instead of being guessed; both processors take a fee, so what
lands is a little under $350 / $50 (the watchers match the gross
$350 / $50 the client sent).

**Stripe fees, honest math (Dec 12 ask: all payment methods,
really small fee).** Stripe has no setup fee and no monthly fee —
she only pays when a client pays. Wise would not set up for this
because Wise is a money-transfer / multi-currency account, not a
card checkout clients pay through. With Stripe Payment Links on
the invoice, clients can pay by card, Apple Pay, Google Pay,
Cash App, Klarna, or US bank account (ACH):
- Cards / Apple Pay / Google Pay: **2.9% + 30c**. $350 → $10.45
  fee, she keeps **$339.55**. $50 → $1.75 fee, keeps **$48.25**.
- US bank / ACH: **0.8%, capped at $5** — the really-small-fee
  route. $350 → $2.80 fee, keeps **$347.20**. $50 → 40c fee,
  keeps **$49.60**.
- Nobody legit offers all card methods near 1%: the card networks
  and issuing banks take roughly that much underneath before any
  processor's cut, so a ~1% all-cards offer would lose money on
  every payment. ACH is cheap because it skips the card networks.
  (Cash App / Klarna carry their own Stripe rates in that same
  card-like range; the invoice just offers the choice.)
- Payouts to her bank typically land about 2 business days after
  a card payment (first payout can take longer while Stripe
  verifies the account); card payments can also be disputed by
  the client, which is a real risk ACH mostly avoids.

**None of this guarantees a sale.** Her own record on cold outreach
is 97 emails, 0 replies. A preview site is a stronger pitch, but
owners still have to say yes and pay. This pack makes the *work*
300/day-capable; it does not make $1,000/day happen.

## Files

- `finder.py` — Overpass (tiled, uncapped) + CSV import + hand-seed.
- `score.py` — ranking, email-addressable first.
- `preview.py` — preview sites, fixed price, accept-by-email.
- `pitch_with_site.py` — pitch drafts (email + WhatsApp), never sends.
- `autocheck.py` — auto-checks every draft (name, placeholders, price,
  invoice block, link, recipient, dedupe/state, invented claims,
  length, duplicated paragraphs); splits the review queue into
  PASSED (batch-approve) and FLAGGED (exact failed check named).
- `tracker.py` — lead + client tracker CSV (outcomes, paid, delivered,
  maintenance schedule). Never invents an outcome.
- `invoice.py` — $350 first invoice / $50 monthly, exact payment
  block, Stripe both-ways-to-pay line when her Payment Links are
  configured, finished-site line with the client's delivered URL.
- `paypal_watch.py` — automatic payment-to-delivery: free PayPal
  Transaction Search, confident match delivers, ambiguous flags,
  no keys = clean skip. `payments_log.json` records handled
  transaction IDs (with source) so nothing double-delivers.
- `stripe_watch.py` — the same for Stripe: sessions + payment
  intents + charges merged by payment intent, confident match
  delivers via the shared handler/log, ambiguous flags, no
  `STRIPE_SECRET_KEY` = clean skip.
- `delivery.py` — final site + delivery draft (automatic via the
  watcher, or manual mark-paid fallback); monthly maintenance
  invoices + health checks. Delivered sites carry the
  change-request link.
- `maintenance.py` — maintenance website updates: structured
  request -> rule-based edits -> validation -> publish, or flag
  with the exact reason and publish nothing. Polls GitHub
  maintenance-request issues hourly; queue-file fallback.
  `maintenance_log.json` records every request/outcome.
- `worker/maintenance-form-worker.js` — free Cloudflare Worker:
  the client's change-request form; checks the shared form token
  and opens the GitHub issue the hourly job applies.
- `autopilot.py` — the daily run + review queue + honest report.
- `config.json` — target/minimum/no-maximum, 1,800 target, $300 + $50,
  PayPal.me/CJohnNwankwo, Stripe Payment Links (empty until she
  creates them), hosting URLs.
- `hosting.md` — free hosting for previews and delivered sites.
- `.github/workflows/daily.yml` — daily Sun-Fri 6 AM PT run plus an
  hourly Sun-Fri check job (payments + maintenance updates,
  Sabbath-guarded; public-repo Actions minutes are free). This
  folder is the repo root; the pack is standalone.

## Daily use

```sh
python finder.py --region inland-empire     # grow the list (free)
python autopilot.py --run                   # build + draft + auto-check + report
# open drafts/REVIEW-QUEUE-<date>.md: batch-approve the PASSED set in
# one decision, read only the FLAGGED ones, send what you approve
python paypal_watch.py
python stripe_watch.py
#   ^ one payment check each now (also run hourly + daily on
#     GitHub); each skips cleanly until her keys are in the secrets
python maintenance.py --poll-issues --queue
#   ^ apply waiting maintenance change requests now (also hourly on
#     GitHub); skips cleanly until the worker form is deployed
python delivery.py --mark-paid --business "Joe's Tacos" --amount 350
#   ^ manual fallback only: flagged payment she identified, or
#     before the keys are in
```

## Verification (run, not claimed)

- Dec 10: 14/14 tests; dry run on fake businesses.
- Dec 11-12 rebuild: **34/34 unit tests pass**
  (`python3 -m unittest discover -s tests`), including: 305 available
  → 305 built (no maximum), 3 available → shortfall report names the
  list, 1,800 target stops new prospects, exact invoice block at $350
  and $50, mark-paid → final site with sales section stripped,
  monthly maintenance invoice + due-date advance, finder filters.
- Standalone scale run (pack alone, 1,800 fake businesses, 60% with
  email): 1,800 previews + 1,080 drafts in ~0.5s, ~11 MB. Nothing sent,
  no real business contacted, real `businesses.csv` still header-only.
- Dec 12 auto-checker: **81/81 tests pass** (34 before + 47 new in
  `tests/test_autocheck.py`), including a pass and a fail case for
  every check, batch split (duplicate draft + shared inbox flagged),
  autopilot wiring (clean / bad-email / opted-out businesses split
  correctly in queue + report), 300 clean businesses through the full
  run all passing for one batch approval, and 300 drafts with 15
  seeded defects (wrong price, placeholder, invented claim, malformed
  recipient, already-pitched) — 285 passed, all 15 caught with the
  failed check named.
- Dec 12 auto-delivery: **97/97 tests pass** (81 before + 16 new in
  `tests/test_auto_delivery.py`, mocked PayPal, no network):
  confident $350 match publishes the finished site and flips the
  tracker active; ambiguous $350 flags in the review queue and
  delivers nothing; no credentials skips without touching the
  network; wrong amount ignored; same transaction re-seen and a
  second $350 after delivery never double-deliver; $50 maintenance
  recorded; invoice finished-site line present with exact payment
  block unchanged, auto-checker catches a wrong or missing
  delivered URL.
- Dec 12 maintenance updates: **135/135 tests pass** (105 before +
  30 new in `tests/test_maintenance_updates.py`, mocked GitHub, no
  network): every supported edit applies and publishes; free-text
  redesign / missing find-text / testimonials without the client's
  words / price touched without an explicit price change / one bad
  change in a batch all flag and publish nothing; unknown and
  non-paying slugs flag; placeholder validation blocks publish;
  duplicate request and duplicate issue never apply twice; applied
  issue is commented + closed, flagged issue commented and left
  open; no token and no queue file skip cleanly; maintenance
  invoice updates line present with the client's request link,
  auto-checker passes it and catches a wrong/missing link, exact
  payment block unchanged; delivered site carries the request link.
- Dec 12 Stripe payments: **154/154 tests pass** (135 before + 19
  new in `tests/test_stripe_payments.py`, mocked Stripe, no
  network): confident $350 session match publishes the finished
  site; one payment seen as session + intent + charge acts once;
  succeeded ACH intent delivers; ambiguous flags with the site
  untouched; no secret key skips without touching the network;
  wrong amount, unpaid session, processing intent and fully
  refunded charge ignored; PayPal-then-Stripe and
  Stripe-then-PayPal each deliver exactly once with the second
  $350 flagged already-paid; same Stripe payment re-seen is
  already_seen; $50 maintenance recorded via Stripe; invoices
  offer both ways to pay with the exact PayPal block unchanged
  when Stripe links are configured and carry no Stripe line when
  they are not; auto-checker passes the exact link and catches
  wrong, missing and unconfigured Stripe links; a pitch carrying
  a Stripe link flags.

- Dec 13 finder fix (why businesses.csv was empty): GitHub run #5
  (Dec 12) failed every Overpass tile — overpass-api.de at capacity,
  private.coffee/kumi backend error page — and the code capped
  attempts at 2 mirrors, so the third mirror was never tried. The
  commit step also failed every run (`git add` with a missing
  pathspec adds nothing), and the Dec 13 6 AM scheduled run never
  fired (top-of-hour cron). Fixes: Overture Maps Places is now the
  primary source (DuckDB, no key), Overpass is fallback with all
  mirrors + circuit breaker + rejection stats, cron moved to
  6:17 AM PT / hourly :23, commit step adds only existing paths,
  finder adds 300 new/day email-first. Verified Dec 13 locally:
  Inland Empire Overture pool = 14,344 no-website contactable
  businesses after filters (3,668 with an email, 10,676 phone-only);
  one run added 300, all 300 with an email. **159/159 tests pass.**
