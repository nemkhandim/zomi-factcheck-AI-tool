"""Shared test setup for Zomi Fact-check.

`pipeline` fixture: the REAL LangGraph pipeline (graph.py) with every external service
replaced by a controllable fake - no AI calls, no web, no API credits - and all data
files redirected to a temporary folder (real knowledge base and queue are never touched).

Run:  python -m pytest                    (fast tests only)
      RUN_LIVE=1 python -m pytest -m live (real APIs - costs credits)
"""
from types import SimpleNamespace

import pytest
from langgraph.checkpoint.memory import MemorySaver

from factcheck import config as settings
from factcheck import graph
from factcheck.retrieval import FactCheck
from factcheck.translate import InboundTranslation


def pytest_configure(config):
    config.addinivalue_line("markers", "live: calls real APIs (costs credits); run with RUN_LIVE=1")

# =====================================================
# helpers used by the tests
# ====================================================
def make_fc(**changes) -> FactCheck:
    """A saved fact-check for the fake knowledge-base search."""
    fields = dict(id="TL-0001", claim_en="Drinking hot water cures covid.", verdict="FALSE",
                  explanation="No evidence.", claim_zomi="", explanation_zomi="",
                  sources=["https://apnews.com/article/archive-fact-checking-8736262219"],
                  date_checked="2026-11-10", verified_by="reviewer", publisher="Zomi Fact-check reviewers",
                  example=False)
    fields.update(changes)
    return FactCheck(**fields)


def online_candidate(**changes) -> dict:
    """A Google Fact Check result, in the shape graph.online_check works with."""
    c = dict(id="G-1", origin="online", claim_en="Garlic can prevent coronavirus", verdict="False",
             explanation="", publisher="BBC", sources=["https://www.bbc.co.uk/news/world-51735367"],
             date_checked="2020-03-08", example=False, score=1.0)
    c.update(changes)
    return c


def steps(state) -> list[str]:
    """Names of the pipeline steps that actually ran (from the timing records)."""
    return [t["step"] for t in state.get("timings") or []]


# ===========================================================
# fakes that replace real services in the pipeline fixture
# ============================================================
class FakeStore:
    """Stands in for the vector store (level 1)."""
    threshold = 0.75

    def __init__(self):
        self.hits = []          # list of (FactCheck, score)
        self.fail = None        # an exception to raise, to test failures

    def search(self, *args, **kwargs):
        if self.fail:
            raise self.fail
        return self.hits


class FakeRunnable:
    def __init__(self, answer):
        self._answer = answer

    def invoke(self, messages):
        return self._answer(messages)


class Pipeline:
    """The real graph with fake services. Change the attributes before calling run()."""

    def __init__(self, monkeypatch):
        # what the fake translator returns
        self.translation = dict(detected_language="Zomi", english="Drinking hot water cures covid.",
                                confidence=1.0, claim="Drinking hot water cures covid.",
                                check_worthy=True, search_query="hot water cures covid")
        self.translate_error = None
        self.store = FakeStore()                     # level 1
        self.google = []                             # level 2: candidate dicts
        self.same_claim = True                       # does the AI say a candidate is the SAME claim?
        self.evidence = []                           # level 3: what research finds
        self.gate, self.verdict, self.summary = "weak", "", ""
        self.understanding = ("new_claim", "")       # (intent, standalone) when there is history
        self.followup_answer = "The source is AP News."
        self.research_called = False

        for name, fake in [("translate_to_english", self._translate), ("get_store", lambda *a, **k: self.store),
                           ("search_online", lambda q: self.google), ("as_candidates", lambda r: list(r)),
                           ("_compare", self._compare), ("research", self._research), ("verify", self._verify),
                           ("get_structured_llm", self._structured), ("get_llm", self._llm)]:
            monkeypatch.setattr(graph, name, fake)
        monkeypatch.setattr(graph.time, "sleep", lambda s: None)      # no 2 s wait on retries
        self.graph = graph.build_graph(MemorySaver())

    def run(self, text, thread="t1", language="English"):
        return self.graph.invoke({"input_text": text, "attachments": [], "user_id": "",
                                  "reply_language": language},
                                 {"configurable": {"thread_id": thread}})

    # fakes
    def _translate(self, text):
        if self.translate_error:
            raise self.translate_error
        t = self.translation
        return InboundTranslation(detected_language=t["detected_language"], word_by_word=[], literal=text,
                                  english=t["english"], uncertain_terms=[], confidence=t["confidence"],
                                  claim=t["claim"], check_worthy=t["check_worthy"],
                                  search_query=t["search_query"])

    def _compare(self, claim, candidates):
        usable = [c for c in candidates if not c.get("example")]
        if usable and self.same_claim:
            return usable[0], "Same claim (test)."
        return None, "No similar fact-checks (test)."

    def _research(self, claim, original_text=""):
        self.research_called = True
        return {"evidence": self.evidence, "steps": [], "notes": "", "error": ""}

    def _verify(self, claim, evidence, confidence):
        return SimpleNamespace(decision=self.gate, summary=self.summary, verdict=self.verdict,
                               checks=[("Enough independent sources", self.gate == "strong", "test")])

    def _structured(self, schema, task="chat"):
        def answer(messages):
            if schema.__name__ == "Understanding":
                intent, standalone = self.understanding
                return schema(intent=intent, standalone=standalone or self.translation["english"])
            if schema.__name__ == "ClaimExtraction":
                return schema(claim=self.translation["claim"] or self.translation["english"],
                              check_worthy=self.translation["check_worthy"], search_query="test query")
            raise AssertionError(f"Unexpected AI call in a test: {schema.__name__}")
        return FakeRunnable(answer)

    def _llm(self, task="chat"):
        return FakeRunnable(lambda messages: SimpleNamespace(content=self.followup_answer))


# fixtures
@pytest.fixture
def isolated_data(tmp_path, monkeypatch):
    """Point every data file at a temporary folder."""
    monkeypatch.setattr(settings, "FACTCHECKS_PATH", tmp_path / "checked_facts.jsonl")
    monkeypatch.setattr(settings, "REVIEW_DB_PATH", tmp_path / "review_queue.db")
    monkeypatch.setattr(settings, "MEMORY_DB_PATH", tmp_path / "memory.db")
    monkeypatch.setattr(settings, "TRANSLATION_CACHE_PATH", tmp_path / "translation_cache.json")
    return tmp_path


@pytest.fixture
def pipeline(isolated_data, monkeypatch):
    return Pipeline(monkeypatch)
