"""Analysis pipeline: index artifacts -> symbol diff -> graph -> bounded impact -> rules -> score -> LLM."""

import time
from pathlib import Path

from app import tracing
from app.config import AnalysisLimits
from app.contracts import schemas
from app.execution.executor import SKIP_REASON, TestExecutor, execute
from app.graph.diff import diff_artifacts
from app.graph.impact import CodeGraph, ImpactResult, build_graph, reverse_impact
from app.indexing.indexer import run_indexer
from app.llm import explain as llm
from app.llm.base import LlmProvider
from app.risk import rules
from app.risk.scoring import SEVERITY_WEIGHT, ScoreInputs, score

ANALYSIS_VERSION = "codescope-analysis-0.6.0"
# Array limits of the result contract.
MAX_CHANGES, MAX_EDGES, MAX_FINDINGS, MAX_TESTS = 5000, 20_000, 200, 2000
__all__ = ["ANALYSIS_VERSION", "SKIP_REASON", "analyze_artifacts", "analyze_snapshots", "failed_result"]


def analyze_snapshots(
    base_dir: Path,
    head_dir: Path,
    work_dir: Path,
    *,
    event_id: str,
    indexer_jar: Path,
    java: str,
    limits: AnalysisLimits,
    provider: LlmProvider | None = None,
    test_executor: TestExecutor | None = None,
    max_tests: int = 20,
) -> dict:
    artifacts = []
    for side, directory in (("base", base_dir), ("head", head_dir)):
        with tracing.span(f"index {side}") as current:
            artifact = run_indexer(
                directory,
                work_dir / f"{side}-index.json",
                jar=indexer_jar,
                java=java,
                timeout_s=limits.indexer_timeout_s,
            )
            current.set_attribute("codescope.symbols", len(artifact["symbols"]))
            artifacts.append(artifact)
    with tracing.span("analyze impact") as current:
        result = analyze_artifacts(
            *artifacts,
            event_id=event_id,
            limits=limits,
            provider=provider,
            test_executor=test_executor,
            max_tests=max_tests,
        )
        current.set_attribute("codescope.changes", len(result["changes"]))
        current.set_attribute("codescope.nodes", len(result["nodes"]))
        return result


def _node_type(graph: CodeGraph, key: str) -> str:
    symbol = graph.symbols[key]
    if symbol.get("isTest"):
        return "TEST"
    if symbol.get("entrypoint"):
        return "ENTRYPOINT"
    return "CLASS" if symbol["kind"] == "CLASS" else "METHOD"


def _nodes(graph: CodeGraph, impact: ImpactResult, changed: dict, limit: int) -> tuple[list, bool]:
    reached = sorted(impact.all_reached().items(), key=lambda kv: (kv[1].depth, kv[0]))
    nodes = []
    for key, reach in reached[:limit]:
        symbol = graph.symbols[key]
        nodes.append(
            {
                "symbolKey": key,
                "nodeType": _node_type(graph, key),
                "filePath": symbol["file"],
                "metadata": {
                    "kind": symbol["kind"],
                    "depth": reach.depth,
                    "resolution": reach.resolution,
                    "changeType": changed.get(key),
                    "signature": symbol["signature"][:500],
                    "startLine": symbol["startLine"],
                    "endLine": symbol["endLine"],
                    "visibility": symbol["visibility"],
                    "entrypoint": symbol.get("entrypoint"),
                    "parent": reach.parent,
                },
            }
        )
    return nodes, len(reached) > limit


def _edges(graph: CodeGraph, keys: set[str]) -> list[dict]:
    """One edge per (source, target, type); field accesses between the same pair are listed in metadata."""
    merged: dict[tuple[str, str, str], dict] = {}
    for edge in sorted(
        graph.edges.values(), key=lambda e: (e.source, e.target, e.edge_type, e.via, e.detail or "")
    ):
        if edge.source in keys and edge.target in keys:
            edge_type = "TESTS" if graph.is_test(edge.source) else edge.edge_type
            out = merged.setdefault(
                (edge.source, edge.target, edge_type),
                {
                    "source": edge.source,
                    "target": edge.target,
                    "edgeType": edge_type,
                    "resolutionStatus": edge.resolution,
                    "metadata": {"via": edge.via},
                },
            )
            if edge.via == "field":
                out["metadata"].setdefault("fields", []).append(edge.detail)
    return list(merged.values())


