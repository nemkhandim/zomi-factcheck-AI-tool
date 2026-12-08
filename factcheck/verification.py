"""Verification + Quality Gate.

    verify(claim_en, evidence, translation_confidence) -> Verification

1) LLM: judge each evidence item (SUPPORT / CONTRADICT / RELATED, same event or not).
2) RULES (plain code, easy to test and explain) decide "strong" or "weak".
3) If strong: write an evidence summary WITHOUT a verdict (checked by a word filter).

The AI never decides the outcome on its own and never writes a verdict for users.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from . import config, prompts
from .llm import get_llm, get_structured_llm
from .logs import get_logger

log = get_logger("verification")

PROFESSIONAL = {"online_factcheck", "local_factcheck"}     # verdicts written by humans
VERDICT_WORDS = re.compile(r"\b(true|false|fake|hoax|correct|incorrect|misleading|debunked|"
                           r"accurate|inaccurate|real|genuine|myth)\b", re.I)

# Phrases showing the summary itself says the sources do NOT really back the claim (see AI-0005).
HEDGES = re.compile(r"\b(?:do(?:es)?\s+not|did\s+not|don't|doesn't|no\s+source|none\s+of)\b[^.]{0,60}?"
                    r"\b(?:directly|explicitly|specify|confirm|support|mention|address|state|say)", re.I)

# ============================================================== 
# 1) LLM judgement per item
# ===============================================================
class ItemJudgement(BaseModel):
    id: str = Field(description="Evidence id, e.g. E3")
    stance: Literal["SUPPORT", "CONTRADICT", "RELATED"] = Field(
        description="SUPPORT = the item shows the claim is TRUE, CONTRADICT = shows it is FALSE. Judge the MEANING, "
                    "not the words (e.g. claim 'X lost the court case', item 'the court ruled against X' = SUPPORT). "
                    "Use SUPPORT/CONTRADICT only if the item is clearly about this claim; otherwise RELATED")
    # NEW: general facts (population, geography...) are not "events" - the same fact counts as the same event
    same_event: bool = Field(description="True if it is about the same event, place and time period as the claim. "
                                         "For general facts (population, geography, science), True if it is about the same fact")
    reason: str = Field(description="One short sentence")


class Judgement(BaseModel):
    # NEW (ICJ bug): asked FIRST, as a separate question. The code checks that it agrees with the item labels,
    # so a flipped label (all sources marked CONTRADICT although they confirm the claim) can't become a verdict.
    claim_reading: Literal["TRUE", "FALSE", "UNCLEAR"] = Field(
        description="In plain words: if a reader believes the evidence, is the claim's MEANING true or false? "
                    "UNCLEAR if the evidence does not settle it")
    items: list[ItemJudgement]
    time_sensitive: bool = Field(description="True if the claim is about a recent or specific time "
                                             "(today, this week, tomorrow, a recent event)")
    sources_disagree: bool = Field(description="True if reliable sources contradict EACH OTHER about this claim")


def _judge(claim: str, evidence: list[dict]) -> Judgement:
    text = "\n".join(
        f"[{e['id']}] ({e['type']}, {e.get('publisher', '')}"
        + (f", rated '{e['rating']}'" if e.get("rating") else "")
        + (f", {e['date']}" if e.get("date") else "")
        + f") {e.get('title', '')} - {e.get('snippet', '')[:400]}"
        for e in evidence)
    return get_structured_llm(Judgement).invoke([
        ("system", prompts.VERIFY),
        ("human", prompts.VERIFY_TASK.format(claim=claim, evidence=text)),
    ])


# ================================================================ 
# 2) rules -> decision
# ===============================================================
@dataclass
class Verification:
    decision: str                          # "strong" | "weak"
    checks: list[tuple[str, bool, str]]    # (rule, passed, detail) - shown to reviewers
    relevant: list[dict] = field(default_factory=list)   # evidence items about this claim
    judgements: dict = field(default_factory=dict)       # id -> ItemJudgement
    summary: str = ""                      # evidence summary for users (no verdict), only if strong
    verdict: str = ""                      # "TRUE" or "FALSE" when sources clearly agree
    claim_reading: str = ""                # NEW: the AI's plain reading of the evidence (TRUE/FALSE/UNCLEAR)
    error: str = ""


def _age_days(d: str):
    try:
        return (date.today() - datetime.fromisoformat(d[:10]).date()).days
    except (ValueError, TypeError):
        return None


def _owner(site: str) -> str:
    """NEW: 'population.un.org' -> 'un.org': the trusted site it belongs to, so one organisation counts once."""
    site = (site or "").lower()
    return next((s for s in config.TRUSTED_SITES if site == s or site.endswith("." + s)), site)


def verify(claim_en: str, evidence: list[dict], translation_confidence: float = 1.0) -> Verification:
    usable = [e for e in evidence if not e.get("example")]        # example data never counts
    checks = []
    checks.append(("Translation confident enough for an automatic verdict",
            translation_confidence >= config.MIN_CONFIDENCE_FOR_AUTO_VERDICT,
            f"{translation_confidence:.0%} (needs {config.MIN_CONFIDENCE_FOR_AUTO_VERDICT:.0%})"))

    if len(usable) < len(evidence):
        checks.append(("Example data ignored", True, f"{len(evidence) - len(usable)} example item(s) skipped"))

    if not usable:
        checks.append(("Evidence found", False, "no usable evidence"))
        return Verification("weak", checks)

    try:
        j = _judge(claim_en, usable)
    except Exception as e:                    # error handling: can't judge -> never "strong"
        log.exception("Evidence judgement failed")
        checks.append(("Evidence judged", False, f"AI step failed: {type(e).__name__}"))
        return Verification("weak", checks, error=str(e))

    by_id = {x.id: x for x in j.items}
    relevant = [e for e in usable
                if e["id"] in by_id and by_id[e["id"]].same_event and by_id[e["id"]].stance != "RELATED"]
    publishers = {_owner(e.get("publisher", "")) for e in relevant}   # NEW: one organisation = one publisher
    professional = [e for e in relevant if e["type"] in PROFESSIONAL]

    enough = len(publishers) >= config.MIN_INDEPENDENT_SOURCES or bool(professional)
    checks.append(("Enough independent sources about THIS claim", enough,
                   f"{len(publishers)} publisher(s), {len(professional)} professional fact-check(s) "
                   f"(needs {config.MIN_INDEPENDENT_SOURCES} publishers or 1 fact-check)"))
    checks.append(("Sources do not contradict each other", not j.sources_disagree,
                   "sources disagree" if j.sources_disagree else "consistent"))

    supports = sum(1 for e in relevant if by_id[e["id"]].stance == "SUPPORT")
    contradicts = sum(1 for e in relevant if by_id[e["id"]].stance == "CONTRADICT")
    one_side = (supports > 0) != (contradicts > 0)      # all relevant sources point the same way
    checks.append(("Sources point to one answer", one_side, f"{supports} support, {contradicts} contradict"))
    if one_side:   # NEW (ICJ bug): the labels and the AI's plain reading must say the same thing
        expected = "TRUE" if supports else "FALSE"
        agrees = j.claim_reading == expected
        checks.append(("Labels agree with the plain reading of the evidence", agrees,
                       f"labels say {expected}, plain reading says {j.claim_reading}"))

    if j.time_sensitive:
        ages = [a for a in (_age_days(e.get("date", "")) for e in relevant) if a is not None]
        recent = (not ages) or min(ages) <= config.RECENT_DAYS   # unknown dates: rely on same_event
        checks.append(("Evidence is recent (time-sensitive claim)", recent,
                       f"newest evidence {min(ages)} days old" if ages else "no dates - judged by AI as same event"))

    decision = "strong" if all(passed for _, passed, _ in checks) else "weak"
    v = Verification(decision, checks, relevant, by_id, claim_reading=j.claim_reading)
    if decision == "strong":
        summary = summarize(claim_en, relevant)
        # NEW (Bug 2): only a TRUE answer can be "hedged". For a FALSE answer, "the sources do not
        # support the claim" is exactly what a correct summary says - it must not block the verdict.
        hedged = bool(supports and HEDGES.search(summary))
        checks.append(("Summary confirms the sources address the claim", not hedged,
                       "summary says the sources do not directly support it" if hedged else "consistent"))
        if hedged:
            v.decision = "weak"
            return v
        v.verdict = "TRUE" if supports else "FALSE"
        v.summary = summary
    return v


# ================================================================ 
# 3) evidence summary (without giving a verdict!)
# ===============================================================
def _source_list(items):
    return "\n".join(f"- {e.get('publisher', '')}: {e.get('title', '')} ({e.get('url', '')})" for e in items)


def summarize(claim_en: str, relevant: list[dict]) -> str:
    text = "\n".join(f"[{e['id']}] {e.get('publisher', '')}"
                     + (f" (rated '{e['rating']}')" if e.get("rating") else "")
                     + f": {e.get('title', '')} - {e.get('snippet', '')[:400]}" for e in relevant)
    try:
        reply = get_llm().invoke([("system", prompts.EVIDENCE_SUMMARY),
                                  ("human", prompts.EVIDENCE_SUMMARY_TASK.format(claim=claim_en, evidence=text))])
        summary = reply.content if isinstance(reply.content, str) else str(reply.content)
        summary = re.sub(r"^\s*#+.*$", "", summary, flags=re.M).strip()
    except Exception:
        log.exception("Summary failed")
        summary = ""
    # Safety filter: a summary must never contain a verdict -> fall back to a plain source list.
    if not summary.strip() or VERDICT_WORDS.search(summary):
        if summary:
            log.warning("Summary contained verdict words - replaced with source list: %r", summary[:200])
        summary = "Sources that discuss this claim:\n" + _source_list(relevant)
    else:
        summary += "\n\nSources:\n" + _source_list(relevant)
    return summary


# ==============================================================
# quick test
# ==============================================================
if __name__ == "__main__":
    import sys

    from .research_agent import research

    claim = " ".join(sys.argv[1:]) or "Drinking hot water cures covid"
    print(f"Claim: {claim}\n\nResearching ...")
    r = research(claim)
    print(f"{len(r['evidence'])} evidence items\n\nVerifying ...")
    v = verify(claim, r["evidence"], translation_confidence=0.9)

    print("\nEvidence judgements:")
    for e in r["evidence"]:
        jd = v.judgements.get(e["id"])
        tag = "EXAMPLE (skipped)" if e.get("example") else (f"{jd.stance:10s} same_event={jd.same_event}" if jd else "-")
        print(f"  [{e['id']}] {tag:32s} {e.get('publisher', '')}: {e.get('title', '')[:60]}")
        if jd:                                                   # NEW: why the AI chose this label
            print(f"         reason: {jd.reason}")
    print(f"\nPlain reading of the evidence: {v.claim_reading or '-'}")
    print("\nQuality gate rules:")
    for rule, passed, detail in v.checks:
        print(f"  {'✓' if passed else '✗'} {rule}: {detail}")
    print(f"\nDECISION: {v.decision.upper()}")
    if v.summary:
        print(f"\nEvidence summary for the user (no verdict):\n{v.summary}")