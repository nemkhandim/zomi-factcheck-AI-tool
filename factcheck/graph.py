"""The Zomi Fact-Checking pipeline (LangGraph).

    START → start_turn → read_attachments → translate_in → understand
      understand: follow-up → answer_followup → write_reply
                  chit-chat → decide
                  new claim → extract_claim → recall_user → local_check
    Source priority (stop at the first match):
      local_check  (our checked_facts.jsonl)  match → decide
      online_check (Google Fact Check)        match → decide
      research → verify                       → decide
    decide → write_reply → save_verified → (enqueue for human review if not verified) → remember → END

Outcomes (what the user gets):
    verified_local    instant: verdict from OUR human reviewers
    verified_online   instant: verdict from a professional fact-checker (publisher named)
    ai_verified       TRUE/FALSE because trusted sources clearly agree (sources shown)
    not_verified      "please don't share yet" -> sent to human reviewers
    degraded          an AI step failed -> sent to human reviewers
    followup / chitchat / not_claim   conversation replies

Knowledge grows: new AI-verified and Google-verified answers are saved to checked_facts.jsonl
(save_verified); reviewer verdicts are saved from the dashboard. Repeated questions are then
answered at level 1 (local), in any reply language.

Memory
    short-term: `history` in the graph state, saved per chat thread by a checkpointer
    long-term : memory.py (per nickname) - "asked before", reviewer updates later

Latency: every step is timed (state["timings"]; logged as TIMING lines in DEBUG_MODE).
Streaming: stream_turn() yields progress steps and the reply token by token, for the UI.
"""
import contextvars  # NEW (progress fix): the background run keeps the progress callback
import functools
import queue        # NEW (progress fix): hands progress messages from the background run to the screen
import threading   # NEW (speed): start Google Fact Check early, in the background
from concurrent.futures import ThreadPoolExecutor
import re          # NEW (Fix 4): used in write_reply() to remove "# Summary" headings
import time
from typing import Literal, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from . import config, memory, prompts, review_queue
from .attachments import read_all
from .llm import get_llm, get_structured_llm
from .logs import _progress_cb, get_logger, progress, set_progress_callback
from .online_factcheck import as_candidates, search_online
from .research_agent import research
from .retrieval import add_factcheck, get_store
from .translate import translate_reply, translate_to_english
from .verification import verify

log = get_logger("graph")


# =============================================================
# state of the conversation (short-term memory, kept between turns of the same chat)
# ============================================================= 
class State(TypedDict, total=False):
    # ---- input (every turn)
    input_text: str
    attachments: list[dict]
    user_id: str                 # "" = anonymous (nothing remembered long-term)
    reply_language: str          # Zomi | English | Burmese
    # ---- short-term memory (kept between turns of the same chat)
    history: list[dict]
    # ---- per turn
    full_text: str
    attachment_results: list[dict]
    detected_language: str
    english: str
    word_by_word: list[str]
    uncertain_terms: list[str]
    translation_confidence: float
    intent: str                  # new_claim | followup | chitchat
    standalone: str
    claim: str
    check_worthy: bool
    search_query: str
    asked_before: Optional[dict]
    candidates: list[dict]       # similar known fact-checks found (local, then online)
    matched: Optional[dict]
    match_reason: str
    evidence: list[dict]
    agent_steps: list[dict]
    research_error: str
    checks: list[dict]
    gate: str                    # strong | weak
    summary: str
    used_urls: list[str]         # NEW (#3): only the sources judged to be about THIS claim
    ai_verdict: str              # TRUE / FALSE when trusted sources clearly agree
    outcome: str
    reason: str
    reply_en: str
    reply: str
    saved_kb_id: Optional[str]   # id in checked_facts.jsonl if this answer was saved now
    queue_id: Optional[int]
    errors: list[str]
    degraded: bool
    timings: list[dict]          # [{"step": ..., "seconds": ...}] - how long each step took


KEEP_BETWEEN_TURNS = ("input_text", "attachments", "user_id", "reply_language", "history")
PER_TURN = [k for k in State.__annotations__ if k not in KEEP_BETWEEN_TURNS]


# ============================================================== 
# error handling for each node: if it fails, log it, use a SAFE fallback, 
# and (critical) mark the turn as degraded
# ==============================================================
# Plain names for the steps (shown to users and reviewers instead of function names).
STEP_NAMES = {
    "read_attachments": "Reading attachments", "translate_in": "Translation",
    "understand": "Understanding the message", "answer_followup": "Answering the follow-up",
    "extract_claim": "Finding the claim", "recall_user": "Memory",
    "local_check": "Our fact-checks", "online_check": "Google Fact Check",
    "research_node": "Web research", "verify_node": "Checking the evidence",
    "write_reply": "Writing the answer", "save_verified": "Saving to the knowledge base",
    "enqueue": "Sending to reviewers", "remember": "Saving memory",
}

