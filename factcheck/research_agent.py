"""Research agent: an AI agent that decides which tools to call to gather evidence.

Runs only at LEVEL 3 - after our own fact-checks (level 1) and Google Fact Check (level 2)
found no match - so it searches trusted websites (plus the Zomi dictionary if needed).

Built as a LangGraph loop:

    START -> agent --(wants tools?)--> tools --> agent --> ... --> END
                    \\--(done, or round limit reached)-----------------/

The agent (LLM with tools bound via function calling) chooses tools and queries.
When it asks for several searches at once, they run IN PARALLEL (same time).
The TOOLS record every source they return into an evidence list, so evidence always
comes from real search results - the AI cannot invent a source.

    research(claim_en, original_text="", search_query="")
        -> {"evidence": [...], "steps": [...], "notes": str, "error": str}

NEW (#6 experiment) - RESEARCH_PLANNER in config.py:
    "agent"   the AI plans the searches first (as before)
    "direct"  no planning step: search straight away with the translator's search text and the claim,
              and CODE decides "recent" from time words in the claim. Faster; test before keeping it.
"""
import contextvars
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TypedDict
from urllib.parse import urlparse

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph

from . import config, prompts
from .language_helper import lookup
from .llm import get_llm
from .logs import get_logger, progress
from .online_factcheck import search_online
from .retrieval import get_store
import re

log = get_logger("research") # logger for the research agent (LangGraph) - separate from the main app log

# Evidence collected during ONE research run (a context variable keeps runs separate).
_evidence: contextvars.ContextVar = contextvars.ContextVar("evidence")
_evidence_lock = threading.Lock()
_claim: contextvars.ContextVar = contextvars.ContextVar("claim", default="")   # claim of this run


def _add_evidence(item: dict) -> str:
    """Store an evidence item (skip duplicate URLs) and return its id, e.g. 'E3'.
    Locked, because several searches may add evidence at the same moment."""
    with _evidence_lock:
        items = _evidence.get()
        for e in items:
            if item.get("url") and e.get("url") == item["url"]:
                return e["id"]
        item["id"] = f"E{len(items) + 1}"
        items.append(item)
        return item["id"]


def _is_front_page(url: str) -> bool:
    """NEW (#3): 'https://www.irrawaddy.com' or '.../news/' - a site's front or section page lists many
    stories, so its preview can mention the claim without being an article about it."""
    path = urlparse(url).path.strip("/")
    return path == "" or path.lower() in {"news", "en", "en/news", "world", "opinion", "latest"}


def _is_trusted(url: str) -> bool:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return any(host == s or host.endswith("." + s) for s in config.TRUSTED_SITES)


# ================================================================ 
# web search backends to call from the agent (Tavily or DuckDuckGo)
# ===============================================================
_HTTP = None   # NEW (speed): ONE web connection to Tavily, reused by every search


def _http():
    """The shared connection (created on first use). Saves the connection set-up on every search."""
    global _HTTP
    if _HTTP is None:
        import httpx
        _HTTP = httpx.Client(timeout=20)
    return _HTTP


def _tavily_search(query: str, recent: bool = False):
    """Tavily search API (normal httpx networking). Returns a list of results or an error string."""
    payload = {"query": query, "include_domains": config.TRUSTED_SITES,
               "max_results": config.WEB_MAX_RESULTS, "search_depth": "basic"}
    if recent:
        payload.update({"topic": "news", "time_range": "month"})
    import httpx
    try:
        try:
            r = _http().post(config.TAVILY_URL, json=payload,      # NEW (speed): reused connection
                             headers={"Authorization": f"Bearer {config.TAVILY_API_KEY}"})
        except httpx.TransportError as e:
            # NEW: Tavily sometimes closes an idle reused connection ("SSL ... EOF") - try once more
            log.info("Tavily connection dropped (%s) - retrying once", type(e).__name__)
            r = _http().post(config.TAVILY_URL, json=payload,
                             headers={"Authorization": f"Bearer {config.TAVILY_API_KEY}"})
        if r.status_code in (401, 403):
            log.error("Tavily: key rejected (%s). Check TAVILY_API_KEY.", r.status_code)
            return "Web search is not available (invalid key)."
        if r.status_code in (429, 432):
            log.warning("Tavily: limit reached (%s).", r.status_code)
            return "Web search limit reached for now. Continue without web results."
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        log.warning("Tavily search failed: %s", e)
        return f"Web search failed ({type(e).__name__}). Try another query or continue without it."
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": (x.get("content") or "")[:500],
             "date": (x.get("published_date") or "")[:10]} for x in data.get("results", [])]


