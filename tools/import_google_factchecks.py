"""Import professional fact-checks from Google Fact Check into checked_facts.jsonl.

    python -m tools.import_google_factchecks --dry-run            # show what WOULD be added
    python -m tools.import_google_factchecks                      # add them
    python -m tools.import_google_factchecks --topic "Chin State" # one topic only

Topics and limits are set in config.py (IMPORT_TOPICS, IMPORT_MAX_PER_TOPIC, IMPORT_MAX_AGE_DAYS).
Duplicates (same review link or same claim text) are skipped, so it is safe to run again.
"""
import argparse
import re
import sys
import time

import httpx

from factcheck import config
from factcheck.retrieval import add_factcheck, load_factchecks


def _norm(text: str) -> str:
    """Lowercase, no punctuation, single spaces - to spot the same claim written slightly differently."""
    return " ".join(re.sub(r"[^\w\s]", " ", (text or "").lower()).split())


def fetch(topic: str, max_items: int) -> list[dict]:
    """All fact-checked claims for one topic (follows Google's result pages)."""
    params = {"query": topic, "languageCode": "en", "pageSize": 50, "key": config.GOOGLE_FACTCHECK_API_KEY}
    if config.IMPORT_MAX_AGE_DAYS:
        params["maxAgeDays"] = config.IMPORT_MAX_AGE_DAYS
    claims = []
    while len(claims) < max_items:
        r = httpx.get(config.GOOGLE_FACTCHECK_URL, params=params, timeout=config.ONLINE_TIMEOUT)
        r.raise_for_status()
        data = r.json()
        claims += data.get("claims", [])
        if not data.get("nextPageToken"):
            break
        params["pageToken"] = data["nextPageToken"]
        time.sleep(0.3)                           # be polite to the API
    return claims[:max_items]


def main():
    parser = argparse.ArgumentParser(description="Import Google Fact Check results into our knowledge base")
    parser.add_argument("--dry-run", action="store_true", help="show what would be added, save nothing")
    parser.add_argument("--topic", help="import one topic only (instead of IMPORT_TOPICS)")
    args = parser.parse_args()

    if not config.GOOGLE_FACTCHECK_API_KEY:
        sys.exit("GOOGLE_FACTCHECK_API_KEY is missing in .env")

    existing = load_factchecks()
    known_urls = {u for fc in existing for u in (fc.sources or [])}
    known_claims = {_norm(fc.claim_en) for fc in existing}
    topics = [args.topic] if args.topic else config.IMPORT_TOPICS
    total_added = 0

    print(f"{'DRY RUN - nothing will be saved' if args.dry_run else 'Importing'} | "
          f"{len(existing)} fact-checks already in the knowledge base\n")

    for topic in topics:
        try:
            claims = fetch(topic, config.IMPORT_MAX_PER_TOPIC)
        except httpx.HTTPError as e:
            print(f"[{topic}] ERROR: {type(e).__name__}: {e}  (skipped)")
            continue

        added = duplicates = incomplete = 0
        for c in claims:
            text = (c.get("text") or "").strip()
            reviews = [rv for rv in c.get("claimReview", []) if rv.get("textualRating") and rv.get("url")]
            if not text or not reviews:
                incomplete += 1
                continue
            rv = reviews[0]
            url, key = rv["url"], _norm(text)
            if url in known_urls or key in known_claims:
                duplicates += 1
                continue

            pub = rv.get("publisher") or {}
            publisher = pub.get("name") or pub.get("site") or "Unknown fact-checker"
            rating = rv["textualRating"].strip()
            if not any(ch.isalpha() for ch in rating):     # NEW (#4): e.g. "1" - a score without its scale means nothing
                incomplete += 1
                continue
            date = (rv.get("reviewDate") or "")[:10]
            explanation = f'Rated "{rating}" by {publisher}' + (f" on {date}" if date else "") + "."

            if args.dry_run:
                print(f"   + [{rating}] {text[:90]}  ({publisher})")
            else:
                add_factcheck(claim_en=text, claim_zomi="", verdict=rating, explanation=explanation,
                              sources=[url], verified_by="online", publisher=publisher)
            known_urls.add(url)
            known_claims.add(key)
            added += 1

        total_added += added
        print(f"[{topic}] found {len(claims)} | new {added} | duplicates {duplicates} | incomplete {incomplete}")

    print(f"\n{'Would add' if args.dry_run else 'Added'} {total_added} fact-checks.")
    if not args.dry_run and total_added:
        print("The running app picks up the new facts by itself on the next question (no restart needed).")  # NEW


if __name__ == "__main__":
    main()