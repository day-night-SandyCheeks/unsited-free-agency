# Activation — website agency automation (Dec 11 specs, Dec 12 auto-delivery + maintenance updates + Stripe)

Live since Dec 12: repo https://github.com/day-night-SandyCheeks/unsited-free-agency
(public), hosting https://day-night-sandycheeks.github.io/unsited-free-agency/
(previews + delivered), daily run Sun-Fri 6:17 AM PT, 159/159 tests
including the auto-checker, automatic payment-to-delivery (PayPal
and Stripe), and maintenance website updates.
Nothing here sends anything; Jessica approves and sends every pitch
and invoice. Delivery after a PayPal payment is automatic once
step 1 below is done, client website updates are automatic once
step 2 is done, and card/wallet/bank payment via Stripe is
automatic once step 3 is done — all built, NOT switched on until
then.

## The ONE step that is Jessica's: switch on automatic delivery (~10 min, free)

So that when a client pays, their finished site goes live by itself —
no Phoenix, no mark-paid tap, no post-payment email (their invoice
already carries their site link). The automation reads her own
PayPal transaction records with two keys only she can create:

1. **PayPal account type.** Log in at paypal.com. If the account is
   Personal, upgrade it to Business (free): Settings (gear icon) →
   look for "Upgrade to a Business account" and follow it. Her
   PayPal.me/CJohnNwankwo link stays the same. (Already Business?
   Skip this.)
2. **Create the free developer app.** Go to developer.paypal.com →
   Log in with the same PayPal account → **Apps & Credentials** →
   **Create App** → name it `website-agency` → Create App.
3. **Copy the two keys.** On the app page, make sure the **Live**
   tab is selected (not Sandbox). Copy the **Client ID**, then
   click **Show** under **Secret** and copy that too. These are
   passwords — paste them only into GitHub in the next step, never
   into chat or email.
4. **Paste them into GitHub.** Open
   https://github.com/day-night-SandyCheeks/unsited-free-agency →
   **Settings** → **Secrets and variables** → **Actions** →
   **New repository secret**. Name: `PAYPAL_CLIENT_ID`, paste the
   Client ID, **Add secret**. Repeat: **New repository secret**,
   Name: `PAYPAL_CLIENT_SECRET`, paste the Secret, **Add secret**.
5. **Done.** The hourly payment check (Sun-Fri, rests on Sabbath)
   picks the keys up by itself. From then on: client pays → within
   about an hour the watcher sees it in PayPal's records → finished
   site publishes at the link on their invoice. If a payment could
   belong to more than one client, it flags in the review queue for
   her eyes instead of guessing.

**Until she does this step**, the watcher skips cleanly and the
fallback is the old way: PayPal notifies her, one command records it
and delivery prepares itself:
`python delivery.py --mark-paid --business "Name" --amount 350`


## Step 2 (hers, ~10 min, free): switch on automatic website updates

So the $50/month maintenance updates each client's website to what
they ask for, by itself — no Phoenix, no client accounts. The
client clicks "Request a website change" on their site (or the link
on their maintenance invoice), fills in a form, and common changes
(hours, phone, wording, colors, banner, sections) are live within
about an hour. Anything unusual flags for Jessica's eyes and
changes nothing. The form runs on a free Cloudflare Worker:

1. **Create the label.** Open
   https://github.com/day-night-SandyCheeks/unsited-free-agency/issues
   → **Labels** → **New label** → name it exactly
   `maintenance-request` → **Create label**.
2. **Make the GitHub key for the form.** Go to
   https://github.com/settings/personal-access-tokens/new →
   name it `maintenance-form` → **Only select repositories** →
   `unsited-free-agency` → **Permissions** → **Issues: Read and
   write** (nothing else) → **Generate token** → copy it. It is a
   password: paste it only into Cloudflare in step 4, never into
   chat or email.