def _ddgs_search(query: str):
    """Fallback without an API key (DuckDuckGo; may fail on some networks)."""
    try:
        from ddgs import DDGS
    except ImportError:
        return "Web search is not installed and no TAVILY_API_KEY is set."
    site_filter = " OR ".join(f"site:{s}" for s in config.TRUSTED_SITES)
    try:
        raw = DDGS().text(f"{query} ({site_filter})", max_results=config.WEB_MAX_RESULTS * 3) or []
    except Exception as e:
        log.warning("DuckDuckGo search failed: %s", e)
        return f"Web search failed ({type(e).__name__}). Try another query or continue without it."
    return [{"title": x.get("title", ""), "url": x.get("href", ""), "snippet": x.get("body", "")} for x in raw]

# Words too common to show a result is about THIS claim.
_GENERIC = {"myanmar", "burma", "news", "the", "asean", "chin", "state", "village", "town", "army",
            "military", "government", "junta", "people", "attack", "attacked", "killed", "report"}


def _key_terms(text: str, skip_first: bool = False) -> list[str]:
    """Names in the text (capitalised words, e.g. Zoland, ZRA, Saizang) - not generic words.
    skip_first: ignore the first word of a sentence (capitalised only because it starts the sentence)."""
    words = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", text)
    return [w.lower() for i, w in enumerate(words)
            if (w[0].isupper() or w.isupper()) and w.lower() not in _GENERIC
            and not (skip_first and i == 0 and not w.isupper())]


def _relevant(results: list[dict], query: str) -> list[dict]:
    """Keep results that mention at least one key name from the query OR the claim.
    Burmese-script results are kept (English names can't be matched in them)."""
    terms = set(_key_terms(query)) | set(_key_terms(_claim.get(), skip_first=True))
    if not terms:
        return results
    patterns = [re.compile(rf"\b{re.escape(t)}\b") for t in terms]     # whole words: 'min' != 'minister'
    keep = []
    for r in results:
        text = f"{r['title']} {r['snippet']}".lower()
        if re.search(r"[\u1000-\u109F]", r["title"]) or any(p.search(text) for p in patterns):
            keep.append(r)
    return keep

# ================================================================ 
# the tools that the agent can call (searches and dictionary lookup)
# ===============================================================
@tool
def search_trusted_web(query: str, recent: bool = False) -> str:
    """Search news and official websites on our trusted list. Use short English queries (3-8 words).
    Set recent=True ONLY for things that happened in the last few weeks (today, this week, a new event).
    For general facts (population, geography, health, science, history) use recent=False."""
    # NEW: wording above now matches rule 1 in prompts.RESEARCH_AGENT (the AI reads both)
    raw = _tavily_search(query, recent) if config.TAVILY_API_KEY else _ddgs_search(query)
    if isinstance(raw, str):                     # an error message for the agent
        return raw
    # Enforce the trusted list ourselves, whatever the search engine returned.
    results = [r for r in raw if _is_trusted(r["url"]) and not _is_front_page(r["url"])  # NEW (#3): no front pages
               ][:config.WEB_MAX_RESULTS]
    results = _relevant(results, query)
    if not results:
        return "No results from trusted sites. Try different words."
    lines = []
    for r in results:
        site = urlparse(r["url"]).netloc.removeprefix("www.")
        eid = _add_evidence({"type": "web", "title": r["title"], "url": r["url"],
                             "publisher": site, "snippet": r["snippet"], "date": r.get("date", "")})
        lines.append(f"[{eid}] {site} {r.get('date', '')}: {r['title']} - {r['snippet']}")
    return "\n".join(lines)


@tool
def lookup_zomi_words(text: str) -> str:
    """Look up Zomi words or phrases in our Zomi-English dictionary and glossary."""
    entries = lookup(text, "zomi", limit=20)
    if not entries:
        return "No dictionary entries found."
    return "\n".join(f"{e['zomi']} = {e['english']} ({e['source']})" for e in entries)


# Not given to the agent any more (levels 1 and 2 already searched these), but kept
# here so they can be re-enabled or tested on their own.
@tool
def search_fact_checks(query: str) -> str:
    """Search OUR local database of verified fact-checks. Works with English or Zomi text."""
    store = get_store()
    hits = store.search(query, k=3)
    if not hits:
        return "No local fact-checks found."
    lines = []
    for fc, score in hits:
        eid = _add_evidence({"type": "local_factcheck", "title": fc.claim_en, "url": (fc.sources or [""])[0],
                             "publisher": fc.publisher or "TruthLens reviewers", "rating": fc.verdict,
                             "snippet": fc.explanation, "date": fc.date_checked, "score": round(score, 3),
                             "example": fc.example})
        lines.append(f"[{eid}] similarity {score:.2f} | rated {fc.verdict} | {fc.claim_en} | {fc.explanation}")
    return "\n".join(lines)


