"""Central settings for Zomi Fact-check.

Every other file reads settings from here, never from .env directly.
.env holds ONLY secrets (API keys, reviewer password) and the two
go-live switches (USE_EXAMPLE_DATA, DEBUG_MODE). Everything else is set below.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Project folder and data folder (where all files are stored)
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# Read .env from the project folder (works no matter where you start Python from)
load_dotenv(ROOT / ".env", override=True)   

# API keys and reviewer password (from .env)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
GOOGLE_FACTCHECK_API_KEY = os.getenv("GOOGLE_FACTCHECK_API_KEY", "")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "") # the real‑time search engine for AI agents 
REVIEWER_PASSWORD = os.getenv("REVIEWER_PASSWORD", "")   # empty = dashboard stays locked

# Debug / test mode (from .env). In production, set both to false.
USE_EXAMPLE_DATA = os.getenv("USE_EXAMPLE_DATA", "false").lower() == "true"   # true only for demos
DEBUG_MODE = os.getenv("DEBUG_MODE", "false").lower() == "true"               # true only for testing

# Models (all via OpenRouter, OpenAI-compatible API)
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
TRANSLATION_MODEL = "google/gemini-4-neon"      # incoming Zomi -> English (careful)
REPLY_MODEL       = "google/gemini-3.8-flash"   # bot reply English -> Zomi (fast)
CHAT_MODEL        = "anthropic/claude-haiku-4.5" # understand, find claim, compare, research agent, verify
VISION_MODEL      = "openai/gpt-5-mini"          # reading photos / screenshots

# How long a model may "think" before answering: "low" = faster, "medium"/"high" = more careful.
# Only GPT-5 models use these settings - currently just VISION_MODEL (photos/screenshots).
# Gemini (translation, replies) and Claude (chat) ignore them.
REASONING_EFFORT = "low"
TRANSLATION_REASONING_EFFORT = "medium"
LIMIT_TRANSLATION_THINKING = True   # NEW: translation model thinks at TRANSLATION_REASONING_EFFORT (tested 3 Dec)
REPLY_REASONING_EFFORT = "low"
LIMIT_REPLY_THINKING = True    # NEW (speed): reply model thinks less (set False to undo)
LLM_TIMEOUT = 60       # seconds before a request is cancelled
LLM_MAX_RETRIES = 3    # automatic retries on network errors / rate limits
LLM_MAX_TOKENS = 8000   # NEW: longest answer allowed; keeps OpenRouter's credit reservation small

# Language data. This is the "knowledge base" for Zomi language, used for translation and grammar checking.
GLOSSARY_PATH = DATA_DIR / "glossary.csv"
DICTIONARY_PATH = DATA_DIR / "dictionary.csv"
PAIRS_PATH = DATA_DIR / "translation_pairs.csv"
GRAMMAR_PATH = DATA_DIR / "grammar.md"
TRANSLATION_CACHE_PATH = DATA_DIR / "translation_cache.json"   # repeated messages can skip the LLM for translation

# Files users send are saved here (so reviewers can see them)
UPLOADS_DIR = DATA_DIR / "uploads"

# Local knowledge base (RAG) 
FACTCHECKS_PATH = DATA_DIR / "checked_facts.jsonl"   # verified facts saved for future questions

# "neural" = embeddings + Chroma vector store;  "tfidf" = simple baseline (no model download)
RETRIEVER = "neural"
EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
VECTORDB_DIR = ROOT / "vectordb"

# Minimum similarity (0-1) to count as a possible match. Each method has its own scale.
MATCH_THRESHOLD_NEURAL = 0.75
MATCH_THRESHOLD_TFIDF = 0.35 
EXACT_MATCH_SCORE = 0.95   # same question asked before, answer instantly

# Online fact-checks (Google Fact Check Tools API)
GOOGLE_FACTCHECK_URL = "https://factchecktools.googleapis.com/v1alpha1/claims:search"
ONLINE_MAX_RESULTS = 5     # fact-checks to consider per search
ONLINE_TIMEOUT = 10        # seconds - a slow API must not make the chat slow

# Knowledge-base import (tools/import_google_factchecks.py) 
IMPORT_TOPICS = [
    "Myanmar", "Burma", "Chin State", "Myanmar military", "Tatmadaw", "Myanmar coup",
    "Myanmar election", "Min Aung Hlaing", "Aung San Suu Kyi", "Sagaing", "Rohingya",
    "Myanmar earthquake", "COVID vaccine", "COVID cure", "PDF", "ZRA", "Zomi"
]
IMPORT_MAX_PER_TOPIC = 50      # fact-checks to look at per topic
IMPORT_MAX_AGE_DAYS = 0        # 0 = any age; e.g. 1825 = last 5 years only

# Research agent (web search) 
# Web search only returns results from these sites. Add or remove sites here.
TRUSTED_SITES = [
    "factcheck.afp.com",
    "reuters.com",
    "apnews.com",
    "bbc.com",
    "who.int",
    "unicef.org",
    "mizzima.com",
    "irrawaddy.com",
    "myanmar-now.org",
    "hrw.org",
    "un.org",           # NEW: United Nations (population, official world data)
    "worldbank.org",    # NEW: World Bank (population, economy data)
]

# Clean domain names for comparison (remove https://, www., etc.)
def _clean_domain(site):
    """'https://www.irrawaddy.com/news' -> 'irrawaddy.com'"""
    site = site.strip().lower()
    for prefix in ("https://", "http://", "www."):
        if site.startswith(prefix):
            site = site[len(prefix):]
    return site.split("/")[0]

TRUSTED_SITES = [_clean_domain(s) for s in TRUSTED_SITES if s.strip()] # remove empty lines, clean up

RESEARCH_MAX_ROUNDS = 1    # search rounds (1 = plan 3 searches, run them together, stop)
RESEARCH_PLANNER = "agent"    # "agent" = AI plans the searches (now) | "direct" = skip planning (experiment)
WEB_MAX_RESULTS = 3        # results per web search
TAVILY_URL = "https://api.tavily.com/search"

# Verification / quality gate
MIN_TRANSLATION_CONFIDENCE = 0.5        # matching a SAVED fact-check: below this, send to human review
MIN_CONFIDENCE_FOR_AUTO_VERDICT = 0.8   # NEW verdict from web evidence needs a more certain translation
MIN_INDEPENDENT_SOURCES = 2             # different trusted publishers needed for an automatic TRUE/FALSE
RECENT_DAYS = 60                        # for "today / this week" claims
AUDIT_AI_VERDICTS = False               # True = also queue AI-verified answers for a reviewer to double-check

# Human review queue + long-term memory (SQLite files) 
REVIEW_DB_PATH = DATA_DIR / "review_queue.db"
MEMORY_DB_PATH = DATA_DIR / "memory.db"

# Conversation (short-term memory) 
CHECKPOINT_DB_PATH = DATA_DIR / "checkpoints.db"   # saved chat threads
HISTORY_TURNS = 6                                  # recent messages the model sees

# First line of every answer. Code adds it, not the AI, so it can never be flipped.
VERDICT_LINE = {
    "Zomi": {
        "TRUE": "✅ Hih thu pen man hi.",          #  Zomi words for "This is true."
        "FALSE": "❌ Hih thu pen manlo hi.",         #  Zomi words for "This is false."
        "UNVERIFIED": "⏳ Hih thu pen source kician te in sittelna om nailo hi.",    #  Zomi words for "Not confirmed yet. A reviewer will check it."
    },
    "English": {
        "TRUE": "✅ This is true.",
        "FALSE": "❌ This is false.",
        "UNVERIFIED": "⏳ Not confirmed yet. A reviewer will check it.",
    },
}

# NEW (Bug 5): shown under the answer when the AI translation failed and the English answer is shown instead.
# Replace the Zomi text with your own Zomi words (it is English for now, so nothing looks broken).
TRANSLATION_FAILED_NOTE = {
    "Zomi": "Translation is not available right now, so the answer is in English.",   # <- your Zomi words
    "English": "Translation is not available right now, so the answer is in English.",
}

# ==============================================================
# print current settings
# ==============================================================
def show():
    """Print the current settings (API key hidden). Useful for checking setup."""
    key = OPENROUTER_API_KEY
    masked = f"{key[:8]}...{key[-4:]}" if len(key) > 12 else "(missing!)"
    print(f"Project folder      : {ROOT}")
    print(f"Data folder         : {DATA_DIR}")
    print(f"API key             : {masked}")
    print(f"Translation model   : {TRANSLATION_MODEL}  (effort: {TRANSLATION_REASONING_EFFORT})")
    print(f"Reply model         : {REPLY_MODEL}")
    print(f"Chat model          : {CHAT_MODEL}  (effort: {REASONING_EFFORT})")
    print(f"Vision model        : {VISION_MODEL}")
    print(f"Example data        : {USE_EXAMPLE_DATA}   Debug mode: {DEBUG_MODE}")
    print(f"Min translation conf: {MIN_TRANSLATION_CONFIDENCE}")
    print(f"Trusted sites       : {', '.join(TRUSTED_SITES)}")


if __name__ == "__main__":
    show()