# Network problems that are usually gone after a few seconds - worth one more try.
_TRANSIENT = ("Connection", "Timeout", "RateLimit", "InternalServer", "ServiceUnavailable", "APIStatus")


def _out_of_credit(e: Exception) -> bool:
    """NEW: OpenRouter answers 402 when the account balance can't cover the request."""
    return getattr(e, "status_code", None) == 402 or "402" in str(e)[:40]


def _is_transient(e: Exception) -> bool:
    if _out_of_credit(e):          # NEW: waiting 2 s won't add credit - don't retry
        return False
    return any(word in type(e).__name__ for word in _TRANSIENT)


def _friendly(e: Exception) -> str:
    """A plain-language reason for users and reviewers. Technical details go to the log only."""
    name = type(e).__name__
    if _out_of_credit(e):          # NEW
        return "the AI service account has run out of credit (top up OpenRouter)"
    if "Timeout" in name:
        return "the AI service took too long to answer"
    if "RateLimit" in name:
        return "the AI service is busy right now"
    if "Connection" in name:
        return "could not connect to the AI service (network problem)"
    if "NotFound" in name:      # NEW: e.g. a model was retired by OpenRouter
        return "an AI model is not available any more (the model name in config.py must be updated)"
    if any(k in name for k in ("InternalServer", "ServiceUnavailable", "APIStatus")):
        return "the AI service had a temporary problem"
    return "an unexpected problem occurred"


def safe(fallback, critical=True):
    """If a node fails: retry once if it was a short network problem; otherwise (or if the retry
    also fails) log the technical error, use a SAFE fallback, and record a plain-language message.
    critical=True marks the turn as degraded, so it can never produce an automatic verdict."""
    def wrap(fn):
        @functools.wraps(fn)
        def node(state):
            try:
                return fn(state)
            except Exception as first:
                error = first
                if _is_transient(first):
                    log.warning("Step %s: %s - retrying once in 2 s", fn.__name__, type(first).__name__)
                    time.sleep(2)
                    try:
                        return fn(state)
                    except Exception as second:
                        error = second
                log.error("Step %s failed: %s: %s", fn.__name__, type(error).__name__, error, exc_info=error)
                if _out_of_credit(error):                  # NEW: say clearly what to do
                    log.error("OUT OF CREDIT - top up the OpenRouter account (openrouter.ai/settings/credits)")
                if "NotFound" in type(error).__name__:     # NEW: say clearly what to do
                    log.error("MODEL NOT FOUND - check the model names in factcheck/config.py "
                              "(run: python -m factcheck.llm --check)")
                step = STEP_NAMES.get(fn.__name__, fn.__name__)
                after = "Sent to reviewers." if critical else "Continued with the other steps."
                out = fallback(state)
                out["errors"] = list(state.get("errors") or []) + [f"{step}: {_friendly(error)}. {after}"]
                if critical:
                    out["degraded"] = True
                return out
        return node
    return wrap

# helpers for prompts
def _history(state, turns=config.HISTORY_TURNS) -> str:
    h = (state.get("history") or [])[-turns:]
    return "\n".join(f"{t['role'].upper()}: {t['content']}" for t in h) or "(no earlier messages)"


# helpers for Zomi text
def _zomi_text(state) -> str:
    """The user's text if it was Zomi (saved with new knowledge so Zomi questions match directly)."""
    # NEW (Bug 3): Zomi messages with some English words are detected as "mixed" - save those too
    lang = (state.get("detected_language") or "").lower()
    return state.get("full_text", "") if lang.startswith(("zomi", "mixed")) else ""


# ================================================================ 
# reading and understanding
# ============================================================= 
def start_turn(state: State) -> State:
    """Clear last turn's results; keep the conversation history (short-term memory)."""
    out = {k: None for k in PER_TURN}
    out.update(errors=[], degraded=False, timings=[], history=state.get("history") or [],
               reply_language=state.get("reply_language") or "Zomi")
    return out


@safe(lambda s: {"full_text": (s.get("input_text") or "").strip(), "attachment_results": []}, critical=False)
def read_attachments(state: State) -> State:
    typed = (state.get("input_text") or "").strip()
    if not state.get("attachments"):
        return {"full_text": typed, "attachment_results": []}
    progress("Reading your attachments")
    extra, results = read_all(state["attachments"])
    return {"full_text": f"{typed}\n\n{extra}".strip(), "attachment_results": results}

