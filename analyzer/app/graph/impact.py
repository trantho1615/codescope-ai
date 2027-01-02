"""Call/dependency graph and bounded reverse BFS for potential impact.

Edges point caller -> callee. Impact walks edges backwards from changed symbols. "Potentially impacted"
never means "broken": it means a resolved or possible dependency path exists within the depth bound.

The bound counts calls. Going from an implementation to the supertype method it overrides is the same call
seen through its declared type, so dispatch steps are free (ADR 0010).
"""

import heapq
from collections import defaultdict
from dataclasses import dataclass, field

MAX_NAME_CANDIDATES = 3
# Steps that are not calls in the source, so they do not use up the depth budget.
FREE_STEPS = {"override", "class-level"}
# JUnit runs these around every test of the class, without any call in the source.
LIFECYCLE_ANNOTATIONS = {"BeforeEach", "BeforeAll", "AfterEach", "AfterAll"}


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    edge_type: str  # CALLS | DEPENDS_ON
    resolution: str  # RESOLVED | POSSIBLE
    via: str  # call | type-level | class-level | field | override | name-arity | lifecycle
    detail: str | None = None  # field name for via=field


@dataclass
class CodeGraph:
    symbols: dict[str, dict]
    test_source: set[str]
    edges: dict[tuple[str, str, str, str | None], Edge] = field(default_factory=dict)
    reverse: dict[str, list[Edge]] = field(default_factory=lambda: defaultdict(list))
    ambiguous_references: int = 0
    unmatched_references: int = 0
    deleted: set[str] = field(default_factory=set)  # symbols that exist in the base only

    def add(self, edge: Edge) -> None:
        if edge.source == edge.target:
            return
        key = (edge.source, edge.target, edge.edge_type, edge.detail)
        existing = self.edges.get(key)
        if existing and (existing.resolution == "RESOLVED" or edge.resolution == "POSSIBLE"):
            return
        if existing:
            self.reverse[edge.target].remove(existing)
        self.edges[key] = edge
        self.reverse[edge.target].append(edge)

    def is_test(self, key: str) -> bool:
        return bool(self.symbols.get(key, {}).get("isTest"))


def _with_initialiser_callers(artifact: dict) -> list[dict]:
    """Calls in field initialisers are indexed under the class. They run when an instance is created, so they
    also belong to its explicit constructors and, for a test class, to every test method."""
    runs_initialisers: dict[str, list[str]] = defaultdict(list)
    for s in artifact["symbols"]:
        if s["kind"] == "CONSTRUCTOR" or s["isTest"]:
            runs_initialisers[s["key"].split("#", 1)[0]].append(s["key"])
    extra = [
        {**call, "caller": member}
        for call in artifact["calls"]
        if "#" not in call["caller"] and call["status"] == "RESOLVED"
        for member in runs_initialisers.get(call["caller"], ())
    ]
    return artifact["calls"] + extra


def _lifecycle_edges(artifact: dict) -> list[Edge]:
    tests: dict[str, list[str]] = defaultdict(list)
    for s in artifact["symbols"]:
        if s["isTest"]:
            tests[s["key"].split("#", 1)[0]].append(s["key"])
    return [
        Edge(test, s["key"], "CALLS", "RESOLVED", "lifecycle")
        for s in artifact["symbols"]
        if LIFECYCLE_ANNOTATIONS & set(s["annotations"]) and "#" in s["key"]
        for test in tests.get(s["key"].split("#", 1)[0], ())
    ]


def _artifact_edges(artifact: dict) -> tuple[list[Edge], int, int]:
    symbols = {s["key"]: s for s in artifact["symbols"]}
    by_name: dict[tuple[str, int], list[str]] = defaultdict(list)
    classes_by_simple: dict[str, list[str]] = defaultdict(list)
    for s in artifact["symbols"]:
        if s["kind"] == "METHOD":
            name = s["key"].split("#", 1)[1].split("(", 1)[0]
            params = s["key"].split("(", 1)[1].rstrip(")")
            by_name[(name, 0 if not params else params.count(",") + 1)].append(s["key"])
        elif s["kind"] == "CLASS":
            classes_by_simple[s["key"].rsplit(".", 1)[-1]].append(s["key"])
    edges: list[Edge] = []
    ambiguous = unmatched = 0
    for call in _with_initialiser_callers(artifact):
        if call["status"] == "RESOLVED" and call.get("reason") == "FIELD_ACCESS":
            edges.append(
                Edge(call["caller"], call["callee"], "DEPENDS_ON", "RESOLVED", "field", call["name"])
            )
            continue
        if call["status"] == "RESOLVED":
            type_level = call.get("reason") == "TYPE_LEVEL"
            edges.append(
                Edge(
                    call["caller"],
                    call["callee"],
                    "DEPENDS_ON" if type_level else "CALLS",
                    "RESOLVED",
                    "type-level" if type_level else "call",
                )
            )
            continue
        name = call["name"]
        if name.startswith("new "):
            candidates, edge_type = classes_by_simple.get(name[4:], []), "DEPENDS_ON"
        else:
            candidates, edge_type = by_name.get((name, call["argCount"]), []), "CALLS"
        if not candidates:
            unmatched += 1  # most often library calls; not counted as project uncertainty
        elif len(candidates) > MAX_NAME_CANDIDATES:
            ambiguous += 1
        else:
            edges.extend(Edge(call["caller"], c, edge_type, "POSSIBLE", "name-arity") for c in candidates)
    for s in artifact["symbols"]:
        for parent in s["overrides"]:
            if parent in symbols:
                # Dynamic dispatch: a call to the supertype method may run this override.
                edges.append(Edge(parent, s["key"], "CALLS", "POSSIBLE", "override"))
        owner = s["key"].split("#", 1)[0]
        if s.get("entrypoint") and owner in symbols:
            # Annotations on the controller class (security, base path) apply to every handler.
            edges.append(Edge(s["key"], owner, "DEPENDS_ON", "POSSIBLE", "class-level"))
    edges.extend(_lifecycle_edges(artifact))
    return edges, ambiguous, unmatched


