"""Benchmark: compare baselines on owned, labelled fixture cases.

A: symbol diff + static rules only (no graph; tests by naming convention <Class>Test).
B: A + reverse call-graph impact (the shipped analyzer).
C: B + LLM explanation; measured separately by run_llm.py (needs a configured model, not in CI).

Usage: python benchmark/run_benchmark.py [--jar java-indexer/target/java-indexer.jar] [--out FILE]
Writes benchmark/manifest.json (commit SHA -> snapshot) as a side effect.
"""

import argparse
import dataclasses
import hashlib
import json
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analyzer"))

from app.config import AnalysisLimits  # noqa: E402
from app.indexing.indexer import run_indexer  # noqa: E402
from app.indexing.source import apply_overlay, fixture_sha  # noqa: E402
from app.pipeline import ANALYSIS_VERSION, analyze_artifacts  # noqa: E402

CASES = ROOT / "benchmark/cases"
FIXTURES = ROOT / "benchmark/fixtures"
METRICS = ("changed", "impacted", "entrypoints", "tests")


def load_cases() -> list[tuple[Path, dict]]:
    return [
        (case_dir, json.loads((case_dir / "case.json").read_text(encoding="utf-8")))
        for case_dir in sorted(p for p in CASES.iterdir() if p.is_dir())
    ]


def base_label(base: str) -> str:
    """'repos/orders-service/base' -> 'orders-service:base' (the label behind the synthetic base SHA)."""
    return base.split("/")[1] + ":base"


