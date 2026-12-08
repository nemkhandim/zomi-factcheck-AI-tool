"""#6 experiment: compare the two research planners on the same claims.

    python -m tools.compare_planner "Claim one in English" "Claim two in English"
    python -m tools.compare_planner --file claims.txt          # one English claim per line

For each claim it runs web research + the evidence check twice:
    agent   = the AI plans the searches first (the app today)
    direct  = search straight away (RESEARCH_PLANNER = "direct")
and prints the time, the number of sources found, how many were about the claim, and the decision.
Small cost: per claim 1 claim-extraction + 2 research runs + 2 evidence checks (+ summaries).
"""
import sys
import time

from factcheck import config, prompts
from factcheck.graph import ClaimExtraction
from factcheck.llm import get_structured_llm
from factcheck.research_agent import research
from factcheck.verification import verify


def _claims_from_args(argv):
    if "--file" in argv:
        path = argv[argv.index("--file") + 1]
        return [line.strip() for line in open(path, encoding="utf-8") if line.strip()]
    return [a for a in argv if not a.startswith("--")]


def _run(claim, search_query, mode):
    config.RESEARCH_PLANNER = mode
    t0 = time.perf_counter()
    r = research(claim, search_query=search_query)
    research_s = time.perf_counter() - t0
    v = verify(claim, r["evidence"], translation_confidence=1.0)
    return {"mode": mode, "research_s": research_s, "found": len(r["evidence"]),
            "about": len(v.relevant), "result": v.verdict or ("weak" if v.decision == "weak" else "strong")}


def main():
    claims = _claims_from_args(sys.argv[1:])
    if not claims:
        sys.exit(__doc__)
    original = getattr(config, "RESEARCH_PLANNER", "agent")
    rows = []
    for claim in claims:
        # the app gets this search text from the translator / claim finder - same for both modes
        q = get_structured_llm(ClaimExtraction).invoke([("system", prompts.EXTRACT_CLAIM),
                                                        ("human", claim)]).search_query
        for mode in ("agent", "direct"):
            row = _run(claim, q, mode)
            rows.append(row)
            print(f"{claim[:45]:45s} | {mode:6s} | research {row['research_s']:5.1f} s | "
                  f"found {row['found']:2d} | about claim {row['about']:2d} | {row['result']}")
        print()
    config.RESEARCH_PLANNER = original

    print("AVERAGE")
    for mode in ("agent", "direct"):
        mine = [r for r in rows if r["mode"] == mode]
        print(f"  {mode:6s}: research {sum(r['research_s'] for r in mine) / len(mine):5.1f} s | "
              f"sources about the claim {sum(r['about'] for r in mine) / len(mine):.1f} | "
              f"automatic TRUE/FALSE {sum(r['result'] in ('TRUE', 'FALSE') for r in mine)} of {len(mine)}")
    same = sum(a["result"] == d["result"] for a, d in zip(rows[0::2], rows[1::2]))
    print(f"  same result in {same} of {len(claims)} claims")


if __name__ == "__main__":
    main()