# =============================================================
# translation and understanding
# =============================================================
@safe(lambda s: {"english": s.get("full_text", ""), "detected_language": "unknown",
                 "uncertain_terms": ["(translation failed)"], "translation_confidence": 0.0})
def translate_in(state: State) -> State:
    progress("Translating")
    t = translate_to_english(state["full_text"])
    if config.DEBUG_MODE:   # testing aid: see exactly how each message was understood
        log.info("TRANSLATION [%s, %.0f%%] %r -> %r | uncertain: %s", t.detected_language,
                 t.confidence * 100, state["full_text"][:200], t.english, ", ".join(t.uncertain_terms) or "-")
    return {"detected_language": t.detected_language, "english": t.english, "word_by_word": t.word_by_word,
            "uncertain_terms": t.uncertain_terms, "translation_confidence": t.confidence,
            "claim": t.claim, "check_worthy": t.check_worthy, "search_query": t.search_query}


class Understanding(BaseModel):
    intent: Literal["new_claim", "followup", "chitchat"]
    uses_context: bool = Field(default=False, description="True ONLY if the message cannot be understood "
                               "without earlier messages (e.g. 'he', 'it', 'that' refer to something said before)")
    standalone: str = Field(description="The message as one standalone English sentence (references resolved)")

# =============================================================
# understand the message in context (short-term memory)
# =============================================================
@safe(lambda s: {"intent": "new_claim", "standalone": s.get("english", "")}, critical=False)
def understand(state: State) -> State:
    """SHORT-TERM MEMORY: read the message in the context of this conversation."""
    if not state.get("history"):
        return {"intent": "new_claim", "standalone": state.get("english", "")}
    r = get_structured_llm(Understanding).invoke([
        ("system", prompts.UNDERSTAND),
        ("human", prompts.UNDERSTAND_TASK.format(history=_history(state), message=state.get("english", ""))),
    ])
    if state.get("attachments"):                 # a new file always means something to check
        r.intent = "new_claim"
    standalone = r.standalone if r.uses_context and r.standalone else state.get("english", "")
    return {"intent": r.intent, "standalone": standalone}

# route to the next node based on the intent
def route_understand(state) -> str:
    return {"followup": "answer_followup", "chitchat": "decide"}.get(state.get("intent"), "extract_claim")

# =============================================================
# follow-up questions (short-term memory)
# =============================================================
@safe(lambda s: {"outcome": "followup", "reply_en": "Sorry, I could not answer that right now."}, critical=False)
def answer_followup(state: State) -> State:
    progress("Looking back at our conversation")
    msg = get_llm().invoke([
        ("system", prompts.FOLLOWUP),
        ("human", prompts.FOLLOWUP_TASK.format(history=_history(state, 2 * config.HISTORY_TURNS),
                                               question=state.get("standalone", ""))),
    ])
    return {"outcome": "followup", "reason": "Follow-up answered from this conversation.",
            "reply_en": msg.content if isinstance(msg.content, str) else str(msg.content)}

# =============================================================
# 1. extract the claim (short-term memory)
# =============================================================
class ClaimExtraction(BaseModel):
    claim: str = Field(description="The single main factual claim, as one neutral, specific English sentence")
    check_worthy: bool = Field(description="True if it is a verifiable factual claim")
    search_query: str = Field(description="Short English web-search query (3-8 words) for this claim")


@safe(lambda s: {"claim": s.get("standalone", ""), "check_worthy": True,
                 "search_query": (s.get("standalone") or "")[:80]})
def extract_claim(state: State) -> State:
    # The translator already found the claim - reuse it, unless the conversation changed the meaning.
    if state.get("claim") and state.get("standalone") == state.get("english"):
        return {"claim": state["claim"], "check_worthy": state.get("check_worthy", True),
                "search_query": state.get("search_query") or state["claim"][:80]}
    progress("Finding the claim")
    r = get_structured_llm(ClaimExtraction).invoke([("system", prompts.EXTRACT_CLAIM),
                                                     ("human", state.get("standalone", ""))])
    return {"claim": r.claim, "check_worthy": r.check_worthy, "search_query": r.search_query}

# route to the next node based on whether it is a check-worthy claim
def route_extract(state) -> str:
    return "recall_user" if state.get("check_worthy") else "decide"

# long-term memory: did this user ask the same claim in an earlier visit?
@safe(lambda s: {"asked_before": None}, critical=False)
def recall_user(state: State) -> State:
    """LONG-TERM MEMORY: did this user ask the same claim in an earlier visit?"""
    return {"asked_before": memory.find_asked_before(state.get("user_id") or "", state.get("claim", ""))}


