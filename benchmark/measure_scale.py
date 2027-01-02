"""Latency of a small pull request on a repository at the size limit of the specification (section 9.3).

Builds a ~50,000-line Java repository by repeating this project's backend and indexer sources under renamed
packages, changes 10 files in the head snapshot, and times index(base) + index(head) + analysis, as the worker
does. Timings are machine-specific; the code is real but repeated, so the graph shape is not representative.

Usage: python benchmark/measure_scale.py [--lines 50000] [--runs 3]
"""

import argparse
import re
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analyzer"))

from app.config import AnalysisLimits  # noqa: E402
from app.pipeline import analyze_snapshots  # noqa: E402

SOURCES = [ROOT / "backend/src/main/java", ROOT / "java-indexer/src/main/java"]
CHANGED_FILES = 10


def build(target: Path, lines: int) -> tuple[int, list[Path]]:
    total, copy, first = 0, 0, []
    while total < lines:
        for root in SOURCES:
            for source in sorted(root.rglob("*.java")):
                text = re.sub(r"\bai\.codescope\b", f"ai.codescope{copy}", source.read_text(encoding="utf-8"))
                relative = Path(str(source.relative_to(root)).replace("codescope", f"codescope{copy}", 1))
                out = target / "src/main/java" / relative
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(text, encoding="utf-8", newline="\n")
                total += text.count("\n")
                if copy == 0:
                    first.append(out)
        copy += 1
    return total, first


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lines", type=int, default=50_000)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        total, files = build(work / "base", args.lines)
        shutil.copytree(work / "base", work / "head")
        changed = 0
        for file in files:
            path = work / "head" / file.relative_to(work / "base")
            text = path.read_text(encoding="utf-8")
            edited = re.sub(r"(\n {8})return ", r"\1assert true;\1return ", text, count=1)
            if edited != text and changed < CHANGED_FILES:
                path.write_text(edited, encoding="utf-8", newline="\n")
                changed += 1
        seconds = []
        for _ in range(args.runs):
            started = time.monotonic()
            result = analyze_snapshots(
                work / "base",
                work / "head",
                work,
                event_id="00000000-0000-4000-8000-000000000000",
                indexer_jar=ROOT / "java-indexer/target/java-indexer.jar",
                java="java",
                limits=AnalysisLimits(),
            )
            seconds.append(time.monotonic() - started)
        print(
            f"lines={total} files={sum(1 for _ in (work / 'base').rglob('*.java'))} changedFiles={changed} "
            f"changedSymbols={len(result['changes'])} "
            f"impacted={result['summary']['potentiallyImpactedSymbols']} "
            f"status={result['status']} warnings={result['warnings']}"
        )
        print(f"seconds median={statistics.median(seconds):.1f} max={max(seconds):.1f} runs={args.runs}")


if __name__ == "__main__":
    main()
