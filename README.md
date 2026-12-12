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
- **Delivery + maintenance:** once a client has paid, the automation
  prepares their final site (sales section stripped) and a delivery
  draft, then maintains it: monthly health check + $50 invoice draft.
- **Completely free. Drafts only** — nothing here sends anything, ever.
  Every draft is auto-checked before it reaches Jessica (below); she
  batch-approves the passed set in one decision and reads only the
  flagged ones. Passing a check never sends a draft.

## The daily loop

1. **Find** (`finder.py`) — no-website businesses from OpenStreetMap /
   Overpass (tiled regional queries, no result cap), a bulk CSV import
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
   PayPal.me/CJohnNwankwo and the right amount/reference, preview link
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
   block above.
7. **Deliver** (`delivery.py`) — Jessica confirms payment with one
   command; the final site + delivery draft prepare themselves. The
   daily run also clears any paid-not-delivered client, so a paying
   client is never left waiting. The auto-checker refuses a delivery
   draft with no payment recorded.
8. **Maintain** (`delivery.py`) — each month a client comes due, the
   $50 invoice + send-ready draft are prepared and the delivered site
   is health-checked.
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

**Payment detection cannot be automated free.** PayPal.me has no
webhook. When PayPal notifies her, one command
(`delivery.py --mark-paid ...`) records it and delivery prepares
itself. PayPal also takes a fee on goods-and-services payments, so
what lands is a little under $350 / $50.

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
- `invoice.py` — $350 first invoice / $50 monthly, exact payment block.
- `delivery.py` — mark-paid → final site + delivery draft; monthly
  maintenance invoices + health checks.
- `autopilot.py` — the daily run + review queue + honest report.
- `config.json` — target/minimum/no-maximum, 1,800 target, $300 + $50,
  PayPal.me/CJohnNwankwo, hosting URLs (empty until published).
- `hosting.md` — free hosting for previews and delivered sites.
- `.github/workflows/daily.yml` — daily Sun-Fri 6 AM PT run (not
  Sabbath). This folder is the repo root; the pack is standalone.

## Daily use

```sh
python finder.py --region inland-empire     # grow the list (free)
python autopilot.py --run                   # build + draft + auto-check + report
# open drafts/REVIEW-QUEUE-<date>.md: batch-approve the PASSED set in
# one decision, read only the FLAGGED ones, send what you approve
python delivery.py --mark-paid --business "Joe's Tacos" --amount 350
#   ^ after PayPal says they paid: final site + delivery draft prepare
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
