"""Deterministic risk rules. Every finding carries machine-checkable evidence and stated limitations."""

import re
from collections.abc import Iterator

from app.graph.diff import DiffResult, SymbolChange
from app.graph.impact import CodeGraph, ImpactResult, reverse_impact

WIDE_IMPACT_MEDIUM = 10
WIDE_IMPACT_HIGH = 25
MAX_LISTED = 20
MAX_COVERAGE_SEEDS = 500

API_VISIBILITY = ("PUBLIC", "PROTECTED")
VISIBILITY_RANK = {"PRIVATE": 0, "PACKAGE": 1, "PROTECTED": 2, "PUBLIC": 3}
MODIFIERS = {
    *("public", "protected", "private", "static", "abstract", "final"),
    *("native", "synchronized", "strictfp", "default"),
}
RECORD_COMPONENTS = re.compile(r"\brecord \w+(?:<[^(]*>)?\((.*)\)")
# Spring Data, Feign and MyBatis generate the implementation, so a new method breaks no implementor.
GENERATED_INTERFACES = {"FeignClient", "HttpExchange", "Mapper", "RepositoryDefinition"}
SPRING_DATA = re.compile(
    r"\b(?:(?:(?:List)?(?:Crud|PagingAndSorting))|Reactive(?:Crud|Sorting|Mongo)|Jpa|Mongo|R2dbc"
    r"|Cassandra|Elasticsearch|Neo4j|Redis)?Repository<"
)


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


def _members_of(type_key: str, key: str) -> bool:
    return key == type_key or key.startswith((type_key + "#", type_key + "."))


def _modifiers(signature: str) -> tuple[set[str], str]:
    """Leading modifiers and the rest of a declaration."""
    words = signature.split()
    count = 0
    while count < len(words) and words[count] in MODIFIERS:
        count += 1
    return set(words[:count]), " ".join(words[count:])


def _record_components(signature: str) -> str | None:
    match = RECORD_COMPONENTS.search(signature)
    return match.group(1) if match else None


def _breaks_callers(c: SymbolChange) -> bool:
    """Whether a modified declaration can break code that uses or overrides it. Widening visibility, adding
    ``synchronized`` or giving an abstract method a body cannot."""
    if VISIBILITY_RANK[c.visibility] < VISIBILITY_RANK[c.old_visibility]:
        return True
    old, new = c.old_signature or "", c.new_signature or ""
    if c.kind == "CLASS":
        return _record_components(old) != _record_components(new)
    (old_modifiers, old_rest), (new_modifiers, new_rest) = _modifiers(old), _modifiers(new)
    return (
        old_rest != new_rest
        or ("static" in old_modifiers) != ("static" in new_modifiers)
        or bool((new_modifiers - old_modifiers) & {"abstract", "final"})
    )


def _with_enclosing(key: str) -> Iterator[str]:
    """The type of ``key`` and every prefix around it, innermost first."""
    key = key.split("#", 1)[0]
    while key:
        yield key
        key = key.rpartition(".")[0]


class _Api:
    """Which types of the base other code could use: public or protected, and so is every type around them."""

    def __init__(self, diff: DiffResult, graph: CodeGraph):
        self.before = {c.key: c.old_visibility for c in diff.changes if c.kind == "CLASS"}
        self.symbols = graph.symbols

    def exposes(self, key: str) -> bool:
        for name in _with_enclosing(key):
            visibility = self.before.get(name) or self.symbols.get(name, {}).get("visibility")
            if visibility and visibility not in API_VISIBILITY:
                return False
        return True


