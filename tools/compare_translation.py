"""Compare incoming-translation settings (Zomi -> English) on YOUR test sentences.

    python -m tools.compare_translation --file data/translation_tests.txt
    python -m tools.compare_translation --file data/translation_tests.txt --settings default,medium,low
    python -m tools.compare_translation --file data/translation_tests.txt --models google/gemini-4-neon,google/gemini-4-carbon

A setting is how long the model may "think":
    default  = the model decides (what the app does today)
    medium / low = thinking limited (faster, maybe less careful)

For every sentence and every model + setting it prints the time, the output tokens, the confidence,
the English and the claim - side by side, so YOU can judge whether the faster setting is just as good.
Nothing in the app changes and the translation cache is NOT used (every call is fresh).
Cost: one translation per sentence per model + setting.
"""
import argparse
import time

from factcheck import config, prompts
from factcheck.language_helper import context_block
from factcheck.llm import _make
from factcheck.translate import InboundTranslation


def translate(text: str, model: str, setting: str):
    """One fresh translation with exactly the same prompt as the app. Returns (result, seconds, tokens)."""
    limited = setting != "default"
    llm = _make(model, setting if limited else config.TRANSLATION_REASONING_EFFORT, limited)
    runnable = llm.with_structured_output(InboundTranslation, method="function_calling", include_raw=True)
    system = prompts.TRANSLATOR + "\n\n" + context_block(text, "zomi->english")
    t0 = time.perf_counter()
    out = runnable.invoke([("system", system), ("human", prompts.TRANSLATE_IN_TASK.format(text=text))])
    seconds = time.perf_counter() - t0
    usage = getattr(out.get("raw"), "usage_metadata", None) or {}
    return out.get("parsed"), seconds, usage.get("output_tokens")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", required=True, help="one Zomi test sentence per line")
    p.add_argument("--settings", default="default,medium,low")
    p.add_argument("--models", default=config.TRANSLATION_MODEL)
    args = p.parse_args()

    sentences = [l.strip() for l in open(args.file, encoding="utf-8") if l.strip() and not l.startswith("#")]
    combos = [(m.strip(), s.strip()) for m in args.models.split(",") for s in args.settings.split(",")]
    totals = {c: [] for c in combos}

    for n, text in enumerate(sentences, 1):
        print(f"\n[{n}] {text}")
        for model, setting in combos:
            label = f"{model.split('/')[-1]} / {setting}"
            try:
                r, sec, tok = translate(text, model, setting)
            except Exception as e:                       # one failing setting must not stop the test
                print(f"  {label:32s} FAILED: {type(e).__name__}: {str(e)[:120]}")
                continue
            totals[(model, setting)].append(sec)
            if r is None:
                print(f"  {label:32s} {sec:5.1f} s | no usable answer")
                continue
            print(f"  {label:32s} {sec:5.1f} s | {tok or '?':>5} out tok | conf {r.confidence:.0%}")
            print(f"  {'':32s} English: {r.english}")
            print(f"  {'':32s} Claim  : {r.claim}" + (f"   (unsure: {', '.join(r.uncertain_terms)})"
                                                       if r.uncertain_terms else ""))

    print("\nAVERAGE TIME (and slowest)")
    for (model, setting), secs in totals.items():
        if secs:
            print(f"  {model.split('/')[-1] + ' / ' + setting:32s} {sum(secs) / len(secs):5.1f} s "
                  f"(slowest {max(secs):.1f} s, {len(secs)} sentences)")
    print("\nNow read the English lines: only choose a faster setting if its meaning is just as correct.")


if __name__ == "__main__":
    main()