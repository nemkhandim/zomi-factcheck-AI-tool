"""Integration tests: the whole LangGraph pipeline, end to end, with fake AI and fake websites.

Each test sets up one situation (what the translator, our fact-checks, Google and the
research agent "find") and checks the OUTCOME, which steps ran, what was saved and
what was queued. Free and fast - run after every change:

    python -m pytest
"""
from conftest import make_fc, online_candidate, steps
from factcheck import config

# ================================================================ 
# the three source levels
# ===============================================================
def test_known_claim_is_answered_from_our_fact_checks(pipeline):
    """Level 1 match -> instant answer; Google and web research are skipped."""
    pipeline.store.hits = [(make_fc(), 0.97)]                 # near-exact match
    s = pipeline.run("Tuisa dawn leng Covid dam ci hi")

    assert s["outcome"] == "verified_local"
    assert s["matched"]["id"] == "TL-0001"
    assert "online_check" not in steps(s) and "research" not in steps(s)
    assert s["reply"].startswith(f"**{config.VERDICT_LINE['English']['FALSE']}**")   # verdict line from code, on top
    assert not s.get("queue_id")                              # nothing for reviewers


def test_google_fact_check_match_is_answered_and_saved(pipeline, isolated_data):
    """Level 2 match -> publisher named, research skipped, saved to our knowledge base."""
    pipeline.translation.update(english="Garlic can prevent coronavirus",
                                claim="Garlic can prevent coronavirus")
    pipeline.google = [online_candidate()]
    s = pipeline.run("Eating garlic protects you from covid")

    assert s["outcome"] == "verified_online"
    assert "research" not in steps(s)
    assert "BBC" in s["reply"]
    assert (s.get("saved_kb_id") or "").startswith("OF-")
    assert "Garlic can prevent coronavirus" in (isolated_data / "checked_facts.jsonl").read_text("utf-8")


def test_strong_evidence_gives_ai_verdict_and_is_saved(pipeline):
    """Level 3: trusted sources clearly agree -> TRUE, saved for next time, not queued."""
    pipeline.translation.update(english="Min Aung Hlaing was not allowed to attend the 49th ASEAN summit.",
                                claim="Min Aung Hlaing was not allowed to attend the 49th ASEAN summit.")
    pipeline.evidence = [{"type": "web", "title": "Coup President Barred From 49th ASEAN Summit",
                          "url": "https://www.irrawaddy.com/news/x.html", "publisher": "irrawaddy.com",
                          "snippet": "...", "date": "2026-11-11"}]
    pipeline.gate, pipeline.verdict = "strong", "TRUE"
    pipeline.summary = "The Irrawaddy reports the ban."
    s = pipeline.run("49 vei na ASEAN summit ah Min Aung Hlaing kah khuan ngah lo")

    assert s["outcome"] == "ai_verified"
    assert pipeline.research_called
    assert s["reply"].startswith(f"**{config.VERDICT_LINE['English']['TRUE']}**")    # verdict line from code, on top
    assert (s.get("saved_kb_id") or "").startswith("AI-")
    assert not s.get("queue_id")


# ================================================================ 
# safety: no verdict without evidence
# ===============================================================
def test_weak_evidence_goes_to_reviewers_without_a_verdict(pipeline):
    pipeline.gate = "weak"
    s = pipeline.run("PDF Zoland ten ZRA te Saizang khua gei ah ...")

    assert s["outcome"] == "not_verified"
    assert s.get("queue_id")                                  # sent to reviewers
    assert not s.get("saved_kb_id")                           # nothing saved as "verified"
    assert "TRUE" not in s["reply_en"] and "FALSE" not in s["reply_en"]


def test_low_translation_confidence_never_gives_a_verdict(pipeline):
    """Even a perfect knowledge-base match is not used if we are unsure what the user said."""
    pipeline.translation["confidence"] = 0.3
    pipeline.store.hits = [(make_fc(), 0.97)]
    s = pipeline.run("some unclear Zomi text")

    assert s["outcome"] == "not_verified"
    assert s.get("queue_id")


def test_example_data_never_becomes_a_match(pipeline):
    pipeline.store.hits = [(make_fc(id="EX-001", example=True), 0.99)]
    s = pipeline.run("Drinking hot salt water every hour cures a virus infection.")

    assert s["outcome"] != "verified_local"
    assert not (s.get("matched") or {}).get("example")


# ================================================================ 
# error handling
# ===============================================================
def test_translation_failure_is_degraded_and_queued(pipeline):
    """Translation is CRITICAL: if it fails, no automatic verdict is possible."""
    pipeline.translate_error = RuntimeError("model returned garbage")
    pipeline.store.hits = [(make_fc(), 0.97)]                 # even with a match available
    s = pipeline.run("Tuisa dawn leng Covid dam ci hi")

    assert s["outcome"] == "degraded"
    assert s.get("queue_id")
    assert s.get("errors")


def test_local_check_failure_continues_with_other_sources(pipeline):
    """Needs the `critical=False` edit on local_check: a failed level 1 must not stop the check."""
    pipeline.store.fail = ConnectionError("network down")
    s = pipeline.run("Tuisa dawn leng Covid dam ci hi")

    assert s["outcome"] != "degraded"
    assert "online_check" in steps(s) and "research" in steps(s)
    assert s.get("errors")                                    # still recorded for reviewers


