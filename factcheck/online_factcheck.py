"""Online fact-checks: Google Fact Check Tools API (professional fact-checkers worldwide).

    search_online(query)          -> list[OnlineFactCheck]   (never raises; [] on any problem)
    as_candidates(results)        -> dicts in the same shape as local matches (for the same-claim check)

Notes
  * Results are fact-checks WRITTEN BY HUMANS (AFP, Reuters, ...). We only ever repeat their
    rating and name the publisher - the AI never makes up a verdict.
  * Search works best with short English queries, so we search with the English claim.
  * Coverage of Myanmar / Zomi topics is limited; the local knowledge base fills that gap.
"""
import time
from dataclasses import asdict, dataclass

import httpx

from . import config
from .logs import get_logger

log = get_logger("online")

_CACHE: dict = {}          # query -> (time, results): the same rumour is often asked many times
CACHE_SECONDS = 60 * 60    # 1 hour


@dataclass
class OnlineFactCheck:
    claim: str            # the claim as the fact-checker wrote it
    claimant: str         # who made the claim (if known)
    rating: str           # the fact-checker's own words, e.g. "False", "Misleading", "Fake"
    publisher: str        # e.g. "AFP Fact Check"
    site: str
    url: str
    title: str
    review_date: str
    language: str


def search_online(query: str, language: str = "en", max_results: int = config.ONLINE_MAX_RESULTS):
    """Search professional fact-checks. Returns [] (and logs why) on any problem."""
    query = (query or "").strip()
    if not query:
        return []
    if not config.GOOGLE_FACTCHECK_API_KEY:
        log.warning("GOOGLE_FACTCHECK_API_KEY missing - online fact-check search skipped.")
        return []

    key = (query.lower(), language, max_results)
    if key in _CACHE and time.time() - _CACHE[key][0] < CACHE_SECONDS:
        return _CACHE[key][1]

    params = {"query": query, "languageCode": language, "pageSize": max_results,
              "key": config.GOOGLE_FACTCHECK_API_KEY}
    try:
        r = httpx.get(config.GOOGLE_FACTCHECK_URL, params=params, timeout=config.ONLINE_TIMEOUT)
        if r.status_code == 403:
            log.error("Google Fact Check: access denied (403). Is the API enabled and the key correct?")
            return []
        r.raise_for_status()
        data = r.json()
    except httpx.TimeoutException:
        log.warning("Google Fact Check timed out for %r", query)
        return []
    except Exception:
        log.exception("Google Fact Check search failed for %r", query)
        return []

    results = []
    for claim in data.get("claims", []):
        for review in claim.get("claimReview", []):   # one claim can be checked by several publishers
            pub = review.get("publisher", {})
            results.append(OnlineFactCheck(
                claim=claim.get("text", ""),
                claimant=claim.get("claimant", ""),
                rating=review.get("textualRating", ""),
                publisher=pub.get("name") or pub.get("site", "unknown publisher"),
                site=pub.get("site", ""),
                url=review.get("url", ""),
                title=review.get("title", ""),
                review_date=(review.get("reviewDate") or "")[:10],
                language=review.get("languageCode", ""),
            ))
    results = results[:max_results]
    _CACHE[key] = (time.time(), results)
    return results


def as_candidates(results: list[OnlineFactCheck]) -> list[dict]:
    """Same shape as local matches, so the same-claim check can compare both together."""
    return [{"id": f"G-{i}", "origin": "online", "claim_en": r.claim, "verdict": r.rating,
             "publisher": r.publisher, "sources": [r.url] if r.url else [], "date_checked": r.review_date,
             **{"online": asdict(r)}}
            for i, r in enumerate(results, 1)]


# =================================================
# quick test
# ================================================
if __name__ == "__main__":
    import sys

    q = " ".join(sys.argv[1:]) or "5G causes coronavirus"
    print(f'Query: "{q}"\n')
    found = search_online(q)
    if not found:
        print("No results (or a problem - see the log lines above).")
    for r in found:
        print(f"- {r.publisher} ({r.review_date}) rated: \"{r.rating}\"")
        print(f"  claim: {r.claim[:120]}")
        print(f"  {r.url}\n")