# ============================================================= 
# 2. already checked? (find local knowledge base first, then Google)
# =============================================================
class SameClaim(BaseModel):
    matched_id: Optional[str] = Field(default=None, description="id of the SAME claim, or null")
    reason: str = Field(description="One sentence")


def _compare(claim: str, candidates: list[dict]):
    """Ask the AI whether any candidate is the SAME claim. Returns (matched or None, reason).
    No AI call at all when there are no candidates."""
    usable = [c for c in candidates if not c.get("example")]   # EXAMPLE-DATA GUARD
    if not usable:
        return None, "No similar fact-checks."
    listing = "\n".join(f"[{c['id']}] ({c.get('publisher', '')}) {c['claim_en']}" for c in usable)
    r = get_structured_llm(SameClaim).invoke([
        ("system", prompts.SAME_CLAIM),
        ("human", prompts.SAME_CLAIM_TASK.format(claim=claim, candidates=listing)),
    ])
    return next((c for c in usable if c["id"] == r.matched_id), None), r.reason   # ignore invented ids


# ---- NEW (speed): Google Fact Check runs IN THE BACKGROUND while we check our own fact-checks ----
# Before: our check, THEN Google. Now both at the same time; online_check() just picks up the result.
# Same search, same results - only earlier. (If our own check finds a match, the result is simply unused.)
_GOOGLE_POOL = ThreadPoolExecutor(max_workers=4)
_GOOGLE_EARLY: dict = {}            # search text -> running background search
_GOOGLE_LOCK = threading.Lock()


def _google_query(state) -> str:
    return state.get("search_query") or state.get("claim", "")


def _start_google_early(state):
    q = _google_query(state)
    if not q:
        return
    with _GOOGLE_LOCK:
        for old in [k for k, f in _GOOGLE_EARLY.items() if f.done()]:   # forget finished, unused ones
            _GOOGLE_EARLY.pop(old)
        if q not in _GOOGLE_EARLY:
            _GOOGLE_EARLY[q] = _GOOGLE_POOL.submit(search_online, q)


def _google_results(state):
    q = _google_query(state)
    with _GOOGLE_LOCK:
        early = _GOOGLE_EARLY.pop(q, None)
    if early is not None:
        try:
            return early.result(timeout=config.ONLINE_TIMEOUT + 5)
        except Exception:
            log.warning("Early Google search failed - searching again")
    return search_online(q)
# ---- end of NEW ----


@safe(lambda s: {"candidates": [], "matched": None,
                 "match_reason": "Local check failed - continued with Google Fact Check and web research."},
      critical=False)
def local_check(state: State) -> State:
    """Level 1: our own knowledge base (checked_facts.jsonl). Free and instant."""
    _start_google_early(state)      # NEW (speed): Google starts now, in the background
    progress("Checking local fact-checks database")
    store = get_store()
    local = [{"id": fc.id, "origin": "local", "verified_by": fc.verified_by, "claim_en": fc.claim_en,
              "verdict": fc.verdict, "explanation": fc.explanation, "explanation_zomi": fc.explanation_zomi,
              "sources": fc.sources, "date_checked": fc.date_checked,
              "publisher": fc.publisher or "TruthLens reviewers", "example": fc.example, "score": round(score, 3)}
             for fc, score in store.search(state.get("full_text", ""), state.get("claim", ""), k=3)
             if score >= store.threshold]
    
    best = next((c for c in local if not c["example"]), None)
    if best and best["score"] >= config.EXACT_MATCH_SCORE:     # same question as before: no AI call
        return {"candidates": local, "matched": best,
                "match_reason": f"Our fact-checks: near-exact match (similarity {best['score']})."}
    matched, reason = _compare(state["claim"], local)
    return {"candidates": local, "matched": matched, "match_reason": reason}


def route_local(state) -> str:
    return "decide" if state.get("matched") else "online_check"


@safe(lambda s: {"matched": None, "match_reason": "Google Fact Check failed."}, critical=False)
def online_check(state: State) -> State:
    """Level 2: professional fact-checkers worldwide (Google Fact Check)."""
    progress("Checking Google Fact Check")
    online = as_candidates(_google_results(state))   # NEW (speed): usually already finished
    matched, reason = _compare(state["claim"], online)
    return {"candidates": (state.get("candidates") or []) + online, "matched": matched, "match_reason": reason}


def route_online(state) -> str:
    return "decide" if state.get("matched") else "research"


# ================================================================ 
# 3. research and verify (level 3)
# ================================================================
@safe(lambda s: {"evidence": [], "agent_steps": [], "research_error": "research step failed"}, critical=False)
def research_node(state: State) -> State:
    progress("Researching trusted websites")
    r = research(state["claim"], original_text=state.get("full_text", ""),
                 search_query=state.get("search_query") or "")      # NEW (#6): used by the "direct" planner
    return {"evidence": r["evidence"], "agent_steps": r["steps"], "research_error": r["error"]}


