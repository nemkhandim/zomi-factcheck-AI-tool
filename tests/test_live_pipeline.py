"""LIVE end-to-end tests: real models, real Google Fact Check, real web search.

Skipped unless you ask for them - they cost API credits and take ~1-2 minutes:

    RUN_LIVE=1 python -m pytest -m live -v

Your real knowledge base is COPIED to a temporary folder first, so nothing these
tests save or queue ends up in your real data.
"""
import os
import shutil
import uuid

import pytest
from langgraph.checkpoint.memory import MemorySaver

from factcheck import config as settings
from factcheck import graph, retrieval

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(os.getenv("RUN_LIVE") != "1", reason="set RUN_LIVE=1 to call real APIs")]

# (message, outcomes that count as correct)
CASES = [
    ("Drinking hot water cures COVID.", {"verified_local", "verified_online"}),
    ("49 vei na ASEAN summit ah Min Aung Hlaing kah khuan ngah lo", {"verified_local", "verified_online", "ai_verified"}),
    ("Eating garlic protects you from covid", {"verified_local", "verified_online"}),
    ("Hello, how are you?", {"chitchat", "not_claim"}),
    ("PDF Zoland ten ZRA te Saizang khua gei ah gate ah buluh uh a ZRA te minih si ci hi",
     {"not_verified", "evidence"}),
]


@pytest.fixture(scope="module")
def live_graph(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("live")
    with pytest.MonkeyPatch.context() as mp:
        kb = tmp / "checked_facts.jsonl"
        shutil.copy(settings.FACTCHECKS_PATH, kb)                 # a copy - real file untouched
        mp.setattr(settings, "FACTCHECKS_PATH", kb)
        mp.setattr(settings, "VECTORDB_DIR", tmp / "vectordb")
        mp.setattr(settings, "REVIEW_DB_PATH", tmp / "review_queue.db")
        mp.setattr(settings, "MEMORY_DB_PATH", tmp / "memory.db")
        retrieval.get_store.cache_clear()                         # build the index from the copy
        yield graph.build_graph(MemorySaver())
        retrieval.get_store.cache_clear()


@pytest.mark.parametrize("message, expected", CASES)
def test_live_outcome(live_graph, message, expected):
    s = live_graph.invoke({"input_text": message, "attachments": [], "user_id": "", "reply_language": "English"},
                          {"configurable": {"thread_id": uuid.uuid4().hex}})
    total = sum(t["seconds"] for t in s.get("timings") or [])
    print(f"\n{message[:60]!r} -> {s['outcome']} in {total:.1f} s | {s.get('reason')}")

    assert s["outcome"] in expected, f"got {s['outcome']}: {s.get('reason')} | errors: {s.get('errors')}"
    assert s.get("reply")
    assert not s.get("degraded"), s.get("errors")