def test_error_messages_are_plain_language(pipeline):
    """Needs the friendly-error edit (_friendly / STEP_NAMES in graph.py)."""
    pipeline.translate_error = RuntimeError("model returned garbage")
    s = pipeline.run("Tuisa dawn leng Covid dam ci hi")

    text = " ".join(s.get("errors") or [])
    assert "Translation" in text
    assert "RuntimeError" not in text and "translate_in" not in text


# =================================
# conversation and memory
# =================================
def test_not_a_claim_is_not_checked(pipeline):
    pipeline.translation.update(english="Hello, how are you?", claim="", check_worthy=False)
    s = pipeline.run("Hello, how are you?")

    assert s["outcome"] in ("not_claim", "chitchat")
    assert "local_check" not in steps(s)
    assert not s.get("queue_id")


def test_follow_up_uses_short_term_memory(pipeline):
    pipeline.store.hits = [(make_fc(), 0.97)]
    first = pipeline.run("Tuisa dawn leng Covid dam ci hi", thread="chat-1")
    assert first["outcome"] == "verified_local"

    pipeline.translation.update(english="What is the source?", claim="", check_worthy=False)
    pipeline.understanding = ("followup", "What is the source of the hot water claim?")
    second = pipeline.run("What is the source?", thread="chat-1")

    assert second["outcome"] == "followup"
    assert "AP News" in second["reply"]
    assert len(second["history"]) >= 4                        # both turns remembered


def test_separate_chats_do_not_share_memory(pipeline):
    pipeline.store.hits = [(make_fc(), 0.97)]
    pipeline.run("Tuisa dawn leng Covid dam ci hi", thread="chat-A")
    other = pipeline.run("Tuisa dawn leng Covid dam ci hi", thread="chat-B")

    assert len(other["history"]) == 2                         # only its own turn

def test_translation_is_used_when_debug_mode_is_off(pipeline, monkeypatch):
    """Real users run with DEBUG_MODE=false - the translation must still reach the pipeline."""
    from factcheck import config
    monkeypatch.setattr(config, "DEBUG_MODE", False)
    pipeline.store.hits = [(make_fc(), 0.97)]
    s = pipeline.run("Tuisa dawn leng Covid dam ci hi")

    assert s["english"] == "Drinking hot water cures covid."
    assert s["outcome"] == "verified_local"

def test_new_ids_are_unique_and_lines_never_glue(isolated_data):
    """After a deletion (AI-0002 missing) and a file without a final newline."""
    import json
    from factcheck.retrieval import add_factcheck
    path = isolated_data / "checked_facts.jsonl"
    rec = lambda i: json.dumps({"id": i, "claim_en": "c", "verdict": "TRUE", "explanation": "e", "verified_by": "ai"})
    path.write_text(rec("AI-0001") + "\n" + rec("AI-0003"), encoding="utf-8")   # no final newline

    new_id = add_factcheck(claim_en="new", verdict="FALSE", explanation="x", sources=[], verified_by="ai")

    assert new_id == "AI-0004"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and all(json.loads(l)["id"] for l in lines)

    # ================================================================ evidence bar for automatic verdicts
def _support(ids):
    """A fake AI judgement: every listed evidence item SUPPORTS the claim and is about the same event."""
    from factcheck.verification import ItemJudgement, Judgement
    return Judgement(claim_reading="TRUE", items=[ItemJudgement(id=i, stance="SUPPORT", same_event=True, reason="test") for i in ids],    
                     time_sensitive=False, sources_disagree=False)


def _evidence(*publishers):
    return [{"id": f"E{n}", "type": "web", "publisher": p, "title": "t", "snippet": "s", "url": f"https://{p}/{n}"}
            for n, p in enumerate(publishers, 1)]


def test_one_source_is_not_enough_for_an_automatic_verdict(monkeypatch):
    from factcheck import verification
    ev = _evidence("apnews.com")
    monkeypatch.setattr(verification, "_judge", lambda c, e: _support([x["id"] for x in e]))
    monkeypatch.setattr(verification, "summarize", lambda c, r: "summary")
    v = verification.verify("claim", ev, 1.0)
    assert v.decision == "weak" and not v.verdict


def test_two_independent_sources_give_an_automatic_verdict(monkeypatch):
    from factcheck import verification
    ev = _evidence("apnews.com", "irrawaddy.com")
    monkeypatch.setattr(verification, "_judge", lambda c, e: _support([x["id"] for x in e]))
    monkeypatch.setattr(verification, "summarize", lambda c, r: "summary")
    v = verification.verify("claim", ev, 1.0)
    assert v.decision == "strong" and v.verdict == "TRUE"


def test_uncertain_translation_blocks_an_automatic_verdict(monkeypatch):
    from factcheck import verification
    ev = _evidence("apnews.com", "irrawaddy.com")
    monkeypatch.setattr(verification, "_judge", lambda c, e: _support([x["id"] for x in e]))
    monkeypatch.setattr(verification, "summarize", lambda c, r: "summary")
    v = verification.verify("claim", ev, 0.7)          # below 80%
    assert v.decision == "weak" and not v.verdict