@safe(lambda s: {"gate": "weak", "checks": [], "summary": "", "ai_verdict": ""}, critical=False)
def verify_node(state: State) -> State:
    progress("Checking the evidence")
    v = verify(state["claim"], state.get("evidence") or [], state.get("translation_confidence") or 0)
    return {"gate": v.decision, "summary": v.summary, "ai_verdict": v.verdict,
            "used_urls": [e["url"] for e in v.relevant if e.get("url")],      # NEW (#3)
            "checks": [{"rule": r, "passed": p, "detail": d} for r, p, d in v.checks]}


# ================================================================ 
# 4. decide and answer
# ================================================================
def decide(state: State) -> State:
    if state.get("intent") == "chitchat":
        return {"outcome": "chitchat", "reason": "Greeting or chit-chat."}
    if state.get("check_worthy") is False:
        return {"outcome": "not_claim", "reason": "Not a checkable factual claim."}
    if state.get("degraded"):
            return {"outcome": "degraded", "reason": "Some steps could not run: " + " ".join(state.get("errors") or [])}

    conf = state.get("translation_confidence") or 0
    m = state.get("matched")
    if m and conf >= config.MIN_TRANSLATION_CONFIDENCE:
        if m["origin"] == "online":
            kind = "verified_online"
        else:   # saved in our knowledge base: answer the way it was originally verified
            kind = {"online": "verified_online", "ai": "ai_verified"}.get(m.get("verified_by"), "verified_local")
        return {"outcome": kind, "reason": f"Same claim as {m['id']} ({m.get('publisher')})."}
    if m:
        return {"outcome": "not_verified",
                "reason": f"Possible match, but translation confidence is only {conf:.0%}."}
    if state.get("gate") == "strong" and state.get("ai_verdict"):
        direction = "support" if state["ai_verdict"] == "TRUE" else "contradict"
        return {"outcome": "ai_verified", "reason": f"Trusted sources clearly {direction} the claim."}
    if state.get("gate") == "strong":
        return {"outcome": "evidence", "reason": "Strong evidence, but no clear answer."}
    return {"outcome": "not_verified", "reason": "Not enough reliable evidence."}


# NEW (verdict line for professional fact-checkers): their ratings are their own words.
# Only CLEAR ratings get our ✅/❌ line; unclear ones ("Misleading", "Partly false") keep their own word only.
_CLEARLY_FALSE = {"false", "fake", "incorrect", "wrong", "hoax", "fabricated", "baseless", "not true",
                  "pants on fire", "fake news", "false claim", "totally false", "completely false"}
_CLEARLY_TRUE = {"true", "correct", "accurate"}


def _rating_key(rating: str) -> str:
    """'False' -> 'FALSE', 'Correct' -> 'TRUE', 'Misleading' -> '' (no line)."""
    r = " ".join((rating or "").lower().strip(" .!\"'").split())
    return "FALSE" if r in _CLEARLY_FALSE else "TRUE" if r in _CLEARLY_TRUE else ""


def _translate_with_retry(text: str, language: str, reviewed_zomi: str) -> str:
    """NEW (Bug 5): translate the reply; after a short network problem, wait 2 s and try once more."""
    try:
        return translate_reply(text, language, reviewed_zomi)
    except Exception as e:
        if not _is_transient(e):
            raise
        log.warning("Reply translation: %s - retrying once in 2 s", type(e).__name__)
        time.sleep(2)
        return translate_reply(text, language, reviewed_zomi)


