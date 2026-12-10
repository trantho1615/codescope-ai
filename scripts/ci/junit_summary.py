"""Render JUnit XML reports (files or directories) as a Markdown table for $GITHUB_STEP_SUMMARY."""

import sys
import xml.etree.ElementTree as ET  # noqa: S405 - parses our own test reports only
from pathlib import Path


def suites(paths):
    for raw in paths:
        path = Path(raw)
        files = sorted(path.glob("TEST-*.xml")) if path.is_dir() else [path] if path.exists() else []
        for file in files:
            root = ET.parse(file).getroot()  # noqa: S314
            yield from ([root] if root.tag == "testsuite" else root.iter("testsuite"))


def main() -> None:
    title, paths = sys.argv[1], sys.argv[2:]
    rows, totals = [], [0, 0, 0, 0]
    for suite in suites(paths):
        counts = [int(suite.get(k, 0)) for k in ("tests", "failures", "errors", "skipped")]
        totals = [a + b for a, b in zip(totals, counts, strict=True)]
        rows.append((suite.get("name", "?").rsplit(".", 1)[-1], *counts))
    print(
        f"### {title} tests: {totals[0]} run, {totals[1]} failed, {totals[2]} errors, {totals[3]} skipped\n"
    )
    print("| Suite | Tests | Failures | Errors | Skipped |\n|---|---:|---:|---:|---:|")
    for name, *counts in rows:
        print(f"| {name} | " + " | ".join(map(str, counts)) + " |")
    print()


if __name__ == "__main__":
    main()