@tool
def search_google_fact_check(query: str) -> str:
    """Search fact-checks published by professional fact-checkers worldwide. Use short English queries."""
    results = search_online(query)
    if not results:
        return "No published fact-checks found for this query."
    lines = []
    for r in results:
        eid = _add_evidence({"type": "online_factcheck", "title": r.claim, "url": r.url, "publisher": r.publisher,
                             "rating": r.rating, "snippet": r.title, "date": r.review_date})
        lines.append(f"[{eid}] {r.publisher} ({r.review_date}) rated \"{r.rating}\": {r.claim}")
    return "\n".join(lines)


TOOLS = [search_trusted_web, lookup_zomi_words]   # local + Google were already checked before research
TOOLS_BY_NAME = {t.name: t for t in TOOLS}
TOOL_LABELS = {"search_trusted_web": "trusted websites", "lookup_zomi_words": "the Zomi dictionary",
               "search_fact_checks": "our fact-checks", "search_google_fact_check": "Google Fact Check"}


# ================================================================ 
#  the agent loop (LangGraph)
# ===============================================================
class AgentState(TypedDict, total=False):
    messages: list
    rounds: int
    steps: list[dict]       # trace of tool calls with timing (shown to reviewers / timing panel)

def agent_node(state: AgentState) -> AgentState:
    llm = get_llm().bind_tools(TOOLS)            # function calling: the model may request tools
    reply = llm.invoke(state["messages"])
    return {"messages": state["messages"] + [reply], "rounds": state.get("rounds", 0) + 1}

def _run_tool(call) -> tuple[str, float]:
    """Run one tool call. Returns (output, seconds). Never raises."""
    fn = TOOLS_BY_NAME.get(call["name"])
    t0 = time.perf_counter()
    try:
        output = fn.invoke(call["args"]) if fn else f"Unknown tool: {call['name']}"
    except Exception as e:                       # a broken tool must not stop the agent
        log.exception("Tool %s failed", call["name"])
        output = f"Tool error: {type(e).__name__}: {e}"
    return str(output)[:4000], round(time.perf_counter() - t0, 2)


def tools_node(state: AgentState) -> AgentState:
    """Run ALL tool calls the agent asked for at the same time (parallel searches)."""
    calls = list(state["messages"][-1].tool_calls)
    steps = list(state.get("steps", []))
    for call in calls:
        progress(f"Searching {TOOL_LABELS.get(call['name'], call['name'])}: "
                 f"{call['args'].get('query') or call['args'].get('text', '')}")

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, min(len(calls), 4))) as pool:
        # copy_context: each thread sees this run's evidence list
        futures = [pool.submit(contextvars.copy_context().run, _run_tool, call) for call in calls]
        results = [f.result() for f in futures]
    wall = round(time.perf_counter() - t0, 2)    # real time this batch took

    new_messages = []
    for i, (call, (output, seconds)) in enumerate(zip(calls, results)):
        steps.append({"tool": call["name"], "args": call["args"], "result": output[:300],
                      "seconds": seconds, "wall": wall if i == 0 else 0})
        new_messages.append(ToolMessage(content=output, tool_call_id=call["id"]))
    return {"messages": state["messages"] + new_messages, "steps": steps}


def route(state: AgentState) -> str:
    """After the agent: run the tools it asked for (up to RESEARCH_MAX_ROUNDS search rounds)."""
    last = state["messages"][-1]
    wants_tools = isinstance(last, AIMessage) and bool(getattr(last, "tool_calls", None))
    return "tools" if wants_tools and state.get("rounds", 0) <= config.RESEARCH_MAX_ROUNDS else END


def route_after_tools(state: AgentState) -> str:
    """After searching: stop once the round limit is reached (skips the agent's final 'DONE' call)."""
    return "agent" if state.get("rounds", 0) < config.RESEARCH_MAX_ROUNDS else END

# build the agent's state graph once, then reuse it for all claims (faster than re-building each time).
def build_research_graph():
    g = StateGraph(AgentState)
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", route, ["tools", END])
    g.add_conditional_edges("tools", route_after_tools, ["agent", END])
    return g.compile()


_GRAPH = None


# ---- NEW (#6 experiment): research without the AI planning step ----
_RECENT_WORDS = re.compile(
    r"\b(today|tonight|yesterday|this (morning|week|month)|last (night|week)|right now|just now|"
    r"recently|breaking|latest|currently)\b", re.I)
_MONTHS = ("january february march april may june july august september october november december").split()


def _looks_recent(claim: str) -> bool:
    """Code decides 'recent' (the AI did this before): time words, or this month / this year named."""
    from datetime import date
    text = claim.lower()
    today = date.today()
    return bool(_RECENT_WORDS.search(text)) or str(today.year) in text or _MONTHS[today.month - 1] in text