# NEW (Bug 5, part B): if building the answer fails for any OTHER reason, say so everywhere:
# outcome "degraded" makes the badge match the text, and route_reply() sends the claim to reviewers.
@safe(lambda s: {"reply": prompts.REPLY["degraded"], "outcome": "degraded"}, critical=False)
def write_reply(state: State) -> State:
    """Fixed templates (verdicts only from stored data or the rule-based gate), then translation (streamed)."""
    o, R = state["outcome"], prompts.REPLY
    m = state.get("matched") or {}
    reply = state.get("reply_en") or ""          # follow-up answers are already written
    reviewed_zomi = ""

    if o in ("chitchat", "not_claim", "not_verified", "degraded"):
        reply = R[o]
    elif o == "verified_local":
        reply = R["verified_local"].format(verdict=m["verdict"], explanation=m.get("explanation", ""))
        reply += f"\nChecked on: {m['date_checked']}." if m.get("date_checked") else ""
        reply += ("\nSources: " + ", ".join(m["sources"])) if m.get("sources") else ""
        reviewed_zomi = m.get("explanation_zomi", "")
    elif o == "verified_online":
        reply = R["verified_online"].format(publisher=m["publisher"], rating=m["verdict"])
        reply += f"\nChecked on: {m['date_checked']}." if m.get("date_checked") else ""
        reply += ("\nSource: " + m["sources"][0]) if m.get("sources") else ""
    elif o == "ai_verified":
        verdict = state.get("ai_verdict") or m.get("verdict")          # fresh, or saved earlier
        summary = state.get("summary") or m.get("explanation", "")
        # NEW (Fix 4): remove Markdown headings like "# Summary" (they became the big "Tomkim" title).
        # Also cleans explanations that were saved before this fix.
        summary = re.sub(r"^\s*#+.*$", "", summary, flags=re.M).strip()
        text =("TRUE - trusted sources confirm it" if verdict == "TRUE"
                else "FALSE - trusted sources say it is not correct")
        reply = R["ai_verified"].format(verdict_text=text, summary=summary)
        if m.get("date_checked"):
            reply += f"\nChecked on: {m['date_checked']}."
    elif o == "evidence":
        reply = R["evidence"].format(summary=state.get("summary", ""))

    before = state.get("asked_before")
    if before and o.startswith(("verified", "ai_verified", "evidence", "not_verified")):
        reply = R["asked_before"].format(date=before["created_at"][:10]) + " " + reply

    progress("Writing the answer")
    language = state.get("reply_language") or "Zomi"
    errors = list(state.get("errors") or [])

    # ---- NEW (Bug 5, part A): if only the TRANSLATION fails, show the English answer ----
    # (before: the user saw "could not check" while the badge said Verified)
    try:
        translated = _translate_with_retry(reply, language, reviewed_zomi)
    except Exception as e:
        log.error("Reply translation failed: %s: %s", type(e).__name__, e, exc_info=e)
        if "NotFound" in type(e).__name__:          # NEW: e.g. REPLY_MODEL was retired
            log.error("MODEL NOT FOUND - check REPLY_MODEL in factcheck/config.py "
                      "(run: python -m factcheck.llm --check)")
        note = config.TRANSLATION_FAILED_NOTE.get(language) or config.TRANSLATION_FAILED_NOTE["English"]
        translated = f"{reply}\n\n_{note}_"
        errors.append(f"Writing the answer: translation failed ({_friendly(e)}). English answer shown.")
    # ---- end of NEW ----

    # ---- NEW (Fix 3): a clear verdict line on top, added by CODE after translation ----
    # The AI translation can drop or blur "TRUE"; this line can never be changed by the AI.
    # The words come from VERDICT_LINE in factcheck/config.py (you write the Zomi text there).
    key = ""
    if o == "ai_verified":
        key = (state.get("ai_verdict") or m.get("verdict") or "").upper()
    elif o == "verified_local":
        key = (m.get("verdict") or "").upper()
    elif o == "verified_online":                       # NEW: AP, AFP, Reuters ... clear ratings only
        key = _rating_key(m.get("verdict"))
    elif o in ("not_verified", "evidence"):
        key = "UNVERIFIED"
    lines = config.VERDICT_LINE.get(language) or config.VERDICT_LINE["English"]   # e.g. Burmese not written yet
    line = lines.get(key, "")
    if line:
        translated = f"**{line}**\n\n{translated}"
    # ---- end of NEW ----

    return {"reply_en": reply, "reply": translated, "errors": errors}   # NEW (Bug 5): errors added


# ==============================================================
# 5. knowledge, human review and memory (long-term)
# ==============================================================
@safe(lambda s: {"saved_kb_id": None}, critical=False)
def save_verified(state: State) -> State:
    """Shared long-term knowledge: NEW verified answers are saved to checked_facts.jsonl,
    so the next person asking (in any language) gets an instant answer at level 1."""
    o, m = state.get("outcome"), state.get("matched") or {}
    if o == "ai_verified" and not m:                       # fresh AI verdict from trusted sources
        # NEW (#3): save only the sources judged to be about THIS claim (before: every search result)
        urls = state.get("used_urls") or [e["url"] for e in (state.get("evidence") or [])
                                          if e.get("url") and not e.get("example")]
        kb = add_factcheck(claim_en=state["claim"], claim_zomi=_zomi_text(state), verdict=state["ai_verdict"],
                           explanation=state.get("summary", ""), sources=urls[:5], verified_by="ai")
    elif o == "verified_online" and m.get("origin") == "online":   # found on Google Fact Check
        kb = add_factcheck(claim_en=state["claim"], claim_zomi=_zomi_text(state), verdict=m["verdict"],
                           explanation=f'Rated "{m["verdict"]}" by {m["publisher"]}.',
                           sources=m.get("sources", []), verified_by="online", publisher=m["publisher"])
    else:
        return {"saved_kb_id": None}                       # already in the knowledge base, or not verified
    return {"saved_kb_id": kb}

