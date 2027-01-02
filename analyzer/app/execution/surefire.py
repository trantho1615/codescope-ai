"""Surefire filter building and XML report parsing. Reports come out of the sandbox and are untrusted:
they are parsed with defusedxml (no entities, no DTDs) and size-bounded before parsing."""

import re
from xml.etree.ElementTree import Element

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import ParseError, fromstring

from app.execution.model import Outcome

NOT_REPORTED = "not reported by the test run"
TOO_LARGE = "test reports exceed the size limit"
_RANK = {"PASS": 0, "SKIPPED": 1, "FAIL": 2, "ERROR": 3}
_RUN_SUFFIX = re.compile(r"\(.*$|\[.*$")


def _split(test_id: str) -> tuple[str, str]:
    owner, _, member = test_id.partition("#")
    return owner, member.split("(", 1)[0]


def _binary_class(owner: str) -> str:
    """`a.b.Outer.Inner` (source form) -> `a.b.Outer$Inner` (surefire form): segments after the first
    capitalised one are nested classes."""
    if "$" in owner:
        return owner
    parts = owner.split(".")
    for i, part in enumerate(parts):
        if part[:1].isupper():
            return ".".join(parts[: i + 1]) + "".join("$" + p for p in parts[i + 1 :])
    return owner


def _normal(owner: str) -> str:
    return _binary_class(owner).replace("$", ".")


def maven_filter(test_ids: list[str]) -> str:
    methods: dict[str, list[str]] = {}
    for test_id in test_ids:
        owner, method = _split(test_id)
        names = methods.setdefault(_binary_class(owner), [])
        if method and method not in names:
            names.append(method)
    return ",".join(f"{owner}#{'+'.join(names)}" if names else owner for owner, names in methods.items())


def _case_outcome(case: Element) -> tuple[str, str]:
    # <error> is an exception thrown by the test or the code under test: it ran and did not pass.
    for tag in ("error", "failure"):
        node = case.find(tag)
        if node is not None:
            return "FAIL", " ".join(filter(None, (node.get("type"), node.get("message"))))[:300] or tag
    if case.find("skipped") is not None:
        return "SKIPPED", "skipped by the test framework"
    return "PASS", ""


def parse_reports(
    files: dict[str, bytes], test_ids: list[str], max_bytes: int = 5_000_000
) -> dict[str, Outcome]:
    if sum(len(v) for v in files.values()) > max_bytes:
        return {t: Outcome("ERROR", None, TOO_LARGE) for t in test_ids}
    runs: dict[tuple[str, str], list[tuple[str, str, int]]] = {}
    for name, content in sorted(files.items()):
        if not name.endswith(".xml"):
            continue
        try:
            root = fromstring(content, forbid_dtd=True)
        except (ParseError, DefusedXmlException, ValueError):
            continue
        for case in root.iter("testcase"):
            key = (_normal(case.get("classname", "")), _RUN_SUFFIX.sub("", case.get("name", "")))
            status, reason = _case_outcome(case)
            try:
                millis = round(float(case.get("time", "0")) * 1000)
            except ValueError:
                millis = 0
            runs.setdefault(key, []).append((status, reason, max(millis, 0)))
    result = {}
    for test_id in test_ids:
        owner, method = _split(test_id)
        found = runs.get((_normal(owner), method))
        if not found:
            result[test_id] = Outcome("ERROR", None, NOT_REPORTED)
            continue
        worst = max(found, key=lambda r: _RANK[r[0]])
        result[test_id] = Outcome(worst[0], sum(r[2] for r in found), worst[1])
    return result
