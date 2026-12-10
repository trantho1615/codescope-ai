"""Runs the real java-indexer jar on the owned fixture. Skipped when the jar is not built."""

import json
import shutil
from pathlib import Path

import pytest

from app.config import AnalysisLimits
from app.indexing.source import FixtureSourceProvider, fixture_sha
from app.pipeline import analyze_snapshots

ROOT = Path(__file__).resolve().parents[2]
JAR = ROOT / "java-indexer/target/java-indexer.jar"
MANIFEST = ROOT / "benchmark/manifest.json"

pytestmark = pytest.mark.skipif(
    not JAR.exists() or shutil.which("java") is None or not MANIFEST.exists(),
    reason="build java-indexer and run benchmark/run_benchmark.py once (writes the manifest)",
)


def analyze(case_id, tmp_path):
    provider = FixtureSourceProvider(MANIFEST)
    base = provider.materialize(fixture_sha("orders-service:base"), tmp_path / "base")
    head = provider.materialize(fixture_sha(f"case:{case_id}"), tmp_path / "head")
    return analyze_snapshots(
        base,
        head,
        tmp_path,
        event_id="00000000-0000-4000-8000-000000000003",
        indexer_jar=JAR,
        java="java",
        limits=AnalysisLimits(),
    )


def test_discount_change_end_to_end_matches_ground_truth(tmp_path):
    result = analyze("discount-body-change", tmp_path)
    expected = json.loads((ROOT / "benchmark/cases/discount-body-change/case.json").read_text())
    assert result["status"] == "COMPLETED"
    assert sorted(c["symbolKey"] for c in result["changes"]) == expected["expected"]["changed"]
    assert sorted(t["testIdentifier"] for t in result["tests"]) == expected["expected"]["tests"]
    entry = [n["symbolKey"] for n in result["nodes"] if n["nodeType"] == "ENTRYPOINT"]
    assert entry == expected["expected"]["entrypoints"]
    assert all(t["status"] == "SKIPPED" for t in result["tests"])


def test_parse_error_is_partial_without_false_deletions(tmp_path):
    result = analyze("parse-error", tmp_path)
    assert result["status"] == "PARTIAL"
    assert [c["resolutionStatus"] for c in result["changes"]] == ["UNPARSED"]