# route to the next node based on whether it should be sent to human review or remembered
def route_reply(state) -> str:
    o = state.get("outcome")
    if o in ("evidence", "not_verified", "degraded") or (o == "ai_verified" and config.AUDIT_AI_VERDICTS
                                                         and state.get("saved_kb_id")):
        return "enqueue"
    return "remember"

# enqueue for human review (long-term memory): the reviewer will update the verdict later
@safe(lambda s: {"queue_id": None}, critical=False)
def enqueue(state: State) -> State:
    return {"queue_id": review_queue.add({
        "user_message": state.get("input_text"),          # exactly what the user typed
        "original_text": state.get("full_text"), "detected_language": state.get("detected_language"),
        "english": state.get("english"), "claim": state.get("claim"),
        "translation_confidence": state.get("translation_confidence"), "reason": state.get("reason"),
        "outcome": state.get("outcome"), "ai_verdict": state.get("ai_verdict"),
        "kb_id_auto": state.get("saved_kb_id"),            # reviewer verdict will UPDATE this entry
        "evidence": state.get("evidence"), "checks": state.get("checks"), "agent_steps": state.get("agent_steps"),
        "summary": state.get("summary"), "candidates": state.get("candidates"),
        "attachments": state.get("attachment_results"), "errors": state.get("errors"),
        "word_by_word": state.get("word_by_word"), "uncertain_terms": state.get("uncertain_terms")})}

# long-term memory: add this turn to the chat history, and log the claim (if nickname)
@safe(lambda s: {}, critical=False)
def remember(state: State) -> State:
    """Short-term memory: add this turn to the chat history. Long-term: log the claim (if nickname)."""
    said = state.get("standalone") or state.get("english") or state.get("input_text") or ""
    if state.get("attachment_results"):
        said += f"  [sent {len(state['attachment_results'])} attachment(s)]"
    history = (state.get("history") or []) + [{"role": "user", "content": said},
                                               {"role": "assistant", "content": state.get("reply_en", "")}]

    o = state.get("outcome") or ""
    if o.startswith("verified") or o in ("ai_verified", "evidence", "not_verified", "degraded"):
        verdict = state.get("ai_verdict") or (state.get("matched") or {}).get("verdict", "")
        memory.log_claim(state.get("user_id") or "", state.get("claim", ""),
                         "verified" if o.startswith("verified") or o == "ai_verified" else o,
                         verdict, state.get("queue_id"))
    return {"history": history[-40:]}


# ================================================================ 
# build the graph
# ===============================================================
def _timed(name, fn):
    """Stopwatch around a step: adds {"step", "seconds"} to state["timings"] and logs it."""
    @functools.wraps(fn)
    def node(state):
        t0 = time.perf_counter()
        out = fn(state) or {}
        seconds = round(time.perf_counter() - t0, 2)
        base = out["timings"] if "timings" in out else state.get("timings")
        out["timings"] = list(base or []) + [{"step": name, "seconds": seconds}]
        if config.DEBUG_MODE:
            log.info("TIMING %-16s %6.2f s", name, seconds)
        return out
    return node


def build_graph(checkpointer=None):
    g = StateGraph(State)
    for name, fn in [("start_turn", start_turn), ("read_attachments", read_attachments),
                     ("translate_in", translate_in), ("understand", understand),
                     ("answer_followup", answer_followup), ("extract_claim", extract_claim),
                     ("recall_user", recall_user), ("local_check", local_check), ("online_check", online_check),
                     ("research", research_node), ("verify", verify_node), ("decide", decide),
                     ("write_reply", write_reply), ("save_verified", save_verified),
                     ("enqueue", enqueue), ("remember", remember)]:
        g.add_node(name, _timed(name, fn))

    g.add_edge(START, "start_turn")
    g.add_edge("start_turn", "read_attachments")
    g.add_edge("read_attachments", "translate_in")
    g.add_edge("translate_in", "understand")
    g.add_conditional_edges("understand", route_understand, ["extract_claim", "answer_followup", "decide"])
    g.add_edge("answer_followup", "write_reply")
    g.add_conditional_edges("extract_claim", route_extract, ["recall_user", "decide"])
    g.add_edge("recall_user", "local_check")
    g.add_conditional_edges("local_check", route_local, ["decide", "online_check"])     # level 1
    g.add_conditional_edges("online_check", route_online, ["decide", "research"])       # level 2
    g.add_edge("research", "verify")                                                     # level 3
    g.add_edge("verify", "decide")
    g.add_edge("decide", "write_reply")
    g.add_edge("write_reply", "save_verified")
    g.add_conditional_edges("save_verified", route_reply, ["enqueue", "remember"])
    g.add_edge("enqueue", "remember")
    g.add_edge("remember", END)
    return g.compile(checkpointer=checkpointer)