def analyze_artifacts(
    base: dict,
    head: dict,
    *,
    event_id: str,
    limits: AnalysisLimits,
    provider: LlmProvider | None = None,
    test_executor: TestExecutor | None = None,
    max_tests: int = 20,
) -> dict:
    started = time.monotonic()
    diff = diff_artifacts(base, head)
    deleted = {c.key for c in diff.changes if c.change_type == "DELETE"}
    graph = build_graph(head, base, deleted)
    seeds = [c.key for c in diff.changes]
    impact = reverse_impact(
        graph, seeds, limits.max_depth, limits.max_impacted_nodes, diff.changed_fields, diff.field_only
    )
    covered = rules.regression_candidates(diff, graph)
    # Candidates first: only their coverage is scored, and the number of evaluated symbols is capped.
    production_seeds = list(
        dict.fromkeys(
            [c.key for c in covered] + [c.key for c in diff.production_changes() if c.kind != "CLASS"]
        )
    )
    coverage = rules.tests_by_seed(graph, production_seeds, limits.max_depth)

    findings = (
        rules.public_api_rule(diff, graph)
        + rules.entrypoint_rule(diff, graph, impact)
        + rules.wide_impact_rule(impact, limits.max_depth)
        + rules.missing_tests_rule(diff, graph, coverage, limits.max_depth)
        + rules.interface_method_rule(diff, graph)
        + rules.unparsed_rule(diff)
        + rules.unresolved_rule(diff, graph)
    )

    related = {t: r for t, r in impact.tests.items() if t not in deleted}  # a deleted test cannot run
    selected: dict[str, set[str]] = {t: set() for t in related}
    for seed, tests in coverage.items():
        for test in tests:
            selected.setdefault(test, set()).add(seed)
    for test, reach in related.items():
        if not selected[test]:
            selected[test].add(reach.origin)
    depth = {t: r.depth for t, r in related.items()}
    base_tests = {s["key"] for s in base["symbols"] if s.get("isTest")}
    execution = execute(test_executor, selected, depth, base_tests, max_tests)
    tests = execution.entries
    findings += rules.test_execution_rule(tests, execution.verdicts, graph)

    partial = bool(diff.unparsed_files) or not base["complete"] or not head["complete"]
    reached_entrypoints = rules.reached_entrypoints(graph, impact)
    production = diff.production_changes()
    covered = [c for c in covered if c.key in coverage]
    fraction = (sum(1 for c in covered if coverage[c.key]) / len(covered)) if covered else None
    passing = {e["testIdentifier"] for e in tests if e["status"] == "PASS"}
    passed_fraction = sum(1 for c in covered if coverage[c.key] & passing) / len(covered) if covered else None
    verdicts = set(execution.verdicts.values())
    risk = score(
        ScoreInputs(
            impacted=len(impact.impacted),
            entrypoints=len(reached_entrypoints),
            changed_production=len(production),
            signature_changes=len(rules.signature_changes(diff, graph)),
            covered_fraction=fraction,
            severities=[f["severity"] for f in findings],
            partial=partial,
            passed_fraction=passed_fraction,
            regression="REGRESSION" in verdicts,
            new_failing="NEW_FAILING" in verdicts,
            all_executed=execution.all_executed,
        )
    )

    warnings = list(dict.fromkeys(base["warnings"] + head["warnings"] + execution.warnings))
    if len(production_seeds) > len(coverage):
        warnings.append("TEST_COVERAGE_TRUNCATED")
    llm_invocations = []
    if provider is not None and production:
        paths = [impact.path_to(k) for k in sorted(impact.impacted)]
        context, shortened = llm.build_context(
            production, paths, findings, sorted(selected), getattr(provider, "max_context_chars", 60_000)
        )
        if shortened:
            warnings.append("LLM_CONTEXT_SHORTENED")
        with tracing.span("explain with model", kind=tracing.CLIENT) as current:
            llm_findings, call = llm.explain(provider, context)
            if call is not None:
                current.set_attribute("gen_ai.request.model", call.model_id)
                current.set_attribute("codescope.outcome", call.status)
                if call.status != "SUCCEEDED":
                    tracing.fail(current, call.error_code or call.status)
        findings += llm_findings
        if call is not None:
            llm_invocations.append(call.invocation())
            if call.status != "SUCCEEDED":
                warnings.append("_".join(filter(None, ("LLM", call.status, call.error_code))))

    changed = {c.key: c.change_type for c in diff.changes}
    nodes, nodes_truncated = _nodes(graph, impact, changed, limits.max_result_nodes)
    if nodes_truncated:
        warnings.append("RESULT_NODES_TRUNCATED")
    if impact.truncated:
        warnings.append("IMPACT_TRAVERSAL_TRUNCATED")
    changes = [
        {
            "filePath": c.file,
            "changeType": c.change_type,
            "symbolKey": c.key,
            "symbolType": c.kind,
            "oldSignature": c.old_signature,
            "newSignature": c.new_signature,
            "startLine": c.start_line,
            "endLine": c.end_line,
            "resolutionStatus": "RESOLVED" if c.key_resolved else "UNRESOLVED",
        }
        for c in diff.changes
    ] + [
        {
            "filePath": path,
            "changeType": "MODIFY",
            "symbolKey": None,
            "symbolType": None,
            "oldSignature": None,
            "newSignature": None,
            "startLine": None,
            "endLine": None,
            "resolutionStatus": "UNPARSED",
        }
        for path in diff.unparsed_files
    ]

    edges = _edges(graph, {n["symbolKey"] for n in nodes})
    if len(findings) > MAX_FINDINGS:
        # Executed evidence first, then severity; the sort is stable, so equal findings keep their order.
        findings.sort(
            key=lambda f: (f["verificationStatus"] != "TEST_SUPPORTED", -SEVERITY_WEIGHT[f["severity"]])
        )
    truncated = impact.truncated or nodes_truncated
    for name, items, limit in (
        ("CHANGES", changes, MAX_CHANGES),
        ("EDGES", edges, MAX_EDGES),
        ("FINDINGS", findings, MAX_FINDINGS),
        ("TESTS", tests, MAX_TESTS),
    ):
        if len(items) > limit:
            truncated = True
            warnings.append(f"{name}_TRUNCATED")

    result = {
        "schemaVersion": 1,
        "eventId": event_id,
        "status": "PARTIAL" if partial or impact.truncated else "COMPLETED",
        "errorCode": None,
        "analysisVersion": ANALYSIS_VERSION,
        "risk": risk,
        "summary": {
            "changedSymbols": len(diff.changes),
            "potentiallyImpactedSymbols": len(impact.impacted),
            "impactedEntrypoints": len(reached_entrypoints),
            "relatedTests": len(tests),
            "unresolvedReferences": graph.ambiguous_references,
            "unparsedFiles": len(diff.unparsed_files),
            "truncated": truncated,
            "durationMs": int((time.monotonic() - started) * 1000),
        },
        "changes": changes[:MAX_CHANGES],
        "nodes": nodes,
        "edges": edges[:MAX_EDGES],
        "findings": findings[:MAX_FINDINGS],
        "tests": tests[:MAX_TESTS],
        "llmInvocations": llm_invocations,
        "warnings": warnings[:100],
    }
    schemas.validator(schemas.RESULT).validate(result)
    return result


def failed_result(event_id: str, error_code: str) -> dict:
    result = {
        "schemaVersion": 1,
        "eventId": event_id,
        "status": "FAILED",
        "errorCode": error_code,
        "analysisVersion": ANALYSIS_VERSION,
        "risk": None,
        "summary": {
            "changedSymbols": 0,
            "potentiallyImpactedSymbols": 0,
            "impactedEntrypoints": 0,
            "relatedTests": 0,
            "unresolvedReferences": 0,
            "unparsedFiles": 0,
            "truncated": False,
            "durationMs": 0,
        },
        "changes": [],
        "nodes": [],
        "edges": [],
        "findings": [],
        "tests": [],
        "llmInvocations": [],
        "warnings": [],
    }
    schemas.validator(schemas.RESULT).validate(result)
    return result