3. **Create the free worker.** Sign up / log in at cloudflare.com
   (free plan) → **Workers & Pages** → **Create** → **Create
   Worker** → name it `maintenance-form` → **Deploy** → **Edit
   code** → delete what's there, paste in the whole
   `worker/maintenance-form-worker.js` file from this pack →
   **Deploy**.
4. **Give the worker its three settings.** Worker → **Settings** →
   **Variables and Secrets** → add:
   - `FORM_TOKEN` — invent a long random word-string. The same
     value goes in config.json (step 5). Honest note: the repo is
     public and the form shows the token, so it is only an
     anti-spam speed bump, not a lock. The real gate is in the
     automation: only active paying clients ever get updates,
     everything else flags and changes nothing.
   - `GITHUB_REPO` — `day-night-SandyCheeks/unsited-free-agency`
   - `GITHUB_TOKEN` — the key from step 2 (add it as a **Secret**).
   Then **Deploy** again if it asks.
5. **Tell the automation where the form lives.** Send Phoenix the
   worker address (looks like
   `https://maintenance-form.<your-account>.workers.dev`) and the
   FORM_TOKEN value from step 4 — Phoenix puts both in config.json
   (`maintenance_request_url`, `maintenance_form_token`) and
   uploads. From then on every delivered site and maintenance
   invoice carries the working request link.
6. **Test it.** Open the worker address with `?client=test` on the
   end, submit any change. A GitHub issue should appear in the
   repo within a minute, and within the hour the hourly job flags
   it (correctly — "test" is not a paying client) and changes
   nothing. Close that test issue. The loop works.

**Until she does this step**, the request link on delivered sites
and invoices is a prefilled email to Jessica, and a request dropped
into `maintenance_requests.json` runs through the same engine.
Nothing breaks; updates just aren't hands-free yet.

## Step 3 (hers, ~15 min, free): switch on Stripe — all payment methods, small fee

So clients can pay by card, Apple Pay, Google Pay, Cash App,
Klarna, or bank (ACH) right from the invoice, next to PayPal —
and the site still delivers itself when they pay. Stripe has no
setup fee and no monthly fee; she only pays when a client pays:
cards/wallets 2.9% + 30c ($350 → $10.45 fee, keeps $339.55;
$50 → $1.75, keeps $48.25); US bank/ACH 0.8% capped at $5
($350 → $2.80, keeps $347.20; $50 → 40c, keeps $49.60) — bank is
the really-small-fee route. Nobody legit offers all card methods
near 1%, because the card networks charge that much underneath.
(Wise would not set up for this because Wise is money transfer,
not a card checkout clients pay through.)

1. **Create the Stripe account.** Go to stripe.com → **Start now**
   → sign up with her email → fill in the business details it asks
   for (sole proprietor is fine; it will ask for identity details
   and the bank account payouts should land in — that is normal
   and required to receive money). No fee to open.
2. **Turn on the payment methods.** In the Stripe dashboard:
   **Settings** (gear) → **Payments** → make sure Cards, Apple
   Pay, Google Pay, Cash App Pay, Klarna, and US bank account
   (ACH) are enabled. (Some may need a click to activate; all
   free.)
3. **Create the two Payment Links.** Dashboard → **Payment
   Links** → **Create payment link** → product name
   `Website build + first month maintenance`, price **$350** →
   create → copy the link (looks like
   `https://buy.stripe.com/...`). Repeat for
   `Website maintenance — one month`, price **$50**. These links
   are safe to share — they are how clients pay.
4. **Send Phoenix the two links.** Phoenix puts them in
   config.json (`stripe_payment_link_350`,
   `stripe_payment_link_50`) and uploads. From then on every
   invoice offers both ways to pay: her exact PayPal block, plus
   card/wallet/Cash App/Klarna/bank at the Stripe link. The
   auto-checker requires her exact link for the amount.