def _research_direct(claim_en: str, search_query: str) -> dict:
    """Search straight away: the translator's search text + the claim itself, in parallel."""
    recent = _looks_recent(claim_en)
    queries = list(dict.fromkeys(q.strip() for q in (search_query, claim_en) if q and q.strip()))
    calls = [{"name": "search_trusted_web", "args": {"query": q, "recent": recent}, "id": f"direct-{i}"}
             for i, q in enumerate(queries)]
    for call in calls:
        progress(f"Searching trusted websites: {call['args']['query']}")
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, len(calls))) as pool:
        futures = [pool.submit(contextvars.copy_context().run, _run_tool, call) for call in calls]
        results = [f.result() for f in futures]
    wall = round(time.perf_counter() - t0, 2)
    steps = [{"tool": c["name"], "args": c["args"], "result": out[:300], "seconds": sec,
              "wall": wall if i == 0 else 0} for i, (c, (out, sec)) in enumerate(zip(calls, results))]
    return {"evidence": _evidence.get(), "steps": steps,
            "notes": f"direct search ({len(calls)} queries, recent={recent})", "error": ""}
# ---- end of NEW ----

# ===============================================================
# run the agent for one claim
# ===============================================================
def research(claim_en: str, original_text: str = "", search_query: str = "") -> dict:
    """Run the agent for one claim. Never raises - errors are returned in 'error'."""
    global _GRAPH
    token = _evidence.set([])                    # fresh evidence list for this run
    claim_token = _claim.set(claim_en)           # lets the relevance filter use the claim's names
    if getattr(config, "RESEARCH_PLANNER", "agent") == "direct":     # NEW (#6 experiment)
        try:
            return _research_direct(claim_en, search_query)
        except Exception as e:
            log.exception("Direct research failed")
            return {"evidence": _evidence.get(), "steps": [], "notes": "", "error": f"{type(e).__name__}: {e}"}
        finally:
            _evidence.reset(token)
            _claim.reset(claim_token)
    _GRAPH = _GRAPH or build_research_graph()
    task = f"CLAIM (English): {claim_en}"
    if original_text and original_text.strip() != claim_en.strip():
        task += f"\n\nORIGINAL MESSAGE:\n{original_text}"
    try:
        out = _GRAPH.invoke({"messages": [SystemMessage(prompts.RESEARCH_AGENT), HumanMessage(task)],
                             "rounds": 0, "steps": []},
                            {"recursion_limit": 2 * config.RESEARCH_MAX_ROUNDS + 4})
        last = out["messages"][-1]
        notes = last.content if isinstance(last, AIMessage) and isinstance(last.content, str) else ""
        return {"evidence": _evidence.get(), "steps": out.get("steps", []), "notes": notes, "error": ""}
    except Exception as e:
        log.exception("Research agent failed")
        return {"evidence": _evidence.get(), "steps": [], "notes": "", "error": f"{type(e).__name__}: {e}"}
    finally:
        _evidence.reset(token)
        _claim.reset(claim_token)


# ==============================================================
# quick test
# ==============================================================
if __name__ == "__main__":
    import sys

    args = [a for a in sys.argv[1:] if a != "--direct"]
    if "--direct" in sys.argv:                   # NEW (#6): python -m factcheck.research_agent --direct "claim"
        config.RESEARCH_PLANNER = "direct"
    claim = " ".join(args) or "Garlic protects you from covid"
    print(f"Claim: {claim}\nPlanner: {getattr(config, 'RESEARCH_PLANNER', 'agent')}\n"
          f"Trusted sites: {', '.join(config.TRUSTED_SITES)}\n")
    t0 = time.perf_counter()
    result = research(claim)
    total = time.perf_counter() - t0
    if result["error"]:
        print("ERROR:", result["error"])
    searching = sum(s.get("wall", 0) for s in result["steps"])      # real time (parallel batches)
    per_search = sum(s.get("seconds", 0) for s in result["steps"])  # if they had run one by one
    print(f"Agent steps ({len(result['steps'])} tool calls):")
    for i, s in enumerate(result["steps"], 1):
        print(f"  {i}. {s['tool']}({s['args']})  [{s.get('seconds', 0):.1f} s]\n     -> {s['result'][:150]}")
    print(f"\nEvidence collected ({len(result['evidence'])}):")
    for e in result["evidence"]:
        rating = f" rated '{e['rating']}'" if e.get("rating") else ""
        print(f"  [{e['id']}] {e['type']:16s} {e['publisher']}{rating}: {e['title'][:80]}\n        {e['url']}")
    print(f"\nAgent's final note: {result['notes'][:300]}")
    print(f"\n⏱ total {total:.1f} s = searching {searching:.1f} s + AI thinking {total - searching:.1f} s"
          f"   (one-by-one would have been {per_search:.1f} s of searching)")