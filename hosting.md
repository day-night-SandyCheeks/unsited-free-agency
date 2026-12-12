# Free hosting for the preview sites

A preview site is only useful as a pitch when the owner can open it from a
link. Two free ways to get that link — pick one, both cost $0.

## Option A — GitHub Pages (recommended, free)

1. Freebuff creates a repo, e.g. `jessica-previews`, under
   `day-night-SandyCheeks` on GitHub.
2. Push the `previews/` folder into the repo (each preview is a folder
   with `index.html` inside).
3. In the repo: Settings → Pages → Source: Deploy from a branch → branch
   `main`, folder `/` (root). Save.
4. The link is `https://day-night-sandycheeks.github.io/jessica-previews/`.
5. Put that link in `config.json` as `preview_base_url` (no trailing
   slash). From then on every pitch draft carries the live link:
   `https://day-night-sandycheeks.github.io/jessica-previews/<business-slug>/`.
6. New previews: push the new folder, the link works in about a minute.

## Option B — Vercel free tier

1. Free account at vercel.com (Hobby plan, $0).
2. `vercel` in the pack folder, or drag the `previews/` folder into the
   Vercel dashboard → New Project.
3. The link is `https://<project>.vercel.app`. Put it in `config.json`
   as `preview_base_url`.

## Until it is hosted

Pitch drafts do NOT contain a fake link. If `preview_base_url` is empty,
the draft says the preview is ready and the link goes in when it is live.
Jessica pastes the real link into the draft before sending. Never send a
pitch with a link that does not open.

## What hosting never costs

GitHub Pages and Vercel Hobby are both $0. A custom domain is optional
and is NOT needed — the free `github.io` / `vercel.app` link works fine
for a preview. Do not buy a domain for this.

## Delivered client sites

Same free path, second folder: publish `delivered/` (paid clients'
final sites, sales section already stripped by delivery.py) and put
the link in `config.json` as `delivered_base_url`. From then on the
delivery draft carries the client's live link automatically. Until
then the draft tells Jessica to attach the delivered file herself —
never a fake link.
