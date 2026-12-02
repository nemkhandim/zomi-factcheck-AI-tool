"""Human review queue (SQLite: data/review_queue.db).

Claims the bot could not verify land here with everything a reviewer needs.
The reviewer's verdict can be added to the knowledge base (checked_facts.jsonl),
so the next person asking the same claim gets an instant verified answer.

    add(item)                 -> new queue id
    get(id) / list_items(status) / count_pending()
    resolve(id, verdict, explanation, sources, explanation_zomi, add_to_knowledge_base)
    dismiss(id)
"""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from . import config
from .logs import get_logger

log = get_logger("review_queue")

SCHEMA = """
CREATE TABLE IF NOT EXISTS queue (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at             TEXT NOT NULL,
    status                 TEXT NOT NULL DEFAULT 'pending',   -- pending | resolved | dismissed
    original_text          TEXT,      -- what the user sent (incl. text read from attachments)
    detected_language      TEXT,
    english                TEXT,
    claim                  TEXT,
    translation_confidence REAL,
    reason                 TEXT,      -- why it is in the queue
    data                   TEXT,      -- JSON: evidence, checks, agent steps, attachments, summary, ...
    verdict                TEXT,
    explanation            TEXT,
    explanation_zomi       TEXT,
    sources                TEXT,      -- JSON list
    kb_id                  TEXT,      -- id in checked_facts.jsonl if added to the knowledge base
    reviewed_at            TEXT
)"""
JSON_FIELDS = ("data", "sources")


@contextmanager
def _db():
    """Open the database, commit on success, always close."""
    config.REVIEW_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.REVIEW_DB_PATH)
    con.row_factory = sqlite3.Row          # rows behave like dicts
    try:
        con.execute(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _row(r):
    if r is None:
        return None
    d = dict(r)
    for k in JSON_FIELDS:
        d[k] = json.loads(d[k]) if d.get(k) else ({} if k == "data" else [])
    return d


# ================================
# write the queue
# ===============================
def add(item: dict) -> int:
    """item: original_text, detected_language, english, claim, translation_confidence, reason,
    plus anything else (evidence, checks, steps, attachments, summary) -> stored in 'data'."""
    main = ("original_text", "detected_language", "english", "claim", "translation_confidence", "reason")
    extra = {k: v for k, v in item.items() if k not in main}
    with _db() as con:
        cur = con.execute(
            "INSERT INTO queue (created_at, original_text, detected_language, english, claim, "
            "translation_confidence, reason, data) VALUES (?,?,?,?,?,?,?,?)",
            (_now(), *(item.get(k) for k in main), json.dumps(extra, ensure_ascii=False, default=str)))
        log.info("Queued claim #%d: %s", cur.lastrowid, (item.get("claim") or "")[:80])
        return cur.lastrowid


def resolve(item_id: int, verdict: str, explanation: str, sources: list[str],
            explanation_zomi: str = "", add_to_knowledge_base: bool = True):
    """Save the reviewer's verdict. If the claim was already saved by the AI, UPDATE that entry
    (now verified by a reviewer); otherwise add a new one. Returns the knowledge-base id or None."""
    item = get(item_id)
    if not item:
        raise ValueError(f"Queue item {item_id} not found")
    kb_id = None
    if add_to_knowledge_base:
        from .retrieval import add_factcheck, update_factcheck
        # NEW (Bug 3): Zomi messages with some English words are detected as "mixed" - save those too
        zomi = item["original_text"] if (item.get("detected_language") or "").lower().startswith(("zomi", "mixed")) else ""
        auto_id = (item.get("data") or {}).get("kb_id_auto")
        if auto_id and update_factcheck(auto_id, verdict=verdict, explanation=explanation,
                                        explanation_zomi=explanation_zomi, sources=sources,
                                        verified_by="reviewer", publisher="Zomi Fact-check reviewers"):
            kb_id = auto_id
        else:
            kb_id = add_factcheck(claim_en=item["claim"] or item["english"], claim_zomi=zomi, verdict=verdict,
                                  explanation=explanation, explanation_zomi=explanation_zomi, sources=sources)
    with _db() as con:
        con.execute("UPDATE queue SET status='resolved', verdict=?, explanation=?, explanation_zomi=?, "
                    "sources=?, kb_id=?, reviewed_at=? WHERE id=?",
                    (verdict, explanation, explanation_zomi, json.dumps(sources, ensure_ascii=False),
                     kb_id, _now(), item_id))
    log.info("Resolved #%d as %s (knowledge base id: %s)", item_id, verdict, kb_id)
    return kb_id


def dismiss(item_id: int):
    """Close without a verdict (spam, duplicate, not a claim)."""
    with _db() as con:
        con.execute("UPDATE queue SET status='dismissed', reviewed_at=? WHERE id=?", (_now(), item_id))


# ================================
# read the queue
# ================================
def get(item_id: int):
    with _db() as con:
        return _row(con.execute("SELECT * FROM queue WHERE id=?", (item_id,)).fetchone())


def list_items(status: str = "pending") -> list[dict]:
    with _db() as con:
        return [_row(r) for r in con.execute("SELECT * FROM queue WHERE status=? ORDER BY id DESC", (status,))]


def count_pending() -> int:
    with _db() as con:
        return con.execute("SELECT COUNT(*) FROM queue WHERE status='pending'").fetchone()[0]


# ======================================
# quick test (uses a temporary database)
# ======================================
if __name__ == "__main__":
    import tempfile
    from pathlib import Path

    config.REVIEW_DB_PATH = Path(tempfile.mkdtemp()) / "test_queue.db"   # don't touch the real queue
    qid = add({"original_text": "(Zomi text)", "detected_language": "Zomi", "english": "The market is closed.",
               "claim": "The market in Kalay is closed.", "translation_confidence": 0.8,
               "reason": "New claim - not in the knowledge base.",
               "evidence": [{"id": "E1", "publisher": "bbc.com", "title": "example"}]})
    print("Added item", qid, "| pending:", count_pending())
    item = get(qid)
    print("Stored claim:", item["claim"], "| evidence kept:", len(item["data"]["evidence"]))
    resolve(qid, "FALSE", "Test explanation.", ["https://example.org"], add_to_knowledge_base=False)
    print("After resolve -> status:", get(qid)["status"], "| pending:", count_pending())
    print(f"(test database: {config.REVIEW_DB_PATH})")