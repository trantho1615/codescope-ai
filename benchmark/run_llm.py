"""Baseline C: B + LLM, on a sample of the labelled cases, with the configured profile (.env or environment).

  python benchmark/run_llm.py [--cases 12] [--out FILE]     # LLM_ENABLED=true, LLM_PROVIDER=cloud|local

Measures what the labels can judge: does the model answer in the contract, which related tests does it put
first, and what does it cost in time, tokens and money. Labels do not say whether a hypothesis is *right*;
the texts are written to the output file for a human to read. A cloud model costs money: start small.
"""

import argparse
import json
import statistics
import sys
import tempfile
from collections import Counter
from pathlib import Path

from run_benchmark import CASES, FIXTURES, ROOT, apply_overlay, load_cases, run_indexer

sys.path.insert(0, str(ROOT / "scripts"))

import shutil  # noqa: E402

from fixture_client import load_env  # noqa: E402

from app.config import AnalysisLimits, llm_settings  # noqa: E402
from app.llm.providers import provider_from_settings  # noqa: E402
from app.pipeline import analyze_artifacts  # noqa: E402


def sample(cases: list[dict], count: int) -> list[dict]:
    """Evenly spaced over all cases that change production code and have related tests; deterministic."""
    usable = [c for c in cases if c["expected"]["tests"] and c["expected"]["impacted"]]
    step = max(1, len(usable) / count)
    return [usable[int(i * step)] for i in range(min(count, len(usable)))]


def ratio(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=int, default=12)
    parser.add_argument("--jar", default=str(ROOT / "java-indexer/target/java-indexer.jar"))
    parser.add_argument("--out", default=str(ROOT / "benchmark/results/llm.tmp.json"))
    args = parser.parse_args()
    load_env()
    provider = provider_from_settings(llm_settings())
    if provider is None:
        print("LLM is off: set LLM_ENABLED=true, LLM_PROVIDER and a model first (see .env.example).")
        return 2
    rows = []
    for case in sample([c for _, c in load_cases()], args.cases):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            artifacts = []
            for side in ("base", "head"):
                shutil.copytree(FIXTURES / case["base"], work / side)
                if side == "head":
                    apply_overlay(CASES / case["id"], work / side)
                artifacts.append(run_indexer(work / side, work / f"{side}.json", jar=Path(args.jar)))
        result = analyze_artifacts(
            *artifacts,
            event_id="00000000-0000-4000-8000-000000000000",
            limits=AnalysisLimits(),
            provider=provider,
        )
        call = result["llmInvocations"][0]
        hypotheses = [f for f in result["findings"] if f["source"] == "LLM"]
        suggested = {t for f in hypotheses for t in f["evidence"][0]["payload"]["suggestedTests"]}
        expected = set(case["expected"]["tests"])
        rows.append(
            {
                "id": case["id"],
                "call": call,
                "warnings": [w for w in result["warnings"] if w.startswith("LLM_")],
                "hypotheses": [{"title": f["title"], "text": f["description"]} for f in hypotheses],
                "suggestedTests": sorted(suggested),
                "relatedTests": len(result["tests"]),
                "suggestedCorrect": len(suggested & expected),
                "expectedTests": len(expected),
            }
        )
        print(
            f"{case['id']}: {call['status']} {call['latencyMs']}ms hypotheses={len(hypotheses)}", flush=True
        )
    calls = [r["call"] for r in rows]
    answered = [r for r in rows if r["call"]["status"] == "SUCCEEDED"]
    suggested = sum(len(r["suggestedTests"]) for r in answered)
    correct = sum(r["suggestedCorrect"] for r in answered)
    costs = [c["estimatedCostUsd"] for c in calls]
    report = {
        "provider": calls[0]["provider"],
        "model": calls[0]["modelId"],
        "promptVersion": calls[0]["promptVersion"],
        "cases": len(rows),
        "status": dict(Counter(c["status"] for c in calls)),
        "warnings": dict(Counter(w for r in rows for w in r["warnings"])),
        "hypothesesPerAnswer": ratio(sum(len(r["hypotheses"]) for r in answered), len(answered)),
        "suggestedTestPrecision": ratio(correct, suggested),
        "suggestedTestRecall": ratio(correct, sum(r["expectedTests"] for r in answered)),
        "suggestedShareOfRelated": ratio(suggested, sum(r["relatedTests"] for r in answered)),
        "latencyMs": {
            "p50": round(statistics.median(c["latencyMs"] for c in calls)),
            "max": max(c["latencyMs"] for c in calls),
        },
        "tokens": {k: sum(c[k] or 0 for c in calls) for k in ("inputTokens", "outputTokens")},
        "estimatedCostUsd": None if None in costs else round(sum(costs), 4),
        "rows": rows,
    }
    Path(args.out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
