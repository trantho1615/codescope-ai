"""Call/dependency graph and bounded reverse BFS for potential impact.

Edges point caller -> callee. Impact walks edges backwards from changed symbols. "Potentially impacted"
never means "broken": it means a resolved or possible dependency path exists within the depth bound.
"""

from collections import defaultdict, deque
from dataclasses import dataclass, field

MAX_NAME_CANDIDATES = 3


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    edge_type: str  # CALLS | DEPENDS_ON
    resolution: str  # RESOLVED | POSSIBLE
    via: str  # call | type-level | field | override | name-arity
    detail: str | None = None  # field name for via=field


@dataclass
class CodeGraph:
    symbols: dict[str, dict]
    test_source: set[str]
    edges: dict[tuple[str, str, str, str | None], Edge] = field(default_factory=dict)
    reverse: dict[str, list[Edge]] = field(default_factory=lambda: defaultdict(list))
    ambiguous_references: int = 0
    unmatched_references: int = 0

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
    for call in artifact["calls"]:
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
    return edges, ambiguous, unmatched


def build_graph(head: dict, base: dict, deleted: set[str]) -> CodeGraph:
    """Head graph plus base-only edges into deleted symbols, so their former callers are found."""
    symbols = {s["key"]: s for s in head["symbols"]}
    for s in base["symbols"]:
        if s["key"] in deleted:
            symbols.setdefault(s["key"], s)
    test_files = {f["path"] for f in head["files"] + base["files"] if f["testSource"]}
    graph = CodeGraph(symbols, {k for k, s in symbols.items() if s["file"] in test_files})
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
    depth: int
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
    max_depth: int = 3,
    max_nodes: int = 2000,
    changed_fields: dict[str, set[str]] | None = None,
) -> ImpactResult:
    """Field edges are followed only for the fields that changed in a seed class, so adding an unused field
    does not mark every member that reads some other field of the class."""
    changed_fields = changed_fields or {}
    reached: dict[str, Reach] = {}
    queue: deque[str] = deque()
    for seed in sorted(set(seeds)):
        if seed in graph.symbols:
            reached[seed] = Reach(0, "RESOLVED", seed, None, None)
            if not graph.is_test(seed):
                queue.append(seed)
    seed_keys = set(reached)
    truncated = False
    while queue:
        current = queue.popleft()
        here = reached[current]
        if here.depth >= max_depth:
            continue
        for edge in sorted(graph.reverse.get(current, []), key=lambda e: (e.source, e.via)):
            caller = edge.source
            if edge.via == "field" and edge.detail not in changed_fields.get(current, ()):
                continue
            if caller in reached:
                continue  # first (shortest) path wins; also breaks cycles
            if len(reached) >= max_nodes:
                truncated = True
                break
            resolution = "POSSIBLE" if "POSSIBLE" in (edge.resolution, here.resolution) else "RESOLVED"
            reached[caller] = Reach(here.depth + 1, resolution, here.origin, current, edge)
            if not graph.is_test(caller):
                queue.append(caller)
    seeds_out = {k: v for k, v in reached.items() if k in seed_keys}
    tests = {k: v for k, v in reached.items() if graph.is_test(k)}
    impacted = {
        k: v
        for k, v in reached.items()
        if k not in seed_keys and k not in tests and k not in graph.test_source
    }
    return ImpactResult(seeds_out, impacted, tests, truncated)


def entrypoints(graph: CodeGraph, keys: set[str]) -> list[str]:
    return sorted(k for k in keys if graph.symbols.get(k, {}).get("entrypoint"))
