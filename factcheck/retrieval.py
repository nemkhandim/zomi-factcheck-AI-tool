"""Local knowledge base of verified fact-checks (RAG).

Knowledge base : data/factchecks.jsonl  (one fact-check per line)
Retrievers     : choose with RETRIEVER in .env
    "neural"  multilingual embedding model + Chroma vector store (saved in vectordb/)
    "tfidf"   character n-gram TF-IDF, in memory (baseline for comparison / fallback)

Both index the English AND the Zomi text of every claim, so a new claim can match in
either language. Both offer the same method:
    store.search(*queries, k=3) -> [(FactCheck, score 0..1), ...]
    store.threshold             -> minimum score to count as a possible match
"""
import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date
from functools import lru_cache

from . import config
from .logs import get_logger
import re

log = get_logger("retrieval")

try:   # use LangChain's embedding interface when available (Chroma expects it)
    from langchain_core.embeddings import Embeddings
except ImportError:
    Embeddings = object


# ================================================================ the knowledge base
@dataclass
class FactCheck:
    id: str
    claim_en: str
    verdict: str                     # TRUE / FALSE / MISLEADING / ... or a publisher's rating
    explanation: str
    claim_zomi: str = ""
    explanation_zomi: str = ""       # human-written Zomi explanation (used word for word)
    sources: list = field(default_factory=list)
    date_checked: str = ""
    verified_by: str = "reviewer"    # reviewer | online (professional fact-checker) | ai (trusted sources agreed)
    publisher: str = ""              # e.g. "TruthLens reviewers", "AFP Fact Check"
    example: bool = False            # True = test data, not a real fact-check

    def texts(self) -> dict[str, str]:
        """The texts we index, by language."""
        return {lang: t.strip() for lang, t in (("en", self.claim_en), ("zomi", self.claim_zomi)) if t and t.strip()}


def load_factchecks() -> list[FactCheck]:
    items = []
    path = config.FACTCHECKS_PATH
    if not path.exists():
        return items
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            fc = FactCheck(**json.loads(line))
        except Exception as e:   # one broken line must not break everything
            log.warning("%s line %d skipped: %s", path.name, n, e)
            continue
        if fc.example and not config.USE_EXAMPLE_DATA:
            continue
        items.append(fc)
    return items


ID_PREFIX = {"reviewer": "TL", "online": "OF", "ai": "AI"}
DEFAULT_PUBLISHER = {"reviewer": "TruthLens reviewers", "ai": "Trusted sources (checked by AI)"}


def add_factcheck(claim_en: str, verdict: str, explanation: str, sources: list[str], claim_zomi: str = "",
                  explanation_zomi: str = "", verified_by: str = "reviewer", publisher: str = "") -> str:
    """Save a verified answer to checked_facts.jsonl. Returns its new id (TL-/OF-/AI-0001...)."""
    prefix = ID_PREFIX.get(verified_by, "TL")
    path = config.FACTCHECKS_PATH
    raw = path.read_text(encoding="utf-8") if path.exists() else ""
    # Highest existing number + 1 (read from the raw file, so deleted or unreadable lines never cause a repeat)
    numbers = [int(n) for n in re.findall(rf'"id":\s*"{prefix}-(\d+)"', raw)]
    new_id = f"{prefix}-{max(numbers, default=0) + 1:04d}"

    fc = FactCheck(id=new_id, claim_en=claim_en, claim_zomi=claim_zomi, verdict=verdict,
                   explanation=explanation, explanation_zomi=explanation_zomi, sources=sources,
                   date_checked=date.today().isoformat(), verified_by=verified_by,
                   publisher=publisher or DEFAULT_PUBLISHER.get(verified_by, ""))
    record = {k: v for k, v in asdict(fc).items() if k != "example"}
    needs_newline = bool(raw) and not raw.endswith("\n")      # never glue two records onto one line
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(("\n" if needs_newline else "") + json.dumps(record, ensure_ascii=False) + "\n")
    get_store.cache_clear()   # the next search rebuilds the index including the new entry
    log.info("Saved %s to the knowledge base (%s)", new_id, verified_by)
    return new_id


def update_factcheck(fc_id: str, **changes) -> bool:
    """Change an existing entry (e.g. a reviewer confirms or corrects an AI verdict). True if found."""
    path = config.FACTCHECKS_PATH
    if not path.exists():
        return False
    found, lines = False, []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except Exception:
            lines.append(line)                 # keep lines we can't read exactly as they are
            continue
        if rec.get("id") == fc_id:
            rec.update(changes, date_checked=date.today().isoformat())
            found = True
            line = json.dumps(rec, ensure_ascii=False)
        lines.append(line)
    if found:
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        get_store.cache_clear()
        log.info("Updated %s in the knowledge base", fc_id)
    return found