def dataset_hash() -> str:
    """SHA-256 over the path and content of every case and fixture file, with normalised line endings."""
    digest = hashlib.sha256()
    for path in sorted(p for root in (CASES, FIXTURES) for p in root.rglob("*") if p.is_file()):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def git_commit() -> str | None:
    """Current commit, marked when analyzer or dataset files differ from it. None outside a git checkout."""
    paths = ("analyzer/app", "java-indexer/src", "benchmark/cases", "benchmark/fixtures")
    try:
        head, dirty = (
            subprocess.run(
                ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
            ).stdout.strip()
            for args in (("rev-parse", "HEAD"), ("status", "--porcelain", "--", *paths))
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return f"{head}+uncommitted" if dirty else head


def write_manifest(cases: list[tuple[Path, dict]]) -> dict:
    snapshots = {}
    for base in sorted({case["base"] for _, case in cases}):
        snapshots[fixture_sha(base_label(base))] = {"base": f"fixtures/{base}"}
    for case_dir, case in cases:
        snapshots[fixture_sha(f"case:{case_dir.name}")] = {
            "base": f"fixtures/{case['base']}",
            "case": f"cases/{case_dir.name}",
        }
    manifest = {"note": "Synthetic SHAs for owned fixtures; see benchmark/README.md", "snapshots": snapshots}
    (ROOT / "benchmark/manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def predictions_b(result: dict) -> dict:
    nodes = {n["symbolKey"]: n for n in result["nodes"]}
    changed = sorted(c["symbolKey"] for c in result["changes"] if c["symbolKey"])
    impacted = sorted(
        k
        for k, n in nodes.items()
        if n["metadata"]["changeType"] is None
        and n["nodeType"] in ("METHOD", "ENTRYPOINT", "CLASS")
        and "src/test/" not in n["filePath"]
    )
    entry = sorted(k for k, n in nodes.items() if n["nodeType"] == "ENTRYPOINT")
    tests = sorted(t["testIdentifier"] for t in result["tests"])
    return {"changed": changed, "impacted": impacted, "entrypoints": entry, "tests": tests}


def predictions_a(result: dict, head: dict) -> dict:
    changed = sorted(c["symbolKey"] for c in result["changes"] if c["symbolKey"])
    symbols = {s["key"]: s for s in head["symbols"]}
    entry = sorted(k for k in changed if symbols.get(k, {}).get("entrypoint"))
    classes = {k.split("#")[0].rsplit(".", 1)[-1] for k in changed}
    test_classes = {c + "Test" for c in classes}
    tests = sorted(
        s["key"]
        for s in head["symbols"]
        if s["isTest"] and s["key"].split("#")[0].rsplit(".", 1)[-1] in test_classes
    )
    tests = sorted(set(tests) | {k for k in changed if symbols.get(k, {}).get("isTest")})
    return {"changed": changed, "impacted": [], "entrypoints": entry, "tests": tests}


def score(expected: list, predicted: list) -> dict:
    e, p = set(expected), set(predicted)
    return {
        "tp": len(e & p),
        "fp": len(p - e),
        "fn": len(e - p),
        "missed": sorted(e - p),
        "extra": sorted(p - e),
    }


def totals(rows: list[dict]) -> dict:
    out = {}
    for metric in METRICS:
        tp = sum(r[metric]["tp"] for r in rows)
        fp = sum(r[metric]["fp"] for r in rows)
        fn = sum(r[metric]["fn"] for r in rows)
        precision = tp / (tp + fp) if tp + fp else 1.0
        recall = tp / (tp + fn) if tp + fn else 1.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        out[metric] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "tp": tp,
            "fp": fp,
            "fn": fn,
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", default=str(ROOT / "java-indexer/target/java-indexer.jar"))
    parser.add_argument("--java", default="java")
    parser.add_argument(
        "--out",
        default=str(ROOT / "benchmark/results/local.json"),
        help="results/latest.json is the committed evidence; pass it explicitly to refresh it",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=AnalysisLimits().max_depth,
        help="impact depth bound; the shipped default is used unless overridden (sensitivity runs only)",
    )
    parser.add_argument(
        "--jobs", type=int, default=1, help="cases in parallel; latency is only comparable with 1"
    )
    args = parser.parse_args()
    all_cases = load_cases()
    write_manifest(all_cases)
    limits = dataclasses.replace(AnalysisLimits(), max_depth=args.max_depth)
    rows_a, rows_b, latencies, cases = [], [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        bases: dict[str, tuple[Path, dict]] = {}
        for name in sorted({case["base"] for _, case in all_cases}):
            base_dir = work / "bases" / name.split("/")[1]
            shutil.copytree(FIXTURES / name, base_dir)
            artifact = run_indexer(
                base_dir, work / f"{name.split('/')[1]}-base.json", jar=Path(args.jar), java=args.java
            )
            bases[name] = (base_dir, artifact)

        def analyse(item: tuple[Path, dict]) -> tuple[dict, dict, float]:
            case_dir, case = item
            base_dir, base = bases[case["base"]]
            head_dir = work / case["id"]
            shutil.copytree(base_dir, head_dir)
            apply_overlay(case_dir, head_dir)
            started = time.monotonic()
            head = run_indexer(head_dir, work / f"{case['id']}.json", jar=Path(args.jar), java=args.java)
            result = analyze_artifacts(
                base, head, event_id="00000000-0000-4000-8000-000000000000", limits=limits
            )
            return head, result, (time.monotonic() - started) * 1000

        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            analysed = list(pool.map(analyse, all_cases))
        for (_, case), (head, result, latency) in zip(all_cases, analysed, strict=True):
            latencies.append(latency)
            expected = case["expected"]
            b, a = predictions_b(result), predictions_a(result, head)
            row_b = {m: score(expected[m], b[m]) for m in METRICS}
            row_a = {m: score(expected[m], a[m]) for m in METRICS}
            rows_a.append(row_a)
            rows_b.append(row_b)
            rules = sorted({f["ruleId"] for f in result["findings"] if f["ruleId"]})
            status_ok = result["status"] == expected["status"]
            findings_ok = set(expected["findings"]) <= set(rules)
            findings_ok &= not set(expected.get("absentFindings", [])) & set(rules)
            cases.append(
                {
                    "id": case["id"],
                    "split": case["split"],
                    "fixture": case["base"].split("/")[1],
                    "status": result["status"],
                    "statusOk": status_ok,
                    "findingsOk": findings_ok,
                    "rules": rules,
                    "risk": result["risk"]["score"],
                    "level": result["risk"]["level"],
                    "B": row_b,
                    "A": row_a,
                }
            )
    splits = sorted({c["split"] for c in cases})
    statuses = [c["status"] for c in cases]
    report = {
        "analysisVersion": ANALYSIS_VERSION,
        "commit": git_commit(),
        "statuses": {s: statuses.count(s) for s in sorted(set(statuses))},
        "dataset": {
            "sha256": dataset_hash(),
            "cases": len(cases),
            "bySplit": {s: sum(c["split"] == s for c in cases) for s in splits},
            "fixtures": sorted({c["fixture"] for c in cases}),
            "labelledBy": "hand-written; inventory-service and billing-service from benchmark/labeling/",
        },
        "config": {"maxDepth": limits.max_depth, "jobs": args.jobs},
        "baselines": {"A": totals(rows_a), "B": totals(rows_b), "C": "see run_llm.py"},
        "bySplit": {
            s: {
                "A": totals([r for r, c in zip(rows_a, cases, strict=True) if c["split"] == s]),
                "B": totals([r for r, c in zip(rows_b, cases, strict=True) if c["split"] == s]),
            }
            for s in splits
        },
        "latencyMs": {
            "p50": round(statistics.median(latencies)),
            "p95": round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)]),
            "note": "head index + analysis per case, local machine, JVM start included",
        },
        "cases": cases,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"cases={len(cases)} {report['dataset']['bySplit']} depth={limits.max_depth}")
    for name, group in [("all", report["baselines"])] + [(s, report["bySplit"][s]) for s in splits]:
        print(f"[{name}] {'metric':<12}{'A P/R':>14}{'B P/R':>14}")
        for metric in METRICS:
            a, b = group["A"][metric], group["B"][metric]
            print(
                f"      {metric:<12}{a['precision']:>7.2f}/{a['recall']:<6.2f}"
                f"{b['precision']:>7.2f}/{b['recall']:<6.2f}"
            )
    for c in cases:
        misses = {m: c["B"][m]["missed"] or None for m in METRICS}
        extras = {m: c["B"][m]["extra"] or None for m in METRICS}
        flag = "" if c["statusOk"] and c["findingsOk"] else "  <-- status/finding mismatch"
        print(f"- [{c['split']}] {c['id']}: {c['status']} risk={c['risk']} {c['level']}{flag}")
        for m in METRICS:
            if misses[m] or extras[m]:
                print(f"    {m}: missed={misses[m]} extra={extras[m]}")
    print(f"latency p50={report['latencyMs']['p50']}ms p95={report['latencyMs']['p95']}ms")
    ok = all(c["statusOk"] and c["findingsOk"] for c in cases)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
