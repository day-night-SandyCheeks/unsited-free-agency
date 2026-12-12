# Activation — website agency automation (Dec 11 specs, Dec 12 auto-delivery)

Live since Dec 12: repo https://github.com/day-night-SandyCheeks/unsited-free-agency
(public), hosting https://day-night-sandycheeks.github.io/unsited-free-agency/
(previews + delivered), daily run Sun-Fri 6 AM PT green, 97/97 tests
including the auto-checker and automatic payment-to-delivery.
Nothing here sends anything; Jessica approves and sends every pitch
and invoice. Delivery after payment is automatic once step 1 below
is done — built, NOT switched on until then.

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

## What else is hers (daily, minutes)

1. **Approvals:** every draft is auto-checked before it reaches her
   (`autocheck.py`). Open `drafts/REVIEW-QUEUE-<date>.md`:
   **batch-approve the PASSED set in one decision**, read only the
   **FLAGGED** ones (exact failed check named — including any
   PAYMENT FLAGS), send what she approves, mark sent. Passing the
   auto-check never sends anything (bulk auto-sending cold email
   risks her Gmail account).
2. **First businesses:** the workflow's finder tries Overpass
   (Inland Empire) automatically. If it comes back empty, seed real
   ones from Google Maps:
   `python finder.py --seed --name "..." --phone "..." --email "..."`.
   Emails matter most — a pitch draft needs one.
3. **Flagged payments only:** if the review queue flags a payment,
   she says who paid and mark-paid (above) delivers. Confident
   payments need nothing from her.

## Already set, nothing for her to add

- Price $300 + $50/month maintenance, on every preview and pitch.
- Invoice built in with her exact wording; payment method
  PayPal.me/CJohnNwankwo already in config; first invoice carries
  the client's finished-site link.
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
- No sale is guaranteed. This makes the work 300/day-capable; owners
  still have to say yes and pay.
