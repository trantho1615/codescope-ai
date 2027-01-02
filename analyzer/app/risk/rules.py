"""Deterministic risk rules. Every finding carries machine-checkable evidence and stated limitations."""

from app.graph.diff import DiffResult, SymbolChange
from app.graph.impact import CodeGraph, ImpactResult, reverse_impact

WIDE_IMPACT_MEDIUM = 10
WIDE_IMPACT_HIGH = 25
MAX_LISTED = 20


def _finding(
    rule_id, title, description, severity, confidence, verification, evidence, file=None, start=None, end=None
):
    return {
        "ruleId": rule_id,
        "title": title[:300],
        "description": description[:4000],
        "severity": severity,
        "confidenceLabel": confidence,
        "verificationStatus": verification,
        "filePath": file,
        "lineStart": start,
        "lineEnd": end,
        "source": "RULE",
        "evidence": evidence,
    }


def _owner_and_name(key: str) -> tuple[str, str]:
    owner, rest = key.split("#", 1)
    return owner, rest.split("(", 1)[0]


def _short(key: str) -> str:
    owner, _, member = key.partition("#")
    simple = owner.rsplit(".", 1)[-1]
    return f"{simple}#{member}" if member else simple


def _path_evidence(impact: ImpactResult, key: str) -> dict:
    path = impact.path_to(key)
    reached = impact.all_reached()
    edges = []
    for node in path[1:]:
        edge = reached[node].edge
        if edge:
            edges.append(
                {"source": edge.source, "target": edge.target, "via": edge.via, "resolution": edge.resolution}
            )
    return {
        "evidenceType": "GRAPH_PATH",
        "sourceRef": " <- ".join(path)[:2000],
        "payload": {"path": path, "edges": edges, "depth": reached[key].depth},
    }


def signature_changes(diff: DiffResult) -> list[tuple[SymbolChange | None, SymbolChange]]:
    """(old, new) pairs: same owner+name deleted/added, or same key with a different declaration."""
    production = [c for c in diff.production_changes() if c.kind in ("METHOD", "CONSTRUCTOR")]
    added = {}
    for c in production:
        if c.change_type == "ADD":
            added.setdefault(_owner_and_name(c.key), []).append(c)
    pairs = []
    for c in production:
        if c.change_type == "DELETE":
            matches = added.get(_owner_and_name(c.key), [])
            pairs.append((c, matches[0] if len(matches) == 1 else None))
        elif c.change_type == "MODIFY" and c.old_signature != c.new_signature:
            pairs.append((c, c))
    return [(old, new) for old, new in pairs if old.visibility in ("PUBLIC", "PROTECTED")]


def public_api_rule(diff: DiffResult, graph: CodeGraph) -> list[dict]:
    findings = []
    for old, new in signature_changes(diff):
        callers = sorted({e.source for e in graph.reverse.get(old.key, []) if e.via == "call"})
        owner, name = _owner_and_name(old.key)
        outside = [c for c in callers if not c.startswith(owner + "#")]
        removed = new is None
        verb = "removed" if removed else "changed signature"
        description = (
            f"{_short(old.key)} {verb}. In-repository resolved callers: {len(callers)} "
            f"({len(outside)} outside {owner.rsplit('.', 1)[-1]}). Callers outside this repository "
            "are not visible to static analysis."
        )
        findings.append(
            _finding(
                "PUBLIC_API_SIGNATURE_CHANGED",
                f"Public API {verb}: {_short(old.key)}",
                description,
                "HIGH" if outside else "MEDIUM",
                "HIGH" if old.key_resolved else "MEDIUM",
                "STATIC_SUPPORTED",
                [
                    {
                        "evidenceType": "DIFF",
                        "sourceRef": old.file,
                        "payload": {
                            "oldKey": old.key,
                            "newKey": None if removed else new.key,
                            "oldSignature": old.old_signature,
                            "newSignature": None if removed else new.new_signature,
                        },
                    },
                    {
                        "evidenceType": "STATIC_RULE",
                        "sourceRef": "PUBLIC_API_SIGNATURE_CHANGED",
                        "payload": {"callers": callers[:MAX_LISTED], "callerCount": len(callers)},
                    },
                ],
                file=(new or old).file,
                start=(new or old).start_line,
                end=(new or old).end_line,
            )
        )
    return findings