def signature_changes(diff: DiffResult, graph: CodeGraph) -> list[tuple[SymbolChange, SymbolChange | None]]:
    """(old, new) pairs that can break users of the public API: a member removed or redeclared (same owner and
    name), a declaration changed under the same key, or a whole type removed (once, without its members)."""
    production = diff.production_changes()
    api = _Api(diff, graph)
    added: dict[tuple[str, str], list[SymbolChange]] = {}
    for c in production:
        if c.change_type == "ADD" and c.kind != "CLASS":
            added.setdefault(_owner_and_name(c.key), []).append(c)
    gone_types = {c.key for c in production if c.kind == "CLASS" and c.change_type == "DELETE"}

    pairs: list[tuple[SymbolChange, SymbolChange | None]] = []
    for c in production:
        if c.old_visibility not in API_VISIBILITY or not api.exposes(c.key):
            continue
        if c.change_type == "MODIFY":
            if _breaks_callers(c):
                pairs.append((c, c))
        elif not any(t in gone_types and t != c.key for t in _with_enclosing(c.key)):
            matches = added.get(_owner_and_name(c.key), []) if c.kind != "CLASS" else []
            new = matches[0] if len(matches) == 1 else None
            # Without its override the type still has the inherited method.
            if new or "Override" not in graph.symbols.get(c.key, {}).get("annotations", []):
                pairs.append((c, new))
    return pairs


def public_api_rule(diff: DiffResult, graph: CodeGraph) -> list[dict]:
    findings = []
    changed = signature_changes(diff, graph)
    users: dict[str, set[str]] = {old.key: set() for old, _ in changed if old.kind == "CLASS"}
    for target, edges in graph.reverse.items():
        for name in _with_enclosing(target) if users else ():
            if name in users:
                users[name].update(e.source for e in edges if e.via in ("call", "type-level"))
    for old, new in changed:
        owner = old.key.split("#", 1)[0]
        if old.kind == "CLASS":
            sources = users[old.key]
        else:
            sources = {e.source for e in graph.reverse.get(old.key, []) if e.via == "call"}
        callers = sorted(sources - graph.deleted)
        outside = [c for c in callers if not _members_of(owner, c) and c not in graph.test_source]
        removed = new is None
        verb = "removed" if removed else "changed signature"
        what = "type" if removed and old.kind == "CLASS" else "API"
        description = (
            f"{_short(old.key)} {verb}. Resolved callers left in this repository: {len(callers)} "
            f"({len(outside)} in production code outside {owner.rsplit('.', 1)[-1]}). Callers outside this "
            "repository are not visible to static analysis."
        )
        findings.append(
            _finding(
                "PUBLIC_API_SIGNATURE_CHANGED",
                f"Public {what} {verb}: {_short(old.key)}",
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
                # Lines of removed code belong to the base, not to the commit the report is shown on.
                start=None if removed else new.start_line,
                end=None if removed else new.end_line,
            )
        )
    return findings


def _route(entry: dict) -> str:
    return f"{entry['httpMethod']} {entry['path'] or '<dynamic path>'}"


def reached_entrypoints(graph: CodeGraph, impact: ImpactResult) -> list[str]:
    """Changed or impacted production endpoints. Controllers declared in test sources serve no one."""
    return sorted(
        k
        for k in {**impact.seeds, **impact.impacted}
        if graph.symbols.get(k, {}).get("entrypoint") and k not in graph.test_source
    )


