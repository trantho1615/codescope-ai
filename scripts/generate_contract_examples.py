"""Regenerates contracts/examples/*.json from the owned fixture using the real indexer + pipeline.

Run after changing the analyzer or contracts: python scripts/generate_contract_examples.py
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analyzer"))

from app.config import AnalysisLimits  # noqa: E402
from app.indexing.source import FixtureSourceProvider, fixture_sha  # noqa: E402
from app.pipeline import analyze_snapshots  # noqa: E402

EVENT_ID = "11111111-1111-4111-8111-111111111111"


def main() -> None:
    provider = FixtureSourceProvider(ROOT / "benchmark/manifest.json")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        base = provider.materialize(fixture_sha("orders-service:base"), work / "base")
        head = provider.materialize(fixture_sha("case:discount-body-change"), work / "head")
        result = analyze_snapshots(
            base,
            head,
            work,
            event_id=EVENT_ID,
            indexer_jar=ROOT / "java-indexer/target/java-indexer.jar",
            java="java",
            limits=AnalysisLimits(),
        )
    result["summary"]["durationMs"] = 0  # keep the example byte-stable
    out = ROOT / "contracts/examples/analysis-result-v1.json"
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out.relative_to(ROOT)}: {len(result['nodes'])} nodes, {len(result['findings'])} findings")


if __name__ == "__main__":
    main()