def entrypoint_rule(graph: CodeGraph, impact: ImpactResult) -> list[dict]:
    findings = []
    reached = {**impact.seeds, **impact.impacted}
    for key in sorted(k for k in reached if graph.symbols.get(k, {}).get("entrypoint")):
        entry = graph.symbols[key]["entrypoint"]
        reach = reached[key]
        resolved = reach.resolution == "RESOLVED"
        route = f"{entry['httpMethod']} {entry['path'] or '<dynamic path>'}"
        changed_directly = key in impact.seeds
        description = (
            f"HTTP endpoint {route} is {'changed directly' if changed_directly else 'reachable'} "
            f"from changed code ({reach.calls} call(s) away, {'resolved' if resolved else 'possible'} path). "
            "Reachability does not prove a behavioural change."
        )
        symbol = graph.symbols[key]
        findings.append(
            _finding(
                "ENTRYPOINT_IMPACTED",
                f"Endpoint potentially affected: {route}",
                description,
                "MEDIUM",
                "HIGH" if resolved else "MEDIUM",
                "STATIC_SUPPORTED" if resolved else "HYPOTHESIS",
                [_path_evidence(impact, key)],
                file=symbol["file"],
                start=symbol["startLine"],
                end=symbol["endLine"],
            )
        )
    return findings


def wide_impact_rule(impact: ImpactResult, max_depth: int) -> list[dict]:
    count = len(impact.impacted)
    if count < WIDE_IMPACT_MEDIUM:
        return []
    return [
        _finding(
            "WIDE_IMPACT",
            f"Wide potential impact: {count} symbols",
            f"{count} production symbols are reachable backwards from the change within {max_depth} calls"
            f"{' (traversal truncated)' if impact.truncated else ''}.",
            "HIGH" if count >= WIDE_IMPACT_HIGH else "MEDIUM",
            "MEDIUM",
            "STATIC_SUPPORTED",
            [
                {
                    "evidenceType": "STATIC_RULE",
                    "sourceRef": "WIDE_IMPACT",
                    "payload": {
                        "impacted": count,
                        "thresholds": [WIDE_IMPACT_MEDIUM, WIDE_IMPACT_HIGH],
                        "sample": sorted(impact.impacted)[:MAX_LISTED],
                    },
                }
            ],
        )
    ]


def tests_by_seed(graph: CodeGraph, seeds: list[str], max_depth: int) -> dict[str, set[str]]:
    return {s: set(reverse_impact(graph, [s], max_depth).tests) - {s} for s in seeds[:200]}


def regression_candidates(diff: DiffResult, graph: CodeGraph) -> list[SymbolChange]:
    """Changed production members that can alter existing behaviour: modified ones, and added ones
    that already have callers. New code nobody calls cannot regress existing paths."""
    return [
        c
        for c in diff.production_changes()
        if c.kind != "CLASS"
        and (c.change_type == "MODIFY" or (c.change_type == "ADD" and graph.reverse.get(c.key)))
    ]


def missing_tests_rule(
    diff: DiffResult, graph: CodeGraph, coverage: dict[str, set[str]], max_depth: int
) -> list[dict]:
    uncovered = [c for c in regression_candidates(diff, graph) if not coverage.get(c.key)]
    if not uncovered:
        return []
    public = any(c.visibility in ("PUBLIC", "PROTECTED") for c in uncovered)
    names = ", ".join(_short(c.key) for c in uncovered[:MAX_LISTED])
    return [
        _finding(
            "NO_RELATED_TESTS_DISCOVERED",
            f"No related test discovered for {len(uncovered)} changed symbol(s)",
            f"No test method reaches {names} within {max_depth} calls. This is not evidence that no test "
            "exercises them: reflection, runtime wiring, integration tests and the depth bound can "
            "hide coverage.",
            "MEDIUM" if public else "LOW",
            "MEDIUM",
            "STATIC_SUPPORTED",
            [
                {
                    "evidenceType": "STATIC_RULE",
                    "sourceRef": "NO_RELATED_TESTS_DISCOVERED",
                    "payload": {"symbols": [c.key for c in uncovered[:MAX_LISTED]], "maxDepth": max_depth},
                }
            ],
            file=uncovered[0].file,
            start=uncovered[0].start_line,
            end=uncovered[0].end_line,
        )
    ]


