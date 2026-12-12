// Maintenance request form — free Cloudflare Worker (Dec 12).
//
// Jessica's $50/month maintenance includes website updates. This
// worker is the client's front door, so no Phoenix and no client
// accounts are needed:
//
//   GET  /?client=<slug>   -> the request form (slug prefilled)
//   POST /                  -> checks the shared form token, opens a
//                              GitHub issue labelled
//                              "maintenance-request" carrying the
//                              structured request as JSON
//
// The hourly GitHub Actions job polls those issues and applies them
// (maintenance.py): common updates publish by themselves within
// about an hour; anything unusual flags for Jessica and changes
// nothing. Only ACTIVE maintenance clients ever get updates — that
// check lives in maintenance.py, not here. The form token is an
// anti-spam speed bump, not the security gate.
//
// Worker secrets/vars (Cloudflare dashboard -> Worker -> Settings
// -> Variables and Secrets; click-by-click in ACTIVATION.md):
//   FORM_TOKEN    shared token; must match maintenance_form_token
//                 in config.json
//   GITHUB_TOKEN  fine-grained personal access token, ONLY this
//                 repo, Issues: read and write. Nothing else.
//   GITHUB_REPO   day-night-SandyCheeks/unsited-free-agency
//
// Free tier is plenty: a form view + one issue per request.

const MAX_BODY = 20000;