5. **Give the automation the Stripe key.** Dashboard →
   **Developers** → **API keys** → copy the **Secret key**
   (starts `sk_live_`). It is a password: paste it only into
   GitHub — repo → **Settings** → **Secrets and variables** →
   **Actions** → **New repository secret** → Name:
   `STRIPE_SECRET_KEY`, paste, **Add secret**. Never into chat or
   email.
6. **Done.** The hourly check (Sun-Fri, rests on Sabbath) picks
   it up by itself. Client pays by card or bank → within about an
   hour of the payment clearing, the finished site publishes at
   the link on their invoice. Bank/ACH can take a few business
   days to clear, so ACH delivery follows the clearing. A payment
   that could belong to more than one client flags for her eyes
   instead of guessing, and paying once by PayPal or Stripe
   delivers exactly once.

**Until she does this step**, invoices carry only the PayPal way
to pay (exactly as today), the Stripe watcher skips cleanly, and
nothing breaks.

## What else is hers (daily, minutes)

1. **Approvals:** every draft is auto-checked before it reaches her
   (`autocheck.py`). Open `drafts/REVIEW-QUEUE-<date>.md`:
   **batch-approve the PASSED set in one decision**, read only the
   **FLAGGED** ones (exact failed check named — including any
   PAYMENT FLAGS), send what she approves, mark sent. Passing the
   auto-check never sends anything (bulk auto-sending cold email
   risks her Gmail account).
2. **First businesses:** the workflow's finder pulls Overture Maps
   Places (Inland Empire) automatically — 300 new a day, email rows
   first; verified Dec 13 pool is 3,668 with an email. Overpass is
   only the fallback. To seed one by hand from Google Maps:
   `python finder.py --seed --name "..." --phone "..." --email "..."`.
   Emails matter most — a pitch draft needs one.
3. **Flagged payments only:** if the review queue flags a payment,
   she says who paid and mark-paid (above) delivers. Confident
   payments need nothing from her.
4. **Flagged maintenance requests only:** common website changes
   apply by themselves; if the review queue flags one (unusual
   request, unclear wording), she reads it and makes that one
   change by hand or replies to the client. Nothing was changed
   for flagged requests.

## Already set, nothing for her to add

- Price $300 + $50/month maintenance, on every preview and pitch.
- Invoice built in with her exact wording; payment method
  PayPal.me/CJohnNwankwo already in config; first invoice carries
  the client's finished-site link. Stripe both-ways-to-pay line
  appears automatically once her Payment Links are in config
  (step 3).
- Hosting live; preview/delivered URLs set in config.
- Throughput: target 300/day, minimum 5/day, no maximum, 1,800-client
  target list. The daily report says what actually bound each day
  (usually: the list) and the auto-check passed/flagged counts.

## Honest limits (see README for the full version)

- Finding 300 *new, emailable* no-website businesses every day is the
  hard part, not the building. Regions exhaust; emails are scarce in
  free data. Overture Maps bulk export + `--import-csv` is the scale
  path, and it needs a one-time export step.
- Automatic delivery is built and tested but **not switched on**
  until the two PayPal keys are in the repo secrets (step 1 above).
  PayPal's records can lag a payment by minutes to a few hours, so
  the site goes live within about an hour of the hourly check seeing
  the payment, not the same second.
- Stripe card/wallet/bank payment is built and tested but **not
  switched on** until her Payment Links are in config and
  `STRIPE_SECRET_KEY` is in the repo secrets (step 3 above). Fees:
  cards/wallets 2.9% + 30c, bank/ACH 0.8% capped at $5; payouts
  typically land about 2 business days after a card payment, ACH
  delivery waits for the payment to clear (a few business days),
  and card payments can be disputed by the client.
- Automatic website updates are built and tested but **not switched
  on** until the free Cloudflare Worker is deployed (step 2 above).
  Common updates then apply within about an hour; unusual custom
  requests flag for Jessica's eyes instead of being guessed, and
  the site stays unchanged until she acts.
- No sale is guaranteed. This makes the work 300/day-capable; owners
  still have to say yes and pay.
