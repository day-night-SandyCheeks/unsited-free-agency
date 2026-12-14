"""Unsited preview v2 — rich, category-matched one-page previews.

Drop-in replacement for preview.py's TEMPLATE/build_preview signature.
Real info only: name/city/phone/address/hours/category. Services are
generic category offerings (no prices), testimonial-style blocks are
labelled "what customers look for" (no fake named reviews), photos are
stock category imagery. Keeps SALES markers, $300+$50/mo, mailto accept.
"""
import argparse, html, os, re, urllib.parse

JESSICA_EMAIL = "jessicajohnnwankwo@gmail.com"
WEBSITE_PRICE_USD, MAINTENANCE_MONTHLY_USD = 300, 50
BASE = os.path.dirname(os.path.abspath(__file__))
PREVIEWS_DIR = os.path.join(BASE, "previews")

def img(pid): return f"https://images.unsplash.com/photo-{pid}?auto=format&fit=crop&w=1600&q=80"

# key: (match words, palette primary/accent/dark, hero, gallery, tagline, services, look-for)
CATS = [
 ("salon beauty hair barber nail spa", ("#7c2d4e","#e8a2b8","#2b1220"),
  "1560066984-138dadb4c035", ["1522337660859-02fbefca4702","1605497788044-5a32c7078486","1519699047748-de8e457a634e"],
  "Walk out feeling like yourself, only better.",
  [("Cuts & Styling","Fresh cuts, blowouts and styling for every hair type."),
   ("Color","Highlights, balayage and all-over color done with care."),
   ("Treatments","Deep conditioning and repair to bring hair back to life."),
   ("Special Occasions","Weddings, photos and big nights — book ahead.")],
  ["A stylist who listens first","Honest advice on what suits you","A relaxing chair and good conversation"]),
 ("taco restaurant eatery food kitchen ramen sushi pizza bakery cafe coffee tea bar grill",
  ("#b33a1f","#f2a541","#2a1408"),
  "1551504734-5ee1c4a1479b", ["1504674900247-0877df9cc836","1414235077428-338989a2e8c0","1517248135467-4c7edcad34c4"],
  "Made fresh, served hot, worth the drive.",
  [("House Favorites","The dishes regulars come back for, made to order."),
   ("Fresh Daily","Ingredients prepped fresh every morning."),
   ("Family Friendly","Big portions, fair prices, room for everybody."),
   ("Call Ahead","Phone in your order and skip the wait.")],
  ["Food that tastes homemade","Fast, friendly service","Prices that make sense"]),
 ("dental dentist clinic medical health doctor", ("#0e6e8c","#7fd1e8","#0a2e3d"),
  "1588776814546-1ffcf47267a5", ["1622253692010-333f2da6031d","1576091160399-112ba8d25d1d","1666214280557-f1b5022eb634"],
  "Gentle care, honest answers, healthy smiles.",
  [("Checkups & Cleanings","Routine exams and cleanings that keep small problems small."),
   ("Fillings & Repairs","Comfortable treatment with clear explanations first."),
   ("Cosmetic Care","Whitening and smile improvements, planned with you."),
   ("New Patients","Call us — we'll find a time that works for you.")],
  ["No-judgment, gentle treatment","Clear pricing before work starts","Appointments that run on time"]),
 ("auto tire mechanic repair muffler", ("#1f3a5f","#f59e0b","#0d1b2e"),
  "1487754180451-c456f719a1fc", ["1486262715619-67b85e0b08d3","1613214149922-f1809c99b414","1632823469850-1b7b1e3b0e5a"],
  "Honest work. Fair prices. Back on the road fast.",
  [("Diagnostics","We find the problem and explain it in plain words."),
   ("Brakes & Tires","Safety first — inspected, quoted, done right."),
   ("Maintenance","Oil, fluids, filters and scheduled service."),
   ("Repairs","From small fixes to big jobs, quoted before we start.")],
  ["A quote before any work","Old parts shown on request","Same-day service when possible"]),
 ("plumb electric home glass construction contractor", ("#14532d","#84cc16","#0c2417"),
  "1585704032915-c3400ca199e7", ["1504307651254-35680f356dfd","1581094794329-c8112a89af12","1621905251189-08b45d6a269e"],
  "Local pros who show up and do it right.",
  [("Free Estimates","Tell us the job — we'll price it honestly."),
   ("Repairs","Fast fixes for the problems that can't wait."),
   ("Installations","New work done clean and up to code."),
   ("Guaranteed Work","We stand behind every job we finish.")],
  ["On-time arrival","Clean, careful work","Upfront pricing"]),
 ("fitness gym training yoga", ("#111827","#a3e635","#030712"),
  "1534438327276-14e5300c3a48", ["1571019613454-1cb2f99b2d8b","1517836357463-d25dfeac3438","1549060279-7e168fcee0c2"],
  "Stronger every week. Start where you are.",
  [("Personal Training","Coaching built around your goals and schedule."),
   ("Group Classes","Energy, music and people who push you kindly."),
   ("Open Gym","Train on your own time, equipment ready."),
   ("First Visit","Come see the space — no pressure, just a tour.")],
  ["Coaches who know your name","A plan that fits real life","A community that shows up"]),
 ("child care daycare school tutor", ("#b45309","#fcd34d","#3a2403"),
  "1503454537195-1dcabb73ffb9", ["1544776193-352d25ca82cd","1560785496-3c9d27877182","1596464716127-f2a82984de30"],
  "Safe, warm and full of learning every day.",
  [("Daily Care","A safe, structured day with caring teachers."),
   ("Learning Through Play","Activities that build real school readiness."),
   ("Healthy Routines","Meals, naps and outdoor time, every day."),
   ("Parent Updates","Know how your child's day went, every day.")],
  ["Teachers parents trust","A clean, safe space","Daily communication"]),
 ("clothing boutique retail shop store", ("#4c1d95","#c4b5fd","#1e1033"),
  "1441986300917-64674bd600d8", ["1445205170230-053b83016050","1567401893414-76b7b1e5a7a5","1483985988355-763728e1935b"],
  "Find something that feels like you.",
  [("New Arrivals","Fresh pieces landing every week."),
   ("Everyday Essentials","The staples your closet actually needs."),
   ("Personal Help","Honest styling advice, no pressure to buy."),
   ("Local & Independent","Shop small, support your neighbors.")],
  ["Pieces you won't see everywhere","Honest, helpful staff","Fair prices"]),
]
DEFAULT = ("local business", ("#0f766e","#5eead4","#042f2e"),
  "1486406146926-c627a92ad1ab", ["1497366216548-37526070297c","1497366811353-6870744d04b2","1524758631624-e2822e304c36"],
  "Local, friendly and ready to help.",
  [("What We Do","Quality work, done with care, right here in town."),
   ("Fair Pricing","Clear quotes before any work begins."),
   ("Fast Response","Call us and talk to a real person."),
   ("Community First","Proud to serve our neighbors every day.")],
  ["Friendly, honest service","Clear pricing","Work done right"])

