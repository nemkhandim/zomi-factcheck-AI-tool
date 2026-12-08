"""The one place that creates AI models.

We use LangChain's ChatOpenAI client (OpenAI API format) pointed at OpenRouter.
OpenRouter speaks the same API as OpenAI, so only the base_url and key differ.

    get_llm()                                  -> chat model (free text answers)
    get_llm("vision")                          -> model that can read images
    get_llm("translate")                       -> translation model (more careful)
    get_structured_llm(MySchema, task=...)     -> answers as a Pydantic object, via function calling
    check_models()                             -> NEW: are all models in config.py still offered?

Check the models any time (e.g. before a demo):   python -m factcheck.llm --check
"""
from functools import lru_cache

from langchain_openai import ChatOpenAI

from . import config
from .logs import get_logger

log = get_logger("llm")


def _is_reasoning_model(model: str) -> bool:
    """GPT-5 and o-series models think before answering and only accept the default temperature."""
    name = model.split("/")[-1]
    return name.startswith(("gpt-5", "o1", "o3", "o4"))


@lru_cache(maxsize=8)   # one client per (model, effort, ...) combination, created once and reused
def _make(model: str, effort: str, limit_thinking: bool = False) -> ChatOpenAI:
    if not config.OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is missing. Add it to your .env file.")

    options = {}
    if _is_reasoning_model(model):
        # OpenRouter's way to set how long the model thinks (sent in the request body)
        options["extra_body"] = {"reasoning": {"effort": effort}}
    else:
        options["temperature"] = 0   # consistent answers for non-reasoning models
        if limit_thinking:
            # NEW (speed): newer Gemini models also "think" before answering - by default a lot.
            # For the reply translation we ask for less thinking (OpenRouter's reasoning setting).
            options["extra_body"] = {"reasoning": {"effort": effort}}

    return ChatOpenAI(
        model=model,
        api_key=config.OPENROUTER_API_KEY,
        base_url=config.OPENROUTER_BASE_URL,
        timeout=config.LLM_TIMEOUT,
        max_retries=config.LLM_MAX_RETRIES,   # error handling: retry network errors, rate limits, 5xx
        max_tokens=getattr(config, "LLM_MAX_TOKENS", 8000),   # NEW: limits the credit reservation
        default_headers={"X-Title": "TruthLens Zomi"},   # app name on your OpenRouter dashboard
        **options,
    )


def get_llm(task="chat"):
    """Pick the right model for each job (all set in config.py)."""
    if task == "translate":   # NEW: thinking limited only if LIMIT_TRANSLATION_THINKING = True
        return _make(config.TRANSLATION_MODEL, config.TRANSLATION_REASONING_EFFORT,
                     getattr(config, "LIMIT_TRANSLATION_THINKING", False))
    if task == "reply":   # NEW (speed): thinking limited by REPLY_REASONING_EFFORT in config.py
        return _make(config.REPLY_MODEL, config.REPLY_REASONING_EFFORT, config.LIMIT_REPLY_THINKING)
    if task == "vision":
        return _make(config.VISION_MODEL, config.REASONING_EFFORT)
    return _make(config.CHAT_MODEL, config.REASONING_EFFORT)


class _Checked:
    """Wraps a structured model: if the model returns nothing usable, raise a clear
    error instead of silently passing None to the rest of the program."""

    def __init__(self, runnable, schema_name: str):
        self.runnable, self.schema_name = runnable, schema_name

    def invoke(self, messages):
        result = self.runnable.invoke(messages)
        if result is None:
            raise ValueError(f"The model returned no valid {self.schema_name}.")
        return result


def get_structured_llm(schema, task: str = "chat"):
    """Model that answers with a filled-in Pydantic object.

    method="function_calling": the schema is sent as a 'tool' the model must call.
    This works across more OpenRouter models than strict JSON-schema mode.
    """
    runnable = get_llm(task).with_structured_output(schema, method="function_calling")
    return _Checked(runnable, schema.__name__)


# ================================================
# NEW: check that every model in config.py is still offered by OpenRouter
# (models get retired - on 1 Dec 2026 both Gemini 2.5 models disappeared)
# ================================================
MODEL_SETTINGS = ("TRANSLATION_MODEL", "REPLY_MODEL", "CHAT_MODEL", "VISION_MODEL")


def check_models() -> list[str]:
    """Ask OpenRouter which providers serve each model in config.py.
    Returns a list of problems in plain words ([] = all fine). Never raises."""
    import httpx

    problems = []
    for setting in MODEL_SETTINGS:
        model = getattr(config, setting)
        url = f"{config.OPENROUTER_BASE_URL}/models/{model}/endpoints"
        try:
            r = httpx.get(url, timeout=10, headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"})
            if r.status_code == 404:
                problems.append(f"{setting} = '{model}' does not exist on OpenRouter.")
                continue
            r.raise_for_status()
            data = r.json().get("data") or {}
            if isinstance(data, dict) and "endpoints" in data and not data["endpoints"]:
                problems.append(f"{setting} = '{model}' has no provider any more (retired).")
        except Exception as e:                   # no internet etc. - say so, but don't stop the app
            problems.append(f"Could not check {setting} = '{model}' ({type(e).__name__}).")
    for p in problems:
        log.error("MODEL CHECK: %s Change it in factcheck/config.py (see https://openrouter.ai/models).", p)
    if not problems:
        log.info("MODEL CHECK: all %d models are available.", len(MODEL_SETTINGS))
    return problems


# ================================================ 
# quick test
# ===============================================
if __name__ == "__main__":
    import sys

    if "--check" in sys.argv:                     # NEW: python -m factcheck.llm --check
        found = check_models()
        print("\n".join(found) if found else "All models in config.py are available.")
        sys.exit(1 if found else 0)

    from pydantic import BaseModel, Field

    for task in ("chat", "translate", "vision"):
        llm = get_llm(task)
        print(f"{task:9s} -> {llm.model_name}")
    print()

    # 1) plain text
    reply = get_llm().invoke("Say hello to a Zomi student in one short, friendly sentence.")
    print("1) Text answer:\n  ", reply.content, "\n")

    # 2) structured output via function calling
    class ClaimCheck(BaseModel):
        claim: str = Field(description="The factual claim in the message, as one sentence")
        check_worthy: bool = Field(description="True if it is a factual claim that can be checked")

    result = get_structured_llm(ClaimCheck).invoke([
        ("system", "Extract the factual claim from the message."),
        ("human", "OMG!! Drinking hot salt water every hour cures any virus, share this now!!!"),
    ])
    print("2) Structured answer (a Python object, not text):")
    print("   claim        =", result.claim)
    print("   check_worthy =", result.check_worthy)