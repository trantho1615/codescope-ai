"""Cases where a rule used to claim something untrue or stay silent. Signatures are spelled the way the
indexer prints them: a leading visibility (empty for package/interface default), then modifiers."""

import pytest

from app.config import AnalysisLimits
from app.graph.diff import diff_artifacts
from app.pipeline import analyze_artifacts
from app.risk import rules
from factories import TEST_FILE, art, call, sym

EVENT = "00000000-0000-4000-8000-000000000001"
GET = {"httpMethod": "GET", "path": "/items", "certain": True}


def run(base, head, **kwargs):
    return analyze_artifacts(base, head, event_id=EVENT, limits=AnalysisLimits(), **kwargs)


def found(result, rule):
    return [f for f in result["findings"] if f["ruleId"] == rule]


def cls(key, sig=None, **kwargs):
    return sym(key, kind="CLASS", sig=sig or f"public class {key.rsplit('.', 1)[-1]}", **kwargs)


# --- PUBLIC_API_SIGNATURE_CHANGED -------------------------------------------------------------------

API = "PUBLIC_API_SIGNATURE_CHANGED"
M = "p.S#a()"


def method_pair(old_sig, new_sig, old_vis="PUBLIC", new_vis="PUBLIC", owner=None):
    owner = owner or cls("p.S")
    return (
        art([owner, sym(M, sig=old_sig, vis=old_vis, body="v1")]),
        art([owner, sym(M, sig=new_sig, vis=new_vis, body="v2")]),
    )


@pytest.mark.parametrize(
    ("old_sig", "new_sig", "old_vis", "new_vis", "breaking"),
    [
        ("public void a()", "private void a()", "PUBLIC", "PRIVATE", True),
        ("public void a()", " void a()", "PUBLIC", "PACKAGE", True),
        ("private void a()", "public void a()", "PRIVATE", "PUBLIC", False),
        ("protected void a()", "public void a()", "PROTECTED", "PUBLIC", False),
        ("public void a()", "public synchronized void a()", "PUBLIC", "PUBLIC", False),
        (" abstract void a()", " void a()", "PUBLIC", "PUBLIC", False),
        (" void a()", " abstract void a()", "PUBLIC", "PUBLIC", True),
        ("public void a()", "public final void a()", "PUBLIC", "PUBLIC", True),
        ("public void a()", "public static void a()", "PUBLIC", "PUBLIC", True),
        ("public void a()", "public int a()", "PUBLIC", "PUBLIC", True),
    ],
)
def test_only_breaking_declaration_changes_are_reported(old_sig, new_sig, old_vis, new_vis, breaking):
    assert bool(found(run(*method_pair(old_sig, new_sig, old_vis, new_vis)), API)) is breaking


def test_members_of_types_nobody_outside_can_see_are_not_public_api():
    hidden = cls("p.S", sig="class S", vis="PACKAGE")
    assert not found(run(*method_pair("public void a()", "public int a()", owner=hidden)), API)
    outer = cls("p.Outer", sig="class Outer", vis="PACKAGE")
    nested = "p.Outer.In#a()"
    base = art([outer, cls("p.Outer.In"), sym(nested)])
    assert not found(run(base, art([outer, cls("p.Outer.In")])), API)


def test_removing_an_override_keeps_the_inherited_api():
    override = {**sym("p.S#toString()"), "annotations": ["Override"]}
    assert not found(run(art([cls("p.S"), override]), art([cls("p.S")])), API)


def test_deleted_type_is_one_finding_and_deleted_callers_do_not_raise_it():
    members = [cls("p.S"), sym(M), sym("p.S#b()"), cls("p.S.In"), sym("p.S.In#c()")]
    user = [cls("p.U"), sym("p.U#use()")]
    base = art([*members, *user], [call("p.U#use()", M)])
    gone = found(run(base, art([cls("p.Other")])), API)
    assert [f["title"] for f in gone if "p.S" in f["evidence"][0]["payload"]["oldKey"]] == [
        "Public type removed: S"
    ]
    assert {f["severity"] for f in gone} == {"MEDIUM"}
    kept = found(run(base, art(user)), API)
    assert len(kept) == 1 and kept[0]["severity"] == "HIGH"
    assert kept[0]["evidence"][1]["payload"]["callers"] == ["p.U#use()"]