def pick(category, name):
    hay = f"{category} {name}".lower()
    for words, pal, hero, gal, tag, svc, look in CATS:
        if any(w in hay for w in words.split()):
            return pal, hero, gal, tag, svc, look
    _, pal, hero, gal, tag, svc, look = DEFAULT
    return pal, hero, gal, tag, svc, look

def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") or "business"

def build_preview(name, city, phone, address, category, hours, tagline=None, out_dir=None):
    city = city or "Riverside"
    (primary, accent, dark), hero, gallery, tag, services, look = pick(category or "", name)
    display = phone or ""
    if phone and phone.startswith("+1") and len(phone) == 12:
        display = f"({phone[2:5]}) {phone[5:8]}-{phone[8:]}"
    e = html.escape
    subject = urllib.parse.quote(f"Make this website mine — {name}")
    body = urllib.parse.quote(
        f"Hi Jessica,\n\nI saw the preview website you made for {name} and I'd like to make it mine.\n\n"
        f"I understand it's ${WEBSITE_PRICE_USD} for the website plus ${MAINTENANCE_MONTHLY_USD} a month "
        f"maintenance. Please send the invoice.\n\nAnything I'd change (optional): \n\nThanks!")
    mailto = f"mailto:{JESSICA_EMAIL}?subject={subject}&body={body}"
    svc_cards = "\n".join(
        f'<article class="card" data-aos="fade-up"><div class="num">0{i+1}</div><h3>{e(t)}</h3><p>{e(d)}</p></article>'
        for i, (t, d) in enumerate(services))
    look_cards = "\n".join(
        f'<figure class="quote" data-aos="zoom-in"><div class="stars">★★★★★</div><blockquote>“{e(q)}”</blockquote>'
        f'<figcaption>What customers look for</figcaption></figure>' for q in look)
    gal = "\n".join(f'<img data-aos="fade-up" src="{img(g)}" alt="{e(name)}" loading="lazy" onerror="this.remove()">'
                    for g in gallery)
    out = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(name)} — {e(city)}</title>
