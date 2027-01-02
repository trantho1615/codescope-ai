"""Turns a hand-written dependency model into the ground truth of benchmark cases.

A model lists `caller -> callees` edges under short aliases. Labels are the unbounded reverse closure of the
changed symbols, so the analyzer's depth limit and indexer gaps are measured, not hidden.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

CASES = Path(__file__).resolve().parents[1] / "cases"


@dataclass(frozen=True)
class Model:
    base: str
    split: str
    keys: dict[str, str]
    tests: set[str]
    entrypoints: set[str]
    edges: dict[str, list[str]]
    deleted: dict[str, list[str]] = field(default_factory=dict)
    absent: dict[str, list[str]] = field(default_factory=dict)  # rules that must not fire, per case


def label(model: Model, changed: list[str], extra_seeds: list[str], extra_edges: dict) -> dict:
    edges = {caller: list(callees) for caller, callees in model.edges.items()}
    for caller, callees in extra_edges.items():
        edges.setdefault(caller, []).extend(callees)
    callers: dict[str, set[str]] = {}
    for caller, callees in edges.items():
        for callee in callees:
            callers.setdefault(callee, set()).add(caller)
    reached, stack = set(), list(changed) + list(extra_seeds)
    while stack:
        current = stack.pop()
        for caller in callers.get(current, ()):
            if caller not in reached:
                reached.add(caller)
                stack.append(caller)
    seeds = set(changed)
    impacted = {s for s in reached | set(extra_seeds) if s not in seeds and s not in model.tests}
    tests = {s for s in reached | seeds if s in model.tests}
    entry = {s for s in impacted | seeds if s in model.entrypoints}
    return {
        "changed": sorted(model.keys[s] for s in changed),
        "impacted": sorted(model.keys[s] for s in impacted),
        "entrypoints": sorted(model.keys[s] for s in entry),
        "tests": sorted(model.keys[s] for s in tests),
    }


def write_cases(model: Model, specs: dict) -> None:
    """specs: id -> (description, changed, extra truth seeds such as field readers, extra head edges, status,
    required findings)."""
    for case_id, (description, changed, extra_seeds, extra_edges, status, findings) in specs.items():
        case = {
            "id": case_id,
            "description": description,
            "base": model.base,
            "split": model.split,
            "deleted": model.deleted.get(case_id, []),
            "expected": {
                **label(model, changed, extra_seeds, extra_edges),
                "status": status,
                "findings": findings,
            },
        }
        if case_id in model.absent:
            case["expected"]["absentFindings"] = model.absent[case_id]
        path = CASES / case_id / "case.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(specs)} cases")