def build_graph(head: dict, base: dict, deleted: set[str]) -> CodeGraph:
    """Head graph plus base-only edges into deleted symbols, so their former callers are found."""
    symbols = {s["key"]: s for s in head["symbols"]}
    for s in base["symbols"]:
        if s["key"] in deleted:
            symbols.setdefault(s["key"], s)
    test_files = {f["path"] for f in head["files"] + base["files"] if f["testSource"]}
    graph = CodeGraph(symbols, {k for k, s in symbols.items() if s["file"] in test_files})
    graph.deleted = set(deleted)
    head_edges, graph.ambiguous_references, graph.unmatched_references = _artifact_edges(head)
    for edge in head_edges:
        if edge.source in symbols and edge.target in symbols:
            graph.add(edge)
    if deleted:
        base_edges, _, _ = _artifact_edges(base)
        for edge in base_edges:
            if edge.target in deleted and edge.source in symbols:
                graph.add(edge)
    return graph


@dataclass(frozen=True)
class Reach:
    depth: int  # steps on the path, dispatch included
    calls: int  # steps that consume the depth budget
    resolution: str
    origin: str
    parent: str | None
    edge: Edge | None


@dataclass
class ImpactResult:
    seeds: dict[str, Reach]
    impacted: dict[str, Reach]
    tests: dict[str, Reach]
    truncated: bool

    def all_reached(self) -> dict[str, Reach]:
        return {**self.impacted, **self.tests, **self.seeds}

    def path_to(self, key: str) -> list[str]:
        """Changed symbol first, reached symbol last."""
        reached = self.all_reached()
        path, current = [], key
        while current is not None and len(path) < 50:
            path.append(current)
            current = reached[current].parent if current in reached else None
        return list(reversed(path))

    def edges(self) -> list[Edge]:
        return [r.edge for r in self.all_reached().values() if r.edge is not None]


def reverse_impact(
    graph: CodeGraph,
    seeds: list[str],
    max_depth: int = 5,
    max_nodes: int = 2000,
    changed_fields: dict[str, set[str]] | None = None,
    field_only: set[str] | None = None,
) -> ImpactResult:
    """Cheapest path first: fewest calls, then fewest steps. Every node is settled once, which breaks cycles.

    Field edges are followed only for the fields that changed in a seed class, so adding an unused field does
    not mark every member that reads some other field of the class. When a class is known to differ in fields
    only (``field_only``), type-level references to it (construction, record accessors) are not followed.
    Class-level edges lead from a changed controller class to its own handlers and nowhere else."""
    changed_fields = changed_fields or {}
    reached: dict[str, Reach] = {}
    queue: list[tuple[int, int, int, str, Reach]] = []
    pushed = 0  # insertion order breaks ties, so the result is deterministic
    for seed in sorted(set(seeds)):
        if seed in graph.symbols:
            heapq.heappush(queue, (0, 0, pushed, seed, Reach(0, 0, "RESOLVED", seed, None, None)))
            pushed += 1
    seed_keys = {entry[3] for entry in queue}
    truncated = False
    while queue:
        _, _, _, current, here = heapq.heappop(queue)
        if current in reached:
            continue
        if len(reached) >= max_nodes and current not in seed_keys:
            truncated = True
            break
        reached[current] = here
        if graph.is_test(current):
            continue
        for edge in sorted(graph.reverse.get(current, []), key=lambda e: (e.source, e.via)):
            if edge.via == "field" and edge.detail not in changed_fields.get(current, ()):
                continue
            if edge.via == "type-level" and here.depth == 0 and current in (field_only or ()):
                continue
            if edge.via == "class-level" and (here.depth > 0 or current in (field_only or ())):
                continue
            calls = here.calls + (edge.via not in FREE_STEPS)
            if edge.source in reached or calls > max_depth:
                continue
            resolution = "POSSIBLE" if "POSSIBLE" in (edge.resolution, here.resolution) else "RESOLVED"
            reach = Reach(here.depth + 1, calls, resolution, here.origin, current, edge)
            heapq.heappush(queue, (calls, reach.depth, pushed, edge.source, reach))
            pushed += 1
    seeds_out = {k: v for k, v in reached.items() if k in seed_keys}
    tests = {k: v for k, v in reached.items() if graph.is_test(k)}
    impacted = {
        k: v
        for k, v in reached.items()
        if k not in seed_keys and k not in tests and k not in graph.test_source
    }
    return ImpactResult(seeds_out, impacted, tests, truncated)