def interface_method_rule(diff: DiffResult, graph: CodeGraph) -> list[dict]:
    """A new abstract method on an existing public interface breaks implementors outside the repository."""
    new_types = {c.key for c in diff.changes if c.kind == "CLASS" and c.change_type == "ADD"}
    findings = []
    for c in diff.production_changes():
        if c.change_type != "ADD" or c.kind != "METHOD":
            continue
        owner_key = c.key.split("#", 1)[0]
        owner = graph.symbols.get(owner_key, {})
        signature = c.new_signature or ""
        if (
            owner_key in new_types  # nobody can implement it yet
            or c.visibility == "PRIVATE"
            or " interface " not in f" {owner.get('signature', '')} "
            or owner.get("visibility") != "PUBLIC"
            or "default " in signature
            or "static " in signature
        ):
            continue
        findings.append(
            _finding(
                "INTERFACE_METHOD_ADDED",
                f"Abstract method added to public interface: {_short(c.key)}",
                "Every implementation must now provide this method. Implementations inside this "
                "repository are linked by the indexer; implementations in other repositories are not "
                "visible and would fail to compile.",
                "MEDIUM",
                "HIGH",
                "STATIC_SUPPORTED",
                [
                    {
                        "evidenceType": "DIFF",
                        "sourceRef": c.file,
                        "payload": {
                            "newKey": c.key,
                            "newSignature": signature,
                            "interfaceSignature": owner.get("signature"),
                        },
                    }
                ],
                file=c.file,
                start=c.start_line,
                end=c.end_line,
            )
        )
    return findings


def unparsed_rule(diff: DiffResult) -> list[dict]:
    if not diff.unparsed_files:
        return []
    return [
        _finding(
            "UNPARSED_FILES",
            f"{len(diff.unparsed_files)} file(s) could not be parsed",
            "Symbols in these files were excluded from the diff and graph; the result is partial.",
            "MEDIUM",
            "HIGH",
            "UNKNOWN",
            [
                {
                    "evidenceType": "STATIC_RULE",
                    "sourceRef": "UNPARSED_FILES",
                    "payload": {"files": diff.unparsed_files[:MAX_LISTED]},
                }
            ],
            file=diff.unparsed_files[0],
        )
    ]


def unresolved_rule(diff: DiffResult, graph: CodeGraph) -> list[dict]:
    unresolved = [c.key for c in diff.changes if not c.key_resolved]
    if not unresolved and graph.ambiguous_references == 0:
        return []
    return [
        _finding(
            "UNRESOLVED_REFERENCES",
            "Some references could not be resolved precisely",
            f"{len(unresolved)} changed symbol key(s) use source-spelled types and "
            f"{graph.ambiguous_references} call(s) matched too many candidates. Impact may be incomplete.",
            "INFO",
            "MEDIUM",
            "UNKNOWN",
            [
                {
                    "evidenceType": "STATIC_RULE",
                    "sourceRef": "UNRESOLVED_REFERENCES",
                    "payload": {
                        "unresolvedKeys": unresolved[:MAX_LISTED],
                        "ambiguousReferences": graph.ambiguous_references,
                    },
                }
            ],
        )
    ]


def test_execution_rule(tests: list[dict], verdicts: dict[str, str], graph: CodeGraph) -> list[dict]:
    """Findings from executed tests (ADR 0009). Only a base-PASS/head-FAIL pair is TEST_SUPPORTED: a failing
    test alone does not prove that this change caused it (spec §6.7)."""
    findings = []
    for entry in tests:
        verdict = verdicts.get(entry["testIdentifier"])
        if verdict not in ("REGRESSION", "NEW_FAILING"):
            continue
        test = entry["testIdentifier"]
        symbol = graph.symbols.get(test, {})
        changed = entry["selectedBecause"]
        names = ", ".join(_short(k) for k in changed[:MAX_LISTED])
        payload = {
            "test": test,
            "status": entry["status"],
            "baseline": entry.get("baseline"),
            "changedSymbols": changed,
            "durationMs": entry.get("durationMs"),
            "runnerImageDigest": entry.get("runnerImageDigest"),
            "failure": entry["reason"],
        }
        evidence = [{"evidenceType": "TEST_RESULT", "sourceRef": test, "payload": payload}]
        if verdict == "REGRESSION":
            finding = _finding(
                "TEST_REGRESSION",
                f"Test regression: {_short(test)} passes on the base and fails with this change",
                f"{_short(test)} was selected because it reaches {names}. It passed on the base commit and "
                "fails on the head commit in the same isolated sandbox image, so the failure is traceable to "
                "this change. A flaky test could still produce this pattern; tests are not retried.",
                "HIGH",
                "HIGH",
                "TEST_SUPPORTED",
                evidence,
                file=symbol.get("file"),
                start=symbol.get("startLine"),
                end=symbol.get("endLine"),
            )
        else:
            finding = _finding(
                "NEW_TEST_FAILING",
                f"New test fails: {_short(test)}",
                f"{_short(test)} does not exist on the base commit and fails on the head commit. There is no "
                "baseline to compare with, so this shows a failing test, not a proven regression.",
                "MEDIUM",
                "MEDIUM",
                "STATIC_SUPPORTED",
                evidence,
                file=symbol.get("file"),
                start=symbol.get("startLine"),
                end=symbol.get("endLine"),
            )
        findings.append(finding)
    return findings