function page(client, token, message) {
  const esc = (s) =>
    String(s || "").replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
         "'": "&#39;" }[c]));
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Request a website change</title>
<style>
 body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;
      margin:0;color:#1f2937;line-height:1.6}
 main{max-width:640px;margin:0 auto;padding:28px 20px}
 h1{font-size:1.5rem} label{display:block;margin:16px 0 4px;font-weight:600}
 input,textarea{width:100%;padding:10px;border:1px solid #d1d5db;
      border-radius:8px;box-sizing:border-box}
 button{margin-top:22px;background:#0f766e;color:#fff;border:0;
      padding:13px 26px;border-radius:999px;font-weight:700;cursor:pointer}
 .note{color:#6b7280;font-size:.9rem}
 .msg{background:#f0fdfa;border:2px solid #0f766e;border-radius:12px;
      padding:16px 18px;margin:18px 0}
</style></head><body><main>
<h1>Request a website change</h1>
<p>Updates are included in your monthly maintenance. Fill in only
what you'd like changed — common changes (hours, phone, wording,
colors, banner, sections) are usually live within about an hour.
Anything unusual gets a personal look first, and nothing changes
until it's right.</p>
${message ? `<div class="msg">${esc(message)}</div>` : ""}
<form method="POST" action="/">
 <input type="hidden" name="token" value="${esc(token)}">
 <input type="hidden" name="client_slug" value="${esc(client)}">
 <input type="text" name="website" style="display:none" tabindex="-1"
        autocomplete="off">
 <label>New hours</label>
 <input name="hours" placeholder="Mon-Sat 9 AM-6 PM">
 <label>New phone number</label>
 <input name="phone" placeholder="(951) 555-1234">
 <label>New address</label>
 <input name="address">
 <label>New email address</label>
 <input name="email" type="email">
 <label>Change this exact text on my site</label>
 <input name="find" placeholder="the words as they appear now">
 <label>To this</label>
 <input name="replace" placeholder="the new words">
 <label>Announcement banner (shows at the top of your site)</label>
 <input name="banner" placeholder="Now open Sundays!">
 <label><input type="checkbox" name="banner_remove" value="1"
        style="width:auto"> Remove my announcement banner</label>
 <label>Brand color (hex, like #0f766e)</label>
 <input name="brand_color" placeholder="#0f766e">
 <label>Photo link to add or swap in</label>
 <input name="photo" placeholder="https://...">
 <label>Add a section</label>
 <input name="section" placeholder="services, about, testimonials, gallery, or contact">
 <label>Section wording (your words — one item per line for services
        or testimonials)</label>
 <textarea name="section_text" rows="4"></textarea>
 <label>Anything else?</label>
 <textarea name="note" rows="3"
   placeholder="Anything unusual goes to Jessica personally."></textarea>
 <button type="submit">Send my change request</button>
 <p class="note">No account needed. This only sends your request —
 nothing is charged.</p>
</form>
</main></body></html>`;
}

function buildChanges(form) {
  const changes = [];
  const get = (k) => (form.get(k) || "").toString().trim();
  if (get("hours")) changes.push({ type: "hours", value: get("hours") });
  if (get("phone")) changes.push({ type: "phone", value: get("phone") });
  if (get("address"))
    changes.push({ type: "address", value: get("address") });
  if (get("email")) changes.push({ type: "email", value: get("email") });
  if (get("find") || get("replace"))
    changes.push({ type: "text_replace", find: get("find"),
                   replace: get("replace") });
  if (get("banner")) changes.push({ type: "banner", text: get("banner") });
  if (get("banner_remove")) changes.push({ type: "banner_remove" });
  if (get("brand_color"))
    changes.push({ type: "brand_color", value: get("brand_color") });
  if (get("photo")) changes.push({ type: "photo", url: get("photo") });
  if (get("section")) {
    const text = get("section_text");
    changes.push({ type: "add_section",
                   section: get("section").toLowerCase(),
                   text,
                   items: text.split("\n").map((s) => s.trim())
                              .filter(Boolean) });
  }
  return changes;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET") {
      const client = (url.searchParams.get("client") || "")
        .toLowerCase().replace(/[^a-z0-9-]/g, "");
      return new Response(page(client, env.FORM_TOKEN || "", ""), {
        headers: { "content-type": "text/html; charset=utf-8" },
      });
    }
    if (request.method !== "POST") {
      return new Response("Method not allowed", { status: 405 });
    }
    const body = await request.text();
    if (body.length > MAX_BODY) {
      return new Response("Request too large", { status: 413 });
    }
    const form = new URLSearchParams(body);
    if (form.get("website")) {  // honeypot: bots fill hidden fields
      return new Response(page("", "", "Thanks — request received."), {
        headers: { "content-type": "text/html; charset=utf-8" },
      });
    }
    if (!env.FORM_TOKEN || form.get("token") !== env.FORM_TOKEN) {
      return new Response("Bad form token", { status: 403 });
    }
    const client = (form.get("client_slug") || "")
      .toLowerCase().replace(/[^a-z0-9-]/g, "");
    if (!client) {
      return new Response(
        page("", env.FORM_TOKEN,
             "We could not tell which website this is for — please " +
             "use the link on your own website or invoice."),
        { status: 400,
          headers: { "content-type": "text/html; charset=utf-8" } });
    }
    const requestBody = {
      client_slug: client,
      changes: buildChanges(form),
      note: (form.get("note") || "").toString().trim().slice(0, 2000),
    };
    const issue = {
      title: `Maintenance request — ${client}`,
      labels: ["maintenance-request"],
      body:
        "Website change request from the maintenance form. " +
        "The hourly job applies common updates automatically; " +
        "anything unusual flags for Jessica and changes nothing.\n\n" +
        "```json\n" + JSON.stringify(requestBody, null, 2) + "\n```\n",
    };
    const resp = await fetch(
      `https://api.github.com/repos/${env.GITHUB_REPO}/issues`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${env.GITHUB_TOKEN}`,
          Accept: "application/vnd.github+json",
          "Content-Type": "application/json",
          "User-Agent": "maintenance-form-worker",
        },
        body: JSON.stringify(issue),
      });
    if (!resp.ok) {
      return new Response(
        page(client, env.FORM_TOKEN,
             "Something went wrong sending your request — please " +
             "try again, or reply to your invoice email."),
        { status: 502,
          headers: { "content-type": "text/html; charset=utf-8" } });
    }
    return new Response(
      page(client, env.FORM_TOKEN,
           "Thanks — your change request is in. Common changes are " +
           "usually live within about an hour; anything unusual " +
           "gets a personal look first."),
      { headers: { "content-type": "text/html; charset=utf-8" } });
  },
};
