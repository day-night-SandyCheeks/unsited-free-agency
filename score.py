"""Rank prospects best-first. Email beats phone-only, always.

A pitch draft needs an email address, so contactable businesses rank
first no matter what. After that: phone, address, category, socials,
independent (not a chain). Transparent points, no black box.
"""

CHAIN_MARKERS = ("mcdonald", "starbucks", "subway", "dominos", "pizza hut",
                 "walmart", "target", "cvs", "walgreens", "7-eleven",
                 "jack in the box", "burger king", "wendy", "taco bell")


def is_prospect(business):
    if (business.get("website") or "").strip():
        return False
    status = (business.get("status") or "").strip().lower()
    if status in ("skip", "opt_out", "opted_out", "closed", "declined"):
        return False
    return bool((business.get("phone") or "").strip()
                or (business.get("email") or "").strip())


def score(business):
    pts = 0
    if (business.get("email") or "").strip():
        pts += 40
    if (business.get("phone") or "").strip():
        pts += 20
    if (business.get("address") or "").strip():
        pts += 10
    if (business.get("category") or "").strip():
        pts += 10
    if (business.get("has_instagram") or "").strip() in ("1", "true", "yes"):
        pts += 5
    if (business.get("has_facebook") or "").strip() in ("1", "true", "yes"):
        pts += 5
    name = (business.get("name") or "").lower()
    if not any(k in name for k in CHAIN_MARKERS):
        pts += 10
    return pts


def rank_businesses(businesses):
    scored = []
    for b in businesses:
        if not is_prospect(b):
            continue
        b["score"] = score(b)
        scored.append(b)
    scored.sort(key=lambda b: (-b["score"], b.get("name", "")))
    return scored
