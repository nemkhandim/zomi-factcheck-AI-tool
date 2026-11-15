"""Compare translation setups on one Zomi sentence: time, tokens and result.

    python -m tools.translation_profile "a Zomi sentence"
"""
import sys
import time

from langchain_openai import ChatOpenAI

from factcheck import config, prompts
from factcheck.language_helper import context_block
from factcheck.llm import _make
from factcheck.translate import InboundTranslation


def flash_thinking(budget):
    """Gemini Flash allowed to think up to `budget` tokens."""
    return ChatOpenAI(model="google/gemini-2.5-flash", base_url=config.OPENROUTER_BASE_URL,
                      api_key=config.OPENROUTER_API_KEY, timeout=config.LLM_TIMEOUT,
                      extra_body={"reasoning": {"max_tokens": budget}})


SETUPS = [
    ("Pro, medium (current)", lambda: _make("google/gemini-2.5-pro", "medium")),
    ("Flash, no thinking", lambda: _make("google/gemini-2.5-flash", "-")),
    ("Flash, think up to 512", lambda: flash_thinking(512)),
    ("Flash, think up to 1024", lambda: flash_thinking(1024)),
]

text = " ".join(sys.argv[1:])
if not text:
    sys.exit('Usage: python -m tools.translation_profile "a Zomi sentence"')

system = prompts.TRANSLATOR + "\n\n" + context_block(text, "zomi->english")
messages = [("system", system), ("human", prompts.TRANSLATE_IN_TASK.format(text=text))]
print(f"Input: {text}\n")

for name, make in SETUPS:
    llm = make().with_structured_output(InboundTranslation, method="function_calling", include_raw=True)
    t0 = time.perf_counter()
    try:
        out = llm.invoke(messages)
    except Exception as e:
        print(f"{name}: ERROR {type(e).__name__}: {e}\n")
        continue
    seconds = time.perf_counter() - t0
    usage = out["raw"].response_metadata.get("token_usage", {}) or {}
    thinking = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0)
    print(f"{name}: {seconds:.1f} s   (output {usage.get('completion_tokens')}, thinking {thinking})")
    p = out["parsed"]
    if p:
        print(f"   english   : {p.english}")
        print(f"   confidence: {p.confidence:.0%}")
    else:
        print("   (could not read the structured answer)")
    print()