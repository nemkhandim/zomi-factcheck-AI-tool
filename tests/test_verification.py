"""Rule tests for the quality gate in factcheck/verification.py (no AI, no internet).

The AI steps (_judge, summarize) are replaced by fixed answers, so only OUR rules are tested.
"""
from factcheck import verification as V

CLAIM = "The world's population is 4 billion."


def _evidence(*publishers):
    return [{"id": f"E{i}", "type": "web", "publisher": p, "title": "t", "snippet": "s"}
            for i, p in enumerate(publishers, 1)]


def _judge_all(stance):
    """Fake AI judgement: every evidence item is about this claim, with the same stance."""
    def judge(claim, evidence):
        items = [V.ItemJudgement(id=e["id"], stance=stance, same_event=True, reason="test") for e in evidence]
        return V.Judgement(items=items, time_sensitive=False, sources_disagree=False)
    return judge


def test_false_answer_saying_sources_do_not_support_is_kept(monkeypatch):
    """Bug 2: a correct FALSE summary says 'does not support' - that must NOT block the verdict."""
    monkeypatch.setattr(V, "_judge", _judge_all("CONTRADICT"))
    monkeypatch.setattr(V, "summarize", lambda c, r: "UN data does not support a figure of 4 billion; "
                                                       "it reports about 8 billion people.")
    v = V.verify(CLAIM, _evidence("un.org", "worldbank.org"), translation_confidence=1.0)
    assert v.decision == "strong" and v.verdict == "FALSE"


def test_true_answer_whose_summary_hedges_is_still_blocked(monkeypatch):
    """AI-0005 protection stays: a TRUE answer whose summary says 'not explicitly stated' goes to review."""
    monkeypatch.setattr(V, "_judge", _judge_all("SUPPORT"))
    monkeypatch.setattr(V, "summarize", lambda c, r: "The sources do not explicitly state this.")
    v = V.verify(CLAIM, _evidence("un.org", "worldbank.org"), translation_confidence=1.0)
    assert v.decision == "weak" and v.verdict == ""


def test_one_organisation_on_two_websites_counts_once(monkeypatch):
    """un.org + population.un.org are both the UN: 1 publisher, not 2 -> no automatic verdict."""
    monkeypatch.setattr(V, "_judge", _judge_all("CONTRADICT"))
    monkeypatch.setattr(V, "summarize", lambda c, r: "The UN reports about 8 billion people.")
    v = V.verify(CLAIM, _evidence("un.org", "population.un.org"), translation_confidence=1.0)
    assert v.decision == "weak"
    assert "1 publisher" in next(d for rule, ok, d in v.checks if rule.startswith("Enough independent"))