def entrypoint_rule(diff: DiffResult, graph: CodeGraph, impact: ImpactResult) -> list[dict]:
    findings = []
    reached = {**impact.seeds, **impact.impacted}
    changes = {c.key: c for c in diff.changes}
    entries = {k: s["entrypoint"] for k, s in graph.symbols.items() if s.get("entrypoint")}
    served_now = {_route(e) for k, e in entries.items() if k not in graph.deleted}
    served_before = {_route(c.old_entrypoint) for c in diff.changes if c.old_entrypoint}
    for key in reached_entrypoints(graph, impact):
        reach, change = reached[key], changes.get(key)
        route = _route(entries[key])
        old_route = _route(change.old_entrypoint) if change and change.old_entrypoint else None
        deleted = key in graph.deleted
        if deleted and route in served_now:
            continue  # the handler was renamed or moved; the one that serves the route now is reported
        resolved = reach.resolution == "RESOLVED"
        if deleted:
            title = f"Endpoint removed: {route}"
            description = f"The handler of {route} no longer exists. Clients that still call it will fail."
        elif change and change.change_type == "ADD" and route not in served_before:
            title = f"Endpoint added: {route}"
            description = f"{route} is new, so no existing client depends on it yet."
        elif old_route and old_route != route:
            title = f"Endpoint route changed: {old_route} -> {route}"
            description = f"Clients that still call {old_route} will no longer reach this handler."
        else:
            title = f"Endpoint potentially affected: {route}"
            description = (
                f"HTTP endpoint {route} is {'changed directly' if key in impact.seeds else 'reachable'} "
                f"from changed code ({reach.calls} call(s) away, {'resolved' if resolved else 'possible'} "
                "path). Reachability does not prove a behavioural change."
            )
        symbol = graph.symbols[key]
        findings.append(
            _finding(
                "ENTRYPOINT_IMPACTED",
                title,
                description,
                "MEDIUM",
                "HIGH" if resolved else "MEDIUM",
                "STATIC_SUPPORTED" if resolved else "HYPOTHESIS",
                [_path_evidence(impact, key)],
                file=symbol["file"],
                start=None if deleted else symbol["startLine"],
                end=None if deleted else symbol["endLine"],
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
    """Tests that reach each seed. A seed missing from the result was not evaluated, which is not the same as
    having no test."""
    return {
        s: {t for t in reverse_impact(graph, [s], max_depth).tests if t != s and t not in graph.deleted}
        for s in seeds[:MAX_COVERAGE_SEEDS]
    }


def _reached_by_existing_code(key: str, added: set[str], graph: CodeGraph) -> bool:
    """Whether production code that is in both snapshots leads to ``key``, through other new code or not."""
    seen, queue = {key}, [key]
    while queue:
        for edge in graph.reverse.get(queue.pop(), []):
            source = edge.source
            if source in seen or source in graph.test_source or source in graph.deleted:
                continue
            if source not in added:
                return True
            seen.add(source)
            queue.append(source)
    return False


def regression_candidates(diff: DiffResult, graph: CodeGraph) -> list[SymbolChange]:
    """Changed production members that can alter existing behaviour: modified or redeclared ones, and added
    ones that existing code now leads to. New code used only by new code or tests cannot regress anything."""
    added = {c.key for c in diff.changes if c.change_type == "ADD"}
    removed = {_owner_and_name(c.key) for c in diff.changes if c.change_type == "DELETE" and "#" in c.key}
    return [
        c
        for c in diff.production_changes()
        if c.kind != "CLASS"
        and (
            c.change_type == "MODIFY"
            or (
                c.change_type == "ADD"
                and (_owner_and_name(c.key) in removed or _reached_by_existing_code(c.key, added, graph))
            )
        )
    ]


def missing_tests_rule(
    diff: DiffResult, graph: CodeGraph, coverage: dict[str, set[str]], max_depth: int
) -> list[dict]:
    uncovered = [c for c in regression_candidates(diff, graph) if coverage.get(c.key) == set()]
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
    api = _Api(diff, graph)
    findings = []
    for c in diff.production_changes():
        if c.change_type != "ADD" or c.kind != "METHOD":
            continue
        owner_key = c.key.split("#", 1)[0]
        owner = graph.symbols.get(owner_key, {})
        owner_signature = owner.get("signature", "")
        signature = c.new_signature or ""
        if (
            owner_key in new_types  # nobody can implement it yet
            or "abstract" not in _modifiers(signature)[0]
            or " interface " not in f" {owner_signature} "
            or "sealed" in owner_signature.split()  # every implementation is in this module
            or GENERATED_INTERFACES & set(owner.get("annotations", []))
            or SPRING_DATA.search(owner_signature.partition(" extends ")[2])
            or not api.exposes(owner_key)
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
                            "interfaceSignature": owner_signature,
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
