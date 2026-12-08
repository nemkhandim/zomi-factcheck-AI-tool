"""Translation: Zomi <-> English.

    translate_to_english(text)            -> InboundTranslation (structured, with confidence)
    translate_reply(english, "Zomi")      -> text in the user's reply language

Uses: prompts.py (rules), language_helper.py (glossary/dictionary/examples for THIS text),
llm.py (model). Results are cached in data/translation_cache.json, so the same text
is never translated twice.
"""
import hashlib
import json
import threading

from pydantic import BaseModel, Field

from . import config, prompts
from .language_helper import context_block
from .llm import get_llm, get_structured_llm
from .logs import get_logger
import re

log = get_logger(__name__)

REPLY_LANGUAGES = ["Zomi", "English", "Burmese"]

# Common English words that are NOT Zomi words (so Zomi text never looks English).
_ENGLISH_WORDS = {
    "the", "is", "are", "was", "were", "of", "and", "that", "this", "for", "with",
    "have", "has", "had", "been", "by", "did", "does", "from", "will", "they",
    "he", "she", "we", "you", "what", "who", "when", "where", "why", "how", "true", "there",
    "about", "said", "says", "people", "their", "his", "her", "its", "or", "if",
    "can", "could", "would", "should", "then", "into", "after", "before", "because",
}

# detect if the input language is English so that we can skip translation and just check the claim
def looks_english(text: str) -> bool:
    """Cheap check (no AI): True only when the text is clearly English."""
    plain = text.translate(str.maketrans("", "", "‘’“”–—…"))
    if any(ord(ch) > 127 for ch in plain):          # Burmese or another script
        return False
    words = re.findall(r"[a-z']+", plain.lower())
    if len(words) < 3:
        return False
    return sum(w in _ENGLISH_WORDS for w in words) / len(words) >= 0.25


class InboundTranslation(BaseModel):
    """Field ORDER matters: the model fills them top to bottom, so it thinks word by word first."""
    detected_language: str = Field(description="e.g. 'Zomi', 'Burmese', 'English' or 'mixed'")
    word_by_word: list[str] = Field(default_factory=list,
                                    description="Each Zomi word/phrase with its meaning, e.g. 'word = meaning'")
    literal: str = Field(description="Literal English translation following the original word order")
    english: str = Field(description="Natural English that says exactly what the writer means")
    claim: str = Field(default="", description="The single main factual claim in the message, as one "
                           "neutral, specific English sentence. Empty if there is no factual claim.")
    check_worthy: bool = Field(default=True, description="True if the message contains a verifiable "
                                   "factual claim; False for greetings, questions about the bot, opinions")
    search_query: str = Field(default="", description="Short English web-search query (3-8 words) for the claim")
    uncertain_terms: list[str] = Field(default_factory=list,
                                       description="Words or phrases you were unsure about (empty if none)")
    confidence: float = Field(ge=0, le=1, description="Overall confidence in the translation, from 0 to 1")

# translation cache
_lock = threading.Lock()
_cache = None


def _load():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(config.TRANSLATION_CACHE_PATH.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            _cache = {}
    return _cache


def _key(*parts):
    """Same text + same direction + same model = same key."""
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _get(key):
    with _lock:
        return _load().get(key)


def _put(key, value):
    with _lock:
        cache = _load()
        cache[key] = value
        try:
            config.TRANSLATION_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            config.TRANSLATION_CACHE_PATH.write_text(
                json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            log.warning("Could not save translation cache: %s", e)


def clear_cache():
    """Delete all cached translations (e.g. after you improve the glossary or dictionary)."""
    global _cache
    with _lock:
        _cache = {}
        config.TRANSLATION_CACHE_PATH.unlink(missing_ok=True)


# ================================
# the translation
# ===============================
def translate_to_english(text: str) -> InboundTranslation:
    if looks_english(text):                          # English: no translation needed
        log.info("English message - translation skipped")
        return InboundTranslation(detected_language="English", word_by_word=[], literal=text,
                                  english=text.strip(), uncertain_terms=[], confidence=1.0)
    
    effort = ([f"effort={config.TRANSLATION_REASONING_EFFORT}"]
            if getattr(config, "LIMIT_TRANSLATION_THINKING", False) else [])   # NEW: own cache per setting
    key = _key("in", config.TRANSLATION_MODEL, *effort, " ".join(text.lower().split()))
    hit = _get(key)
    if hit:
        log.info("Translation cache hit (incoming)")
        return InboundTranslation(**hit)

    system = prompts.TRANSLATOR + "\n\n" + context_block(text, "zomi->english")
    result = get_structured_llm(InboundTranslation, task="translate").invoke([
        ("system", system),
        ("human", prompts.TRANSLATE_IN_TASK.format(text=text)),
    ])
    _put(key, result.model_dump())
    return result


def translate_reply(english_text: str, language: str = "Zomi", reviewed_zomi: str = "") -> str:
    """Translate the bot's English reply into the user's language.
    reviewed_zomi: Zomi text written by a human reviewer - reused word for word."""
    if language == "English":
        return english_text                     # nothing to do

    key = _key("out", config.REPLY_MODEL, language, reviewed_zomi or "", english_text.strip())
    hit = _get(key)
    if hit:
        log.info("Translation cache hit (reply)")
        return hit

    system = prompts.TRANSLATOR
    if language == "Zomi":
        system += "\n\n" + context_block(english_text, "english->zomi")
    if reviewed_zomi:
        system += prompts.REVIEWED_ZOMI_RULE.format(reviewed=reviewed_zomi)
    system += "\n\n" + prompts.TRANSLATE_OUT_TASK.format(
        language=language, style=prompts.ZOMI_STYLE if language == "Zomi" else "")

    system += ("\n\nIMPORTANT: Do the word-by-word and literal steps silently in your head. "
        "Output ONLY the final translation - no headings, no labels, no notes.")
    reply = get_llm("reply").invoke([("system", system), ("human", english_text)])
    text = reply.content if isinstance(reply.content, str) else str(reply.content)
    if "MEANING:" in text:
        text = text.rsplit("MEANING:", 1)[1]
    text = text.strip()
    _put(key, text)
    return text


# ===============================
# quick test
# ================================
if __name__ == "__main__":
    import sys

    text = " ".join(sys.argv[1:])
    if not text:
        sys.exit('Usage: python -m factcheck.translate "a Zomi sentence"')

    print(f"Input: {text}\n")
    t = translate_to_english(text)
    print("Zomi -> English")
    print(f"  language   : {t.detected_language}")
    print("  word by word:")
    for w in t.word_by_word:
        print(f"     {w}")
    print(f"  literal    : {t.literal}")
    print(f"  english    : {t.english}")
    print(f"  confidence : {t.confidence:.0%}")
    print(f"  uncertain  : {', '.join(t.uncertain_terms) or '-'}\n")

    back = translate_reply(t.english, "Zomi")
    print("English -> Zomi (round trip)")
    print(f"  {back}")