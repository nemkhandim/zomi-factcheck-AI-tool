"""Language helper - RAG for the Zomi language itself.

Kept SEPARATE from the fact-check knowledge base on purpose: dictionary entries must
never be mistaken for fact-checks.

Data (in data/, written by us; rows/lines containing TODO are ignored):
    grammar.md             Zomi grammar notes from a native speaker (always included)
    glossary.csv           names, places, groups - always translated the same way (highest priority)
    dictionary.csv         general words
    translation_pairs.csv  real example sentences

For each message we retrieve only what is relevant:
    * glossary + dictionary entries for words/phrases that appear in the message
      (exact match on 1-3 word phrases + prefix match to catch Zomi word endings)
    * the most similar example sentences (character TF-IDF)
so the prompt stays small even with thousands of dictionary rows.
"""
import csv
import re
from functools import lru_cache

from . import config

from .logs import get_logger

log = get_logger("language")

# The columns each file must have (same as tools/check_language_data.py).
COLUMNS = {
    "glossary": ["zomi", "english", "note"],
    "dictionary": ["zomi", "english", "part_of_speech", "category"],
    "pairs": ["zomi", "english"],
}

MAX_ENTRIES = 60               # dictionary entries per prompt
MAX_PAIRS = 8                  # example sentences per prompt
ALWAYS_INCLUDE_GLOSSARY = 80   # a small glossary is simply included in full


# ==============================================================
# load the data files (grammar, glossary, dictionary, example sentences)
# ==============================================================
def _read(path, columns):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header = [h.strip() for h in (reader.fieldnames or [])]
        rows = list(reader)
    if header != columns:   # wrong header = every row shifted; warn loudly instead of failing silently
        log.warning("%s: header is %s but should be %s - columns may be shifted. "
                    "Fix the header, then run: python tools/check_language_data.py", path.name, header, columns)
    return [r for r in rows
            if (r.get("zomi") or "").strip() and (r.get("english") or "").strip()
            and "TODO" not in r["zomi"] and "TODO" not in r["english"]]


@lru_cache(maxsize=1)
def glossary():
    return _read(config.GLOSSARY_PATH, COLUMNS["glossary"])


@lru_cache(maxsize=1)
def dictionary():
    return _read(config.DICTIONARY_PATH, COLUMNS["dictionary"])


@lru_cache(maxsize=1)
def pairs():
    return _read(config.PAIRS_PATH, COLUMNS["pairs"])

@lru_cache(maxsize=1)
def grammar() -> str:
    """Zomi grammar notes written by a native speaker (lines containing TODO are skipped)."""
    path = config.GRAMMAR_PATH
    if not path.exists():
        return ""
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if "TODO" not in l]
    return "\n".join(lines).strip()


def reload():
    """Forget cached data after you edit the files (the app calls this)."""
    for f in (grammar, glossary, dictionary, pairs, _index, _pair_index):
        f.cache_clear()


# ==============================================================
# word lookup to find glossary/dictionary entries for words and short phrases in a text
# =============================================================
def norm(text: str) -> str:
    """lowercase, remove punctuation (keep letters, digits, apostrophes, hyphens)."""
    return re.sub(r"[^\w'\s-]", " ", text.lower()).strip()


@lru_cache(maxsize=2)
def _index(side: str) -> dict:
    """normalised headword -> entries. side='zomi' (Zomi->English) or 'english' (English->Zomi)."""
    idx = {}
    for source, rows in (("glossary", glossary()), ("dictionary", dictionary())):
        for r in rows:
            key = norm(r[side])
            if key:
                idx.setdefault(key, []).append({**r, "source": source})
    return idx


def lookup(text: str, side: str = "zomi", limit: int = MAX_ENTRIES) -> list[dict]:
    """Glossary/dictionary entries for the words and short phrases in `text`."""
    idx = _index(side)
    if not idx:
        return []
    words = norm(text).split()
    found, seen = [], set()

    def add(key):
        for e in idx.get(key, []):
            k = (e["zomi"], e["english"])
            if k not in seen:
                seen.add(k)
                found.append(e)

    # 1) exact matches: 3-word, 2-word, then single-word phrases
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            add(" ".join(words[i:i + n]))

    # 2) prefix matches for Zomi words with endings (a headword + a short suffix)
    if side == "zomi":
        heads = [k for k in idx if " " not in k and len(k) >= 3]
        for w in set(words):
            if len(w) >= 4 and w not in idx:
                for h in heads:
                    if w.startswith(h) and len(w) - len(h) <= 4:
                        add(h)

    found.sort(key=lambda e: e["source"] != "glossary")   # glossary first
    return found[:limit]


# =============================================================
# similar example sentences
# =============================================================
@lru_cache(maxsize=2)
def _pair_index(side: str):
    rows = pairs()
    if len(rows) <= MAX_PAIRS:            # few examples: just use them all
        return rows, None, None
    from sklearn.feature_extraction.text import TfidfVectorizer

    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
    return rows, vec, vec.fit_transform([r[side] for r in rows])


def similar_pairs(text: str, side: str = "zomi", k: int = MAX_PAIRS) -> list[dict]:
    rows, vec, matrix = _pair_index(side)
    if vec is None:
        return rows
    from sklearn.metrics.pairwise import cosine_similarity

    scores = cosine_similarity(vec.transform([text]), matrix)[0]
    return [rows[i] for i in scores.argsort()[::-1][:k]]


# =================================================================
# prompt section that is added to the translation prompt for THIS text (grammar, glossary, dictionary, examples)
# ===============================================================
def context_block(text: str, direction: str = "zomi->english") -> str:
    """The language-help section added to the translation prompt for THIS text."""
    side = "zomi" if direction == "zomi->english" else "english"
    gl = glossary()
    if len(gl) <= ALWAYS_INCLUDE_GLOSSARY:
        g_entries = gl
    else:
        g_entries = [e for e in lookup(text, side) if e["source"] == "glossary"]
    d_entries = [e for e in lookup(text, side) if e["source"] == "dictionary"]

    parts = []
    notes = grammar()
    if notes:
        parts.append("ZOMI GRAMMAR (from a native speaker):\n" + notes)
    if g_entries:
        parts.append("GLOSSARY (always use these translations):\n" + "\n".join(
            f"- {e['zomi']} = {e['english']}" + (f"  ({e['note']})" if e.get("note") else "")
            for e in g_entries))
    if d_entries:
        parts.append("DICTIONARY ENTRIES for words in this text:\n" + "\n".join(
            f"- {e['zomi']} = {e['english']}"
            + (f" [{e['part_of_speech']}]" if e.get("part_of_speech") else "")
            for e in d_entries))
    examples = similar_pairs(text, side)
    if examples:
        parts.append("EXAMPLE TRANSLATIONS (similar sentences):\n" + "\n".join(
            f"Zomi: {e['zomi']}\nEnglish: {e['english']}" for e in examples))
    return "\n\n".join(parts) or "(No grammar notes, glossary, dictionary or example sentences yet.)"


# ===============================================================
# quick test
# ===============================================================
if __name__ == "__main__":
    import sys

    text = " ".join(sys.argv[1:]) or "Haka leh Kalemyo kikal lampi ah thu khat om"
    print(f"Loaded: grammar {'yes' if grammar() else 'no'}, {len(glossary())} glossary, "
          f"{len(dictionary())} dictionary, {len(pairs())} sentence pairs\n")
    print(f"Text: {text}\n")
    print("Matches:")
    for e in lookup(text):
        print(f"  [{e['source']}] {e['zomi']} = {e['english']}")
    print("\n--- Prompt section that would be sent to the AI ---")
    print(context_block(text))