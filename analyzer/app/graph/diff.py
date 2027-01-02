"""Symbol-level diff between two index artifacts.

A symbol is MODIFIED when its normalized body hash differs (formatting/comment-only edits do not count) or
when its HTTP route differs, which a class-level mapping can change without touching the method. It is
ADDED/DELETED when its stable key appears/disappears. Symbols in files that failed to parse in either
snapshot are excluded and reported as UNPARSED instead of being misread as deletions.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SymbolChange:
    key: str
    kind: str
    change_type: str
    file: str
    start_line: int | None
    end_line: int | None
    old_signature: str | None
    new_signature: str | None
    visibility: str
    is_test: bool
    test_source: bool
    key_resolved: bool
    old_visibility: str | None = None  # None for ADD
    old_entrypoint: dict | None = None


@dataclass
class DiffResult:
    changes: list[SymbolChange] = field(default_factory=list)
    unparsed_files: list[str] = field(default_factory=list)
    # Modified class -> names of its fields/enum constants that were added, removed or changed.
    changed_fields: dict[str, set[str]] = field(default_factory=dict)
    # Modified classes proven to differ in field declarations only (same header, components, enum constants).
    field_only: set[str] = field(default_factory=set)

    @property
    def keys(self) -> set[str]:
        return {c.key for c in self.changes}

    def production_changes(self) -> list[SymbolChange]:
        return [c for c in self.changes if not c.test_source]


def _test_files(artifact: dict) -> set[str]:
    return {f["path"] for f in artifact["files"] if f["testSource"]}


def _unparsed(artifact: dict) -> set[str]:
    return {f["path"] for f in artifact["files"] if f["status"] != "PARSED"}


def loose_key(key: str) -> str:
    """Key with parameter types reduced to simple names, e.g. a.B#m(a.C) -> a.B#m(C)."""
    if "#" not in key:
        return key
    head, _, params = key.partition("(")
    simple = [
        p.rsplit(".", 1)[-1] if not p.endswith("...") else p[:-3].rsplit(".", 1)[-1] + "..."
        for p in params.rstrip(")").split(",")
        if p
    ]
    return f"{head}({','.join(simple)})"


def _reconcile_unresolved(old: dict, new: dict) -> None:
    """When resolution fails in one snapshot only (e.g. a referenced file stopped parsing), the same
    declaration gets a source-spelled key. Re-key such one-to-one matches so they are not reported
    as a deletion plus an addition. The head key wins: the graph is built from the head, so the change has
    to carry a key the graph knows."""
    only_old = {k: s for k, s in old.items() if k not in new}
    only_new = {k: s for k, s in new.items() if k not in old}
    groups: dict[str, tuple[list, list]] = {}
    for k in only_old:
        groups.setdefault(loose_key(k), ([], []))[0].append(k)
    for k in only_new:
        groups.setdefault(loose_key(k), ([], []))[1].append(k)
    for olds, news in groups.values():
        if len(olds) != 1 or len(news) != 1:
            continue
        o, n = old[olds[0]], new[news[0]]
        if o["keyResolved"] and n["keyResolved"]:
            continue  # both precise: a genuine signature change
        old[news[0]] = old.pop(olds[0])


def _field_changes(before: dict, after: dict) -> set[str]:
    old = {f["name"]: f["hash"] for f in before.get("fields", [])}
    new = {f["name"]: f["hash"] for f in after.get("fields", [])}
    return {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}


def diff_artifacts(base: dict, head: dict) -> DiffResult:
    unparsed = _unparsed(base) | _unparsed(head)
    test_files = _test_files(base) | _test_files(head)
    old = {s["key"]: s for s in base["symbols"] if s["file"] not in unparsed}
    new = {s["key"]: s for s in head["symbols"] if s["file"] not in unparsed}
    _reconcile_unresolved(old, new)
    result = DiffResult(unparsed_files=sorted(unparsed))
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key), new.get(key)
        if (
            before
            and after
            and before["bodyHash"] == after["bodyHash"]
            and before.get("entrypoint") == after.get("entrypoint")
        ):
            continue
        change_type = "MODIFY" if before and after else ("ADD" if after else "DELETE")
        current = after or before
        if change_type == "MODIFY" and current["kind"] == "CLASS":
            fields = _field_changes(before, after)
            if fields:
                result.changed_fields[key] = fields
                if before.get("shapeHash") and before.get("shapeHash") == after.get("shapeHash"):
                    result.field_only.add(key)
        result.changes.append(
            SymbolChange(
                key=key,
                kind=current["kind"],
                change_type=change_type,
                file=current["file"],
                start_line=current["startLine"],
                end_line=current["endLine"],
                old_signature=before["signature"] if before else None,
                new_signature=after["signature"] if after else None,
                visibility=current["visibility"],
                is_test=current["isTest"],
                test_source=current["file"] in test_files,
                key_resolved=current["keyResolved"],
                old_visibility=before["visibility"] if before else None,
                old_entrypoint=before.get("entrypoint") if before else None,
            )
        )
    return result