<meta name="description" content="{e(name)} in {e(city)}. {e(tagline or tag)} Call {e(display)}.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://unpkg.com/aos@2.3.1/dist/aos.css" rel="stylesheet">
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,800&family=Inter:wght@400;600;800&display=swap" rel="stylesheet">
<style>
:root{{--p:{primary};--a:{accent};--d:{dark}}}
*{{box-sizing:border-box}}body{{margin:0;font-family:Inter,system-ui,sans-serif;color:#1c1917;line-height:1.65}}
h1,h2,h3{{font-family:Fraunces,Georgia,serif;line-height:1.1}}
nav{{position:sticky;top:0;z-index:9;background:color-mix(in srgb,var(--d) 92%,transparent);backdrop-filter:blur(8px);
 color:#fff;display:flex;justify-content:space-between;align-items:center;padding:14px 5vw}}
nav b{{font-family:Fraunces,serif;font-size:1.15rem}}nav a{{color:#fff;text-decoration:none;font-weight:800}}
.hero{{position:relative;color:#fff;padding:16vh 5vw 14vh;background:linear-gradient(160deg,var(--d),var(--p))}}
.hero img.bg{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:.45}}
.hero .in{{position:relative;max-width:820px;animation:rise .9s ease both}}
.eyebrow{{letter-spacing:.22em;text-transform:uppercase;font-size:.78rem;font-weight:800;color:var(--a)}}
.hero h1{{font-size:clamp(2.6rem,7vw,5rem);margin:.15em 0}}
.hero p{{font-size:clamp(1.05rem,2.4vw,1.35rem);max-width:34em}}
.cta{{display:inline-block;margin:18px 12px 0 0;padding:15px 30px;border-radius:999px;background:var(--a);
 color:var(--d);font-weight:800;text-decoration:none;transition:transform .2s}}
.cta:hover{{transform:translateY(-3px)}}.cta.ghost{{background:transparent;color:#fff;border:2px solid #fff}}
.strip{{background:var(--p);color:#fff;display:flex;flex-wrap:wrap;gap:8px 40px;justify-content:center;padding:16px 5vw;font-weight:700}}
main{{max-width:1100px;margin:auto;padding:20px 5vw 70px}}
section{{margin-top:64px}}h2{{font-size:clamp(1.8rem,4vw,2.6rem);color:var(--d);margin:0 0 8px}}
.sub{{color:#57534e;max-width:42em}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:18px;margin-top:26px}}
.card{{background:#fff;border:1px solid #e7e5e4;border-top:5px solid var(--p);border-radius:18px;padding:24px;
 box-shadow:0 10px 30px rgba(0,0,0,.06);transition:transform .25s}}
.card:hover{{transform:translateY(-5px)}}.num{{font-family:Fraunces,serif;font-size:1.6rem;color:var(--a);font-weight:800}}
.gallery{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;margin-top:26px}}
.gallery img{{width:100%;height:260px;object-fit:cover;border-radius:18px}}
.quote{{margin:0;background:color-mix(in srgb,var(--a) 16%,#fff);border-radius:18px;padding:24px}}
.stars{{color:var(--p);letter-spacing:.2em}}blockquote{{margin:10px 0;font-family:Fraunces,serif;font-size:1.2rem}}
figcaption{{font-size:.85rem;color:#57534e;text-transform:uppercase;letter-spacing:.12em}}
.visit{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:18px;margin-top:26px}}
.visit .card{{border-top-color:var(--a)}}
.mine{{margin-top:70px;background:linear-gradient(150deg,var(--d),var(--p));color:#fff;border-radius:24px;padding:42px 6vw}}
.mine h2{{color:#fff}}.price{{font-family:Fraunces,serif;font-size:2rem}}
footer{{background:var(--d);color:#d6d3d1;text-align:center;padding:28px 5vw}}
.reveal{{animation:rise .8s ease both}}@keyframes rise{{from{{opacity:0;transform:translateY(22px)}}to{{opacity:1}}}}
@media(prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style></head><body>
<nav><b>{e(name)}</b><a href="tel:{e(phone or '')}">Call {e(display or 'us')}</a></nav>
<header class="hero"><img class="bg" src="{img(hero)}" alt="" onerror="this.remove()">
<div class="in"><div class="eyebrow">{e(city)} · Local &amp; Independent</div>
<h1>{e(name)}</h1><p>{e(tagline or tag)}</p>
<a class="cta" href="tel:{e(phone or '')}">Call {e(display or 'us')}</a>
<a class="cta ghost" href="#visit">Visit us</a></div></header>
<div class="strip"><span>★ Locally owned</span><span>★ Friendly service</span><span>★ Call to book</span><span>★ {e(city)}</span></div>
<main>
<!--SALES-START--><p><strong>This website was made for {e(name)}.</strong> Like it? It can be live under your
name — $300 for the website, plus $50 a month maintenance (hosting, updates and small changes handled for you).</p><!--SALES-END-->
<section><div class="eyebrow" style="color:var(--p)">What we offer</div><h2>Services</h2>
<p class="sub">Everything below is a starting point — call us and we'll tailor it to you.</p>
<div class="grid">{svc_cards}</div></section>
<section><div class="eyebrow" style="color:var(--p)">Inside</div><h2>A look at {e(name)}</h2>
<div class="gallery">{gal}</div></section>
<section><div class="eyebrow" style="color:var(--p)">Why people choose us</div><h2>What customers look for</h2>
<div class="grid">{look_cards}</div></section>
<section id="visit"><div class="eyebrow" style="color:var(--p)">Find us</div><h2>Visit {e(name)}</h2>
<div class="visit">
<div class="card"><h3>Location</h3><p>{e(address or city)}<br>{e(city)}, CA</p></div>
<div class="card"><h3>Hours</h3><p>{e(hours or 'Call for hours')}</p></div>
<div class="card"><h3>Book / Order</h3><p>Call <a href="tel:{e(phone or '')}">{e(display or 'us')}</a><br>We'd love to hear from you.</p></div>
</div></section>
<!--SALES-START--><div class="mine"><h2>Make this website yours</h2>
<p class="price">$300 <small>for the website</small> · $50/month <small>maintenance</small></p>
<p>Hosting, updates and small changes handled for you. Set up so AI assistants can find and recommend your business.</p>
<a class="cta" href="{html.escape(mailto)}">Yes — make it mine ($300 + $50/mo)</a>
<p style="opacity:.85;font-size:.9rem">Clicking only starts a conversation — nothing is charged here. Jessica sends
the invoice, you pay it, and this site is delivered live under your name and maintained every month.</p></div><!--SALES-END-->
</main><footer>{e(name)} — {e(city)} · {e(display)} · Preview made for {e(name)}</footer>
<script src="https://unpkg.com/aos@2.3.1/dist/aos.js"></script>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js"></script>
<script>AOS.init({{duration:800,once:true}});
if(window.gsap)gsap.to('.hero img.bg',{{scale:1.12,duration:14,yoyo:true,repeat:-1,ease:'sine.inOut'}});</script>
</body></html>"""
    slug = slugify(name)
    dest = os.path.join(out_dir or PREVIEWS_DIR, slug)
    os.makedirs(dest, exist_ok=True)
    path = os.path.join(dest, "index.html")
    open(path, "w", encoding="utf-8").write(out)
    return path, slug

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for a in ("name","city","phone","address","category","hours","tagline"):
        ap.add_argument(f"--{a}", default="" if a != "name" else None, required=(a == "name"))
    args = ap.parse_args()
    p, s = build_preview(args.name, args.city or "Riverside", args.phone, args.address,
                         args.category, args.hours, tagline=args.tagline or None)
    print(f"PREVIEW {args.name} -> {p} (slug: {s})")
