# Activation — website agency automation (Dec 11 specs)

Built and tested (81/81, including the auto-checker). NOT live yet.
Nothing here sends anything; Jessica approves and sends every pitch,
invoice, and delivery note.

## What she still has to do (the whole list)

1. **Create the repo** (~5 min, Freebuff or Jessica): GitHub repo
   `unsited-free-agency` under `day-night-SandyCheeks`, upload this
   whole folder as the repo root (it is standalone now — finder and
   list live inside), Actions tab → run "Website agency daily" once,
   check it goes green. After that it runs itself Sun-Fri 6 AM PT:
   finder → build → drafts → invoices → deliveries → maintenance →
   report, committed back to the repo.
2. **Publish preview hosting** (~10 min, free): follow hosting.md
   Option A (GitHub Pages), put the link in `config.json` as
   `preview_base_url`. Same again for `delivered/` →
   `delivered_base_url` so paid clients get a live link. Until then,
   drafts never contain a fake link.
3. **First businesses**: the finder step in the workflow tries
   Overpass (Inland Empire) automatically. If it comes back empty
   (datacenter IPs get refused), seed real ones from Google Maps:
   `python finder.py --seed --name "..." --phone "..." --email "..."`.
   Emails matter most — a pitch draft needs one.
4. **Approvals (daily, hers — minutes, not hours)**: every draft is
   auto-checked before it reaches her (`autocheck.py`: name match,
   placeholders, exact $300 + $50/month price, invoice wording +
   PayPal link, preview link real-or-absent, recipient,
   already-pitched/opted-out, invented claims, length, duplicated
   paragraphs). Open `drafts/REVIEW-QUEUE-<date>.md`: **batch-approve
   the PASSED set in one decision** — she does not read 300 drafts —
   then read only the **FLAGGED** ones, each with the exact failed
   check named. Send what she approves, mark sent. Passing the
   auto-check never sends anything; approval and sending stay hers
   (bulk auto-sending cold email risks her Gmail account).
5. **When a client pays**: PayPal notifies her; one command records it
   and delivery prepares itself:
   `python delivery.py --mark-paid --business "Name" --amount 350`
   Then approve + send the delivery draft. Monthly $50 maintenance
   invoices prepare themselves when due; she approves + sends.

## Already set, nothing for her to add

- Price $300 + $50/month maintenance, on every preview and pitch.
- Invoice built in with her exact wording; payment method
  PayPal.me/CJohnNwankwo is already in config — she does not need to
  add a payment method anywhere else.
- Throughput: target 300/day, minimum 5/day, no maximum, 1,800-client
  target list. The daily report says what actually bound each day
  (usually: the list) and the auto-check passed/flagged counts.

## Honest limits (see README for the full version)

- Finding 300 *new, emailable* no-website businesses every day is the
  hard part, not the building. Regions exhaust; emails are scarce in
  free data. Overture Maps bulk export + `--import-csv` is the scale
  path, and it needs a one-time export step.
- PayPal.me payment detection cannot be automated for free — the
  mark-paid tap above is the one human step in the paid flow.
- No sale is guaranteed. This makes the work 300/day-capable; owners
  still have to say yes and pay.
