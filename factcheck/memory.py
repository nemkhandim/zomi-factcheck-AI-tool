"""Long-term memory - remembered per user ACROSS visits (SQLite: data/memory.db).

Remembered (only if the user gives a nickname):
  * profile:        reply language, first and last visit
  * claim history:  claims asked, how they were answered, review-queue id
    -> "You asked about this before" and reviewer verdicts on earlier questions

NOT remembered (privacy by design - important in a conflict setting):
  * no real names, locations, phone numbers or other personal details
  * anonymous users (no nickname): nothing is stored
  * "Forget me" deletes everything about a nickname

(Short-term memory - the current chat - lives in the LangGraph state; see graph.py.)
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from difflib import SequenceMatcher

from . import config

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users (
        user_id        TEXT PRIMARY KEY,
        reply_language TEXT NOT NULL DEFAULT 'Zomi',
        first_seen     TEXT,
        last_seen      TEXT)""",
    """CREATE TABLE IF NOT EXISTS claim_history (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id     TEXT NOT NULL,
        created_at  TEXT NOT NULL,
        claim       TEXT,
        outcome     TEXT,       -- verified | evidence | not_verified
        verdict     TEXT,       -- known verdict at the time (if verified)
        queue_id    INTEGER,    -- review-queue id (if sent to reviewers)
        notified    INTEGER NOT NULL DEFAULT 0)""",
]
SIMILAR = 0.8      # how similar (0-1) a claim must be to count as "asked before"


@contextmanager
def _db():
    config.MEMORY_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.MEMORY_DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        for s in SCHEMA:
            con.execute(s)
        yield con
        con.commit()
    finally:
        con.close()


def _now():
    return datetime.now().isoformat(timespec="seconds")


# =================================================
# profile of each user (nickname) - reply language, first/last visit
# =================================================
def get_profile(user_id: str) -> dict:
    """Load (or create) a profile and update last_seen."""
    with _db() as con:
        row = con.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            con.execute("INSERT INTO users (user_id, first_seen, last_seen) VALUES (?,?,?)", (user_id, _now(), _now()))
            row = con.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        else:
            con.execute("UPDATE users SET last_seen=? WHERE user_id=?", (_now(), user_id))
        return dict(row)


def set_reply_language(user_id: str, language: str):
    with _db() as con:
        con.execute("UPDATE users SET reply_language=? WHERE user_id=?", (language, user_id))


# =================================================
# claim history - what the user asked, how it was answered, reviewer verdicts
# =================================================
def log_claim(user_id: str, claim: str, outcome: str, verdict: str = "", queue_id=None):
    if not user_id or not claim:
        return                                   # anonymous: nothing stored
    with _db() as con:
        con.execute("INSERT INTO claim_history (user_id, created_at, claim, outcome, verdict, queue_id) "
                    "VALUES (?,?,?,?,?,?)", (user_id, _now(), claim, outcome, verdict, queue_id))


def past_claims(user_id: str, limit: int = 20) -> list[dict]:
    with _db() as con:
        return [dict(r) for r in con.execute(
            "SELECT * FROM claim_history WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))]


def find_asked_before(user_id: str, claim: str):
    """The most recent earlier claim by this user that is (almost) the same text, else None."""
    if not user_id or not claim:
        return None
    a = claim.lower().strip()
    for row in past_claims(user_id, limit=100):
        if row["claim"] and SequenceMatcher(None, a, row["claim"].lower().strip()).ratio() >= SIMILAR:
            return row
    return None

# =================================================
# reviewer updates sent to the user since they last checked (notified=0)
# =================================================
def new_reviewer_updates(user_id: str) -> list[dict]:
    """Earlier claims of this user that reviewers have resolved since we last told them."""
    from . import review_queue

    with _db() as con:
        rows = con.execute("SELECT * FROM claim_history WHERE user_id=? AND queue_id IS NOT NULL AND notified=0",
                           (user_id,)).fetchall()
    updates = []
    for r in rows:
        item = review_queue.get(r["queue_id"])
        if item and item["status"] == "resolved":
            updates.append({**dict(r), "review": item})
    return updates


def mark_notified(history_ids: list[int]):
    if history_ids:
        with _db() as con:
            con.executemany("UPDATE claim_history SET notified=1 WHERE id=?", [(i,) for i in history_ids])

# ================================================
# "Forget me" - delete everything about a user
# ================================================
def forget_user(user_id: str):
    """Delete everything remembered about this nickname."""
    with _db() as con:
        con.execute("DELETE FROM claim_history WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM users WHERE user_id=?", (user_id,))


# ===============================================
# quick test (temporary databases)
# ============================================= 
if __name__ == "__main__":
    import tempfile
    from pathlib import Path

    from . import review_queue

    tmp = Path(tempfile.mkdtemp())
    config.MEMORY_DB_PATH, config.REVIEW_DB_PATH = tmp / "memory.db", tmp / "queue.db"

    print("Profile:", get_profile("nem")["reply_language"])
    set_reply_language("nem", "English")
    print("Language now:", get_profile("nem")["reply_language"])

    qid = review_queue.add({"claim": "The market in Kalay is closed.", "reason": "test"})
    log_claim("nem", "The market in Kalay is closed.", "not_verified", queue_id=qid)
    print("Asked before?", bool(find_asked_before("nem", "the market in Kalay is closed")))
    print("Updates before review:", len(new_reviewer_updates("nem")))
    review_queue.resolve(qid, "FALSE", "Test.", [], add_to_knowledge_base=False)
    ups = new_reviewer_updates("nem")
    print("Updates after review:", [(u["claim"], u["review"]["verdict"]) for u in ups])
    mark_notified([u["id"] for u in ups])
    print("Updates after notifying:", len(new_reviewer_updates("nem")))
    log_claim("", "anonymous claim", "evidence")
    print("Anonymous stored?", bool(past_claims("")))
    forget_user("nem")
    print("After 'Forget me':", past_claims("nem"))