def make_checkpointer():
    """Short-term memory storage: SQLite (survives restarts), or RAM as a fallback."""
    try:
        import sqlite3

        from langgraph.checkpoint.sqlite import SqliteSaver
        config.CHECKPOINT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        return SqliteSaver(sqlite3.connect(config.CHECKPOINT_DB_PATH, check_same_thread=False))
    except ImportError:
        from langgraph.checkpoint.memory import MemorySaver
        log.warning("langgraph-checkpoint-sqlite not installed - chat memory is kept in RAM only.")
        return MemorySaver()


# ================================================================ 
# streaming reply (used by the app.py)
# ==============================================================
def stream_turn(graph, inputs: dict, thread_id: str):
    """Run one chat turn and yield events as they happen:
        {"type": "progress", "text": ...}   a pipeline step started
        {"type": "token", "text": ...}      a piece of the reply while it is being written
        {"type": "done", "state": {...}}    the final result

    NEW (progress fix): the pipeline runs in a background thread and every event goes into a queue
    the moment it happens. Before, progress messages waited until the AI sent its first text, so
    "Translating..." appeared late while the translation model was still thinking.
    """
    cfg = {"configurable": {"thread_id": thread_id}}
    events: queue.Queue = queue.Queue()
    finished = object()                          # marks the end of the run

    def run():
        try:
            for chunk, meta in graph.stream(inputs, cfg, stream_mode="messages"):
                text = chunk.content if isinstance(getattr(chunk, "content", None), str) else ""
                if meta.get("langgraph_node") == "write_reply" and text:
                    events.put({"type": "token", "text": text})
        except BaseException as e:               # hand any error to the caller, as before
            events.put(e)
        finally:
            events.put(finished)

    token = set_progress_callback(lambda msg: events.put({"type": "progress", "text": msg}))
    try:
        context = contextvars.copy_context()     # the background run sees the progress callback
    finally:
        _progress_cb.reset(token)
    worker = threading.Thread(target=context.run, args=(run,), daemon=True)
    worker.start()
    last_step = None
    while True:
        try:
            item = events.get(timeout=1)         # waits for the next event ...
        except queue.Empty:                      # ... but at least once a second: repeat the current
            if last_step:                        # step, so the app's "(12 s)" counter keeps moving
                yield last_step
            continue
        if item is finished:
            break
        if isinstance(item, BaseException):
            raise item
        if item["type"] == "progress":
            last_step = item
        yield item
    worker.join()
    yield {"type": "done", "state": graph.get_state(cfg).values}


# ===============================================================
# quick test: a conversation in the terminal
# =============================================================
if __name__ == "__main__":
    import sys
    import uuid

    turns = sys.argv[1:] or ["Drinking hot water cures covid", "What is the source?"]
    graph = build_graph(make_checkpointer())
    thread = uuid.uuid4().hex
    for text in turns:
        print(f"\nYOU: {text}")
        started = time.perf_counter()
        shown = None                                     # NEW: print each step once (it repeats every second)
        for ev in stream_turn(graph, {"input_text": text, "attachments": [], "user_id": "test-user",
                                      "reply_language": "English"}, thread):
            if ev["type"] == "progress":
                if ev["text"] != shown:
                    print(f"   … {ev['text']}")
                    shown = ev["text"]
            elif ev["type"] == "token":
                print(ev["text"], end="", flush=True)
            else:
                s = ev["state"]
                print(f"\n\nBOT ({s['outcome']}): {s['reply']}")
                print(f"   understood as : {s.get('english')}  ({(s.get('translation_confidence') or 0):.0%})")
                print(f"   reason        : {s.get('reason')}")
                for c in s.get("checks") or []:
                    print(f"   {'✓' if c['passed'] else '✗'} {c['rule']}: {c['detail']}")
                print(f"   saved to knowledge base: {s.get('saved_kb_id') or '-'}"
                      f"  | queued: {s.get('queue_id')}  | errors: {s.get('errors') or '-'}")
                print(f"   ⏱ total {time.perf_counter() - started:.1f} s:")
                for t in sorted(s.get("timings") or [], key=lambda x: -x["seconds"]):
                    if t["seconds"] >= 0.05:
                        print(f"      {t['step']:16s} {t['seconds']:6.2f} s")