def test_a_test_only_caller_does_not_make_a_change_high():
    test = sym("p.STest#t()", file=TEST_FILE, test=True)
    base = art([cls("p.S"), sym(M), test], [call("p.STest#t()", M)])
    new = "p.S#a(int)"
    head = art([cls("p.S"), sym(new), test], [call("p.STest#t()", new)])
    assert [f["severity"] for f in found(run(base, head), API)] == ["MEDIUM"]


def test_type_level_breaks_are_reported():
    before = cls("p.R", sig="public record R(long a, int b)")
    fewer = cls("p.R", sig="public record R(long a)", body="v2")
    assert [f["title"] for f in found(run(art([before]), art([fewer])), API)] == [
        "Public API changed signature: R"
    ]
    hidden = cls("p.R", sig="record R(long a, int b)", vis="PACKAGE", body="v2")
    assert found(run(art([before]), art([hidden])), API)
    extended = cls("p.R", sig="public record R(long a, int b) implements X", body="v2")
    assert not found(run(art([before]), art([extended])), API)


# --- INTERFACE_METHOD_ADDED -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("owner_sig", "annotations", "method_sig", "expected"),
    [
        ("public interface Port", [], " abstract void close()", True),
        ("public non-sealed interface Port extends Base", [], " abstract void close()", True),
        ("public interface Port", [], " void close()", False),
        ("public interface Port", [], " static void close()", False),
        ("public sealed interface Port", [], " abstract void close()", False),
        ("public interface Port extends JpaRepository<Order, Long>", [], " abstract void close()", False),
        ("public interface Repository<T>", [], "public abstract void close()", True),
        ("public interface Port", ["FeignClient"], " abstract void close()", False),
    ],
)
def test_only_methods_others_must_implement_are_reported(owner_sig, annotations, method_sig, expected):
    owner = {**cls("p.Port", sig=owner_sig), "annotations": annotations}
    head = art([owner, sym("p.Port#close()", sig=method_sig)])
    assert bool(found(run(art([owner]), head), "INTERFACE_METHOD_ADDED")) is expected


# --- endpoints --------------------------------------------------------------------------------------

ENTRY = "ENTRYPOINT_IMPACTED"
H = "p.C#get()"


def test_route_change_on_the_class_is_seen_although_the_handler_body_is_the_same():
    moved = {**GET, "path": "/v2/items"}
    base = art([cls("p.C"), sym(H, entry=GET)])
    head = art([cls("p.C", body="v2"), sym(H, entry=moved)])
    result = run(base, head)
    assert [f["title"] for f in found(result, ENTRY)] == [
        "Endpoint route changed: GET /items -> GET /v2/items"
    ]
    assert result["summary"]["impactedEntrypoints"] == 1


def test_class_level_change_possibly_affects_its_handlers_but_a_new_field_does_not():
    def controller(body, shape, fields=()):
        return {
            **cls("p.C", body=body),
            "shapeHash": shape * 64,
            "fields": [{"name": n, "hash": "a" * 64} for n in fields],
        }

    base = art([controller("v1", "a"), sym(H, entry=GET)])
    secured = found(run(base, art([controller("v2", "b"), sym(H, entry=GET)])), ENTRY)
    assert [f["verificationStatus"] for f in secured] == ["HYPOTHESIS"]
    field = art([controller("v2", "a", ["log"]), sym(H, entry=GET)])
    assert not found(run(base, field), ENTRY)


def test_endpoint_wording_follows_the_change():
    owner = cls("p.C")
    added = found(run(art([owner]), art([owner, sym(H, entry=GET)])), ENTRY)
    assert [f["title"] for f in added] == ["Endpoint added: GET /items"]
    removed = found(run(art([owner, sym(H, entry=GET)]), art([owner])), ENTRY)
    assert [(f["title"], f["lineStart"], f["lineEnd"]) for f in removed] == [
        ("Endpoint removed: GET /items", None, None)
    ]
    renamed = run(art([owner, sym(H, entry=GET)]), art([owner, sym("p.C#find()", entry=GET)]))
    assert [f["title"] for f in found(renamed, ENTRY)] == ["Endpoint potentially affected: GET /items"]


def test_controllers_in_test_sources_are_not_endpoints():
    base = art([sym("p.T#get()", entry=GET, file=TEST_FILE)])
    head = art([sym("p.T#get()", entry=GET, file=TEST_FILE, body="v2")])
    result = run(base, head)
    assert not found(result, ENTRY) and result["summary"]["impactedEntrypoints"] == 0


# --- tests ------------------------------------------------------------------------------------------

UNTESTED = "NO_RELATED_TESTS_DISCOVERED"


def test_entirely_new_code_cannot_regress():
    old = [cls("p.Old"), sym("p.Old#x()")]
    new = [cls("p.N"), sym("p.N#a()"), sym("p.N#h()", vis="PRIVATE")]
    helper = run(art(old), art([*old, *new], [call("p.N#a()", "p.N#h()")]))
    assert not found(helper, UNTESTED) and helper["risk"]["components"]["testRisk"] == 0
    port = [cls("p.Port", sig="public interface Port"), sym("p.Port#a()")]
    implementation = run(art(old), art([*old, *port, sym("p.N#a()", overrides=["p.Port#a()"])]))
    assert not found(implementation, UNTESTED)


def test_new_code_reached_from_existing_code_still_needs_a_test():
    old = [cls("p.Old"), sym("p.Old#x()")]
    new = [sym("p.N#a()"), sym("p.N#h()", vis="PRIVATE")]
    wired = art([*old, *new], [call("p.Old#x()", "p.N#a()"), call("p.N#a()", "p.N#h()")])
    (finding,) = found(run(art(old), wired), UNTESTED)
    assert set(finding["evidence"][0]["payload"]["symbols"]) == {"p.N#a()", "p.N#h()"}


def test_a_redeclared_method_is_still_changed_behaviour():
    base = art([cls("p.S"), sym(M)])
    assert found(run(base, art([cls("p.S"), sym("p.S#a(int)", sig="public void a(int)")])), UNTESTED)


def test_symbols_past_the_coverage_cap_are_not_called_untested(monkeypatch):
    monkeypatch.setattr(rules, "MAX_COVERAGE_SEEDS", 3)
    keys = [f"p.S#m{i}()" for i in range(5)]
    tests = [sym(f"p.STest#t{i}()", file=TEST_FILE, test=True) for i in range(5)]
    calls = [call(f"p.STest#t{i}()", k) for i, k in enumerate(keys)]
    result = run(
        art([*map(sym, keys), *tests], calls), art([*(sym(k, body="v2") for k in keys), *tests], calls)
    )
    assert not found(result, UNTESTED)
    assert "TEST_COVERAGE_TRUNCATED" in result["warnings"]


def test_deleted_tests_are_not_selected():
    gone = sym("p.STest#gone()", file=TEST_FILE, test=True)
    base = art([sym(M), gone], [call("p.STest#gone()", M)])
    result = run(base, art([sym(M, body="v2")]))
    assert result["tests"] == [] and result["summary"]["relatedTests"] == 0
    assert found(result, UNTESTED)


# --- limits and reconciliation ----------------------------------------------------------------------


def test_findings_are_cut_by_importance_and_the_cut_is_reported():
    entries = [sym(f"p.C#g{i}()", entry={**GET, "path": f"/{i}"}) for i in range(230)]
    base = art([cls("p.S"), sym(M), *entries])
    head = art([cls("p.S"), *(({**e, "bodyHash": "f" * 64}) for e in entries), sym("p.X#x()")], [])
    user = [cls("p.U"), sym("p.U#use()")]
    base["symbols"] += user
    base["calls"] = [call("p.U#use()", M)]
    head["symbols"] += user
    result = run(base, head)
    assert len(result["findings"]) == 200 and result["findings"][0]["severity"] == "HIGH"
    assert "FINDINGS_TRUNCATED" in result["warnings"] and result["summary"]["truncated"] is True


def test_modified_method_keeps_its_impact_when_its_parameter_type_stops_resolving():
    base = art([sym("p.S#m(q.Money)"), sym(H, entry=GET)], [call(H, "p.S#m(q.Money)")])
    broken = sym("p.S#m(Money)", body="v2", resolved=False)
    head = art([broken, sym(H, entry=GET)], [call(H, "p.S#m(Money)")], failed=["src/main/java/q/Money.java"])
    assert [c.key for c in diff_artifacts(base, head).changes] == ["p.S#m(Money)"]
    assert run(base, head)["summary"]["impactedEntrypoints"] == 1