def _best_per_factcheck(scored, k):
    """A fact-check can match on its English or its Zomi text - keep its best score."""
    best = {}
    for fc, s in scored:
        if fc.id not in best or s > best[fc.id][1]:
            best[fc.id] = (fc, s)
    return sorted(best.values(), key=lambda x: x[1], reverse=True)[:k]


# ================================================
#  retriever 1: TF-IDF (baseline)
# ================================================
class TfidfStore:
    name = "tfidf"

    def __init__(self, items):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.items, self.threshold = items, config.MATCH_THRESHOLD_TFIDF
        self.rows = [(fc, t) for fc in items for t in fc.texts().values()]
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.matrix = self.vec.fit_transform([t for _, t in self.rows]) if self.rows else None

    def search(self, *queries, k=3):
        from sklearn.metrics.pairwise import cosine_similarity

        qs = [q for q in queries if q and q.strip()]
        if not self.rows or not qs:
            return []
        sims = cosine_similarity(self.vec.transform(qs), self.matrix).max(axis=0)
        return _best_per_factcheck([(fc, float(s)) for (fc, _), s in zip(self.rows, sims)], k)


# ================================================================ 
# retriever 2: embeddings + Chroma
# ================================================================
class SentenceEmbeddings(Embeddings):
    """Local multilingual embedding model (downloaded once from Hugging Face, then offline).
    E5 models expect the prefixes "query: " and "passage: " - added automatically."""

    def __init__(self, model_name):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        e5 = "e5" in model_name.lower()
        self.q, self.d = ("query: ", "passage: ") if e5 else ("", "")

    def embed_documents(self, texts):
        return self.model.encode([self.d + t for t in texts], normalize_embeddings=True).tolist()

    def embed_query(self, text):
        return self.model.encode([self.q + text], normalize_embeddings=True).tolist()[0]


@lru_cache(maxsize=2)
def _embeddings(model_name):   # load the model only once per run (it is big)
    return SentenceEmbeddings(model_name)


class NeuralStore:
    name = "neural"

    def __init__(self, items):
        from langchain_chroma import Chroma
        from langchain_core.documents import Document

        self.items, self.threshold = items, config.MATCH_THRESHOLD_NEURAL
        self.by_id = {fc.id: fc for fc in items}
        emb = _embeddings(config.EMBEDDING_MODEL)

        def open_db():
            return Chroma(collection_name="factchecks", embedding_function=emb,
                          persist_directory=str(config.VECTORDB_DIR),
                          collection_metadata={"hnsw:space": "cosine"})

        # Rebuild only when the data or the model changed (a "fingerprint" of both).
        data = json.dumps([asdict(fc) for fc in items], sort_keys=True) + config.EMBEDDING_MODEL
        fingerprint = hashlib.sha256(data.encode()).hexdigest()
        fp_file = config.VECTORDB_DIR / "fingerprint.txt"
        self.db = open_db()
        if not fp_file.exists() or fp_file.read_text() != fingerprint:
            log.info("Building vector store for %d fact-checks ...", len(items))
            self.db.delete_collection()
            self.db = open_db()
            docs = [Document(page_content=t, metadata={"fc_id": fc.id, "lang": lang})
                    for fc in items for lang, t in fc.texts().items()]
            if docs:
                self.db.add_documents(docs, ids=[f"{d.metadata['fc_id']}::{d.metadata['lang']}" for d in docs])
            config.VECTORDB_DIR.mkdir(parents=True, exist_ok=True)
            fp_file.write_text(fingerprint)

    def search(self, *queries, k=3):
        qs = [q for q in queries if q and q.strip()]
        if not self.items or not qs:
            return []
        scored = []
        for q in qs:
            # Chroma returns cosine DISTANCE (0 = identical) -> similarity = 1 - distance
            for doc, dist in self.db.similarity_search_with_score(q, k=k * 2):
                fc = self.by_id.get(doc.metadata["fc_id"])
                if fc:
                    scored.append((fc, 1.0 - float(dist)))
        return _best_per_factcheck(scored, k)


# ================================================================ 
# choose a retriever
# ================================================================
@lru_cache(maxsize=2)
def _get_store(kind):
    items = load_factchecks()
    if kind == "neural":
        try:
            return NeuralStore(items)
        except ImportError as e:   # error handling: fall back instead of crashing
            log.warning("Neural retriever unavailable (%s) - using TF-IDF instead.", e)
            return TfidfStore(items)
    return TfidfStore(items)


def get_store(kind: str | None = None):
    """The retriever from .env (or the one you ask for). Cached until data changes."""
    return _get_store((kind or config.RETRIEVER).lower())

# clear the cache when the knowledge base changes (new fact-check added or updated)
get_store.cache_clear = _get_store.cache_clear 