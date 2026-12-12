# Activation — website agency automation (Dec 11 specs, Dec 12 auto-delivery + maintenance updates)

Live since Dec 12: repo https://github.com/day-night-SandyCheeks/unsited-free-agency
(public), hosting https://day-night-sandycheeks.github.io/unsited-free-agency/
(previews + delivered), daily run Sun-Fri 6 AM PT green, 135/135 tests
including the auto-checker, automatic payment-to-delivery, and
maintenance website updates.
Nothing here sends anything; Jessica approves and sends every pitch
and invoice. Delivery after payment is automatic once step 1 below
is done, and client website updates are automatic once step 2 is
done — both built, NOT switched on until then.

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
4. **Flagged maintenance requests only:** common website changes
   apply by themselves; if the review queue flags one (unusual
   request, unclear wording), she reads it and makes that one
   change by hand or replies to the client. Nothing was changed
   for flagged requests.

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
- Automatic website updates are built and tested but **not switched
  on** until the free Cloudflare Worker is deployed (step 2 above).
  Common updates then apply within about an hour; unusual custom
  requests flag for Jessica's eyes instead of being guessed, and
  the site stays unchanged until she acts.
- No sale is guaranteed. This makes the work 300/day-capable; owners
  still have to say yes and pay.
