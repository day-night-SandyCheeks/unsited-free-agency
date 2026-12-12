# Reel verdict — DguSzsLoqx2, Unsited (@unsitedhq), Dec 10, 2026

- **Reel:** https://www.instagram.com/reel/DguSzsLoqx2/ — posted Dec 9, 2026,
  01:49. Author: unsited | Your Ai Web Agency (@unsitedhq), verified,
  575 followers. 2,378 likes, 232 comments.
- **Caption (from the post):** "He was asleep. His phone wasn't. 📱 Rent
  paid, six payments overnight." Hashtags: #claudeai #aiautomation
  #sidehustle #webdesign #makemoneyonline.

## What it shows

A promotional animation for **Unsited** — "Your web agency, run by
Claude." A man wakes at 8:00 AM to a bank notification that his $1,450
rent is paid, plus Stripe/PayPal notifications totalling $1,704 from
"sites sold overnight." Flashback: at 11:48 PM he pressed 'Start' in the
Unsited app. Overnight the AI sent hundreds of messages (counts rising to
127) to local businesses, each one opened a custom-built website, and
paid $350 via Stripe. The narrator says the user only typed two words,
"Find clients," and Claude did the rest: found businesses with no
website, built the sites, wrote the messages, drafted invoices for $300
build + $50 hosting. Ends: follow @unsitedhq, visit
getunsited.vercel.app, "runs inside Claude Pro with no extra subscription
or API key needed."

## Comments (50 read via instagram-cli, Dec 10)

- 232 comments total; 50 returned. Almost every one is just "How" or
  "How to start?" — pure lead-gen interest, no one reporting earnings.
- No commenter reports making money, no one reports a shutdown or a lost
  payment, no scepticism visible. One comment stands out: Kolton Anderson
  — "API bills overnight ⚡" — the cost side the reel never mentions.

## The tool — Unsited (getunsited.vercel.app, checked Dec 10)

- **Real.** A Claude skill (1.6 MB skill file) sold on Gumroad
  (unsited.gumroad.com). Lead engine (Maps/web search), site builder
  (GitHub/Vercel), "Make this website mine" budget button, outreach
  writer (email/WhatsApp/call scripts), follow-up rhythm, pitch report,
  live tracker (Google Sheets), call booking (Calendar/Meet), proposals
  and invoices, care plans.
- **NOT free. Price: $97 one-time** (launch price, was $197, "all sales
  are final"). Plus a Claude plan that supports skills — Claude Pro,
  $20/month, billed separately by Anthropic. The reel's "no extra
  subscription" means no subscription beyond Claude Pro; Claude Pro
  itself is a subscription, and the skill is $97.
- **The numbers are the maker's, not proof.** The site's own fine print:
  "A recreation of a real run. Business names are made up; your results
  depend on your market and effort." The math section: "an illustration
  with your own numbers, not a promise." FAQ "Will I make money? ... we
  can't promise income." The demo figures ($1,100 Harbourside, $2,425
  this month, 3 sites sold) are a recreation with made-up names.
- **It never auto-sends.** FAQ: "Does it send messages for me? Never. It
  saves Gmail drafts and writes WhatsApp messages for you to send."

## $1,000/day — is it real?

- **FAIL as shown.** $1,704 "overnight" is a fictional animation, not a
  receipt. No earnings proof anywhere — not in the reel, not in the
  comments, not on the site.
- The site's own math uses a 1% close rate (1 sale per 100 reached).
  At $350/site, $1,000/day needs ~3 sales a day → ~300 businesses
  reached every day, plus owners who actually answer, agree, and pay.
- Jessica's own record on the same kind of outreach: 97 hooks emails,
  0 replies, 0 sales. The missing piece — buyers who say yes and pay —
  is the same here. A preview site is a stronger pitch than a cold
  email, but it does not create buyers.

## Filter check (her four rules)

- Free: **FAIL.** $97 + Claude Pro $20/mo. The method is real, the tool
  is not free.
- No Claude Code: **PASS for the tool** (it runs in Claude, not Claude
  Code) — but the free replacement built here uses no Claude at all.
- Makes money fast: **FAIL.** No earnings proof; sales need owners to
  agree and pay; first sale is realistically weeks away, not tomorrow.
- Automated without her help: **PARTLY.** Finding, building and drafting
  run themselves; sending, the call, and closing are hers by design
  (and by law — cold AI-voice calls need consent).

## What was built instead — the free version

This pack rebuilds Unsited's whole loop for $0, on top of the
website-seller she already has (Dec 8). See README.md. It does not buy
Unsited and does not use Claude. Verified working Dec 10 (14/14 unit
tests + end-to-end dry run on fake businesses).

## Dec 11 update — 300 a day + the invoice

Jessica asked Dec 11 for the free one to do 300 businesses a day, and
for the automation to already have an invoice — all she has to do is
provide her payment method, PayPal.me/CJohnNwankwo. Both are now in
the pack (see README.md "Dec 11" verification):

- Daily cap is now 300 new previews/pitches per run, up from 5.
  Verified: 305 fake businesses in, exactly 300 built.
- `invoice.py` writes the invoice for a closed deal — $300 build +
  $50 first-month hosting = $350, due in 14 days, paid at
  https://paypal.me/CJohnNwankwo/350. The autopilot writes it
  automatically for any business marked closed today, once only.
- Honest limit that stays: the cap is a ceiling, not 300 sent pitches.
  The run only works on businesses already in `businesses.csv`, and
  Jessica still reads and sends each pitch herself. Finding 300 new
  real no-website businesses a day is the bottleneck — the finder
  (Overpass) was unusable from the VM Dec 8, so the list grows by
  hand-seeding from Google Maps until the finder works.

## What was NOT checked

- The Unsited skill file itself (not bought, $97 — not needed; the
  method is rebuilt here).
- Whether any specific business in Riverside would buy — that is a sales
  question, answered only by real pitches.
- Claude Pro signup flow (not needed — no Claude is used here).

## Dec 11-12 rebuild — Jessica's exact specs

Jessica clarified Dec 11: 300 businesses a day, 5/day is only the
minimum not the maximum (unlimited if possible), 1,800-client target,
$300 + $50/month maintenance, invoice built in with her exact wording
and PayPal.me/CJohnNwankwo, automation maintains the site and makes
sure clients get it once paid, completely free, drafts she approves.

All of that is now built and tested (34/34; 1,800 fake businesses
end-to-end in ~0.5s standalone). The honest ceiling is unchanged in
kind: building 300/day is trivial for free compute, but finding 300
new emailable no-website businesses daily, her approving 300 drafts
(5-10 hours), and Gmail's ~500/day free sending cap with spam-flag
risk are the real limits. $1,000/day is still not promised by
anything here — owners have to say yes and pay. See README.md
"What 300/day really takes".
