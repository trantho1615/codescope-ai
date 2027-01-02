import pytest
from jsonschema import ValidationError

from app.config import AnalysisLimits
from app.contracts import schemas
from app.pipeline import analyze_artifacts, failed_result
from app.risk.scoring import ScoreInputs, level, score
from factories import TEST_FILE, art, call, sym

EVENT = "00000000-0000-4000-8000-000000000001"
API = "p.Api#get()"
SVC = "p.Svc#load(long)"
T = "p.SvcTest#loads()"
ENTRY = {"httpMethod": "GET", "path": "/items", "certain": True}


def scenario(head_symbols, calls, base_symbols=None):
    base = art(base_symbols or [sym(API, entry=ENTRY), sym(SVC)], [call(API, SVC)])
    return base, art(head_symbols, calls)


def run(base, head, provider=None):
    return analyze_artifacts(base, head, event_id=EVENT, limits=AnalysisLimits(), provider=provider)


def rules_of(result):
    return {f["ruleId"] for f in result["findings"]}


def test_body_change_reaching_endpoint_without_tests():
    base, head = scenario([sym(API, entry=ENTRY), sym(SVC, body="v2")], [call(API, SVC)])
    result = run(base, head)
    assert result["status"] == "COMPLETED"
    assert rules_of(result) == {"ENTRYPOINT_IMPACTED", "NO_RELATED_TESTS_DISCOVERED"}
    entry = next(f for f in result["findings"] if f["ruleId"] == "ENTRYPOINT_IMPACTED")
    assert entry["verificationStatus"] == "STATIC_SUPPORTED"
    assert entry["evidence"][0]["payload"]["path"] == [SVC, API]
    assert result["risk"]["complete"] is False and "testExecution" in result["risk"]["missing"]
    assert result["summary"]["potentiallyImpactedSymbols"] == 1


def test_related_tests_are_listed_as_skipped_never_passed():
    symbols = [sym(API, entry=ENTRY), sym(SVC, body="v2"), sym(T, file=TEST_FILE, test=True)]
    base, head = scenario(symbols, [call(API, SVC), call(T, SVC)])
    result = run(base, head)
    assert "NO_RELATED_TESTS_DISCOVERED" not in rules_of(result)
    assert result["tests"] == [
        {
            "testIdentifier": T,
            "status": "SKIPPED",
            "reason": result["tests"][0]["reason"],
            "selectedBecause": [SVC],
        }
    ]


def test_public_signature_change_and_removal():
    new = "p.Svc#load(long,boolean)"
    base, head = scenario(
        [sym(API, entry=ENTRY), sym(new, sig="public Item load(long, boolean)")], [call(API, new)]
    )
    finding = next(f for f in run(base, head)["findings"] if f["ruleId"] == "PUBLIC_API_SIGNATURE_CHANGED")
    assert finding["severity"] == "HIGH"
    assert finding["evidence"][0]["payload"]["newKey"] == new
    base, head = scenario([sym(API, entry=ENTRY)], [])
    removed = next(f for f in run(base, head)["findings"] if f["ruleId"] == "PUBLIC_API_SIGNATURE_CHANGED")
    assert "removed" in removed["title"]


def test_private_changes_are_not_public_api_findings():
    priv = "p.Svc#helper()"
    base = art([sym(SVC), sym(priv, vis="PRIVATE")], [call(SVC, priv)])
    head = art([sym(SVC)], [])
    assert "PUBLIC_API_SIGNATURE_CHANGED" not in rules_of(run(base, head))


def test_interface_method_added_flags_external_implementors():
    iface = sym("p.Port", kind="CLASS", sig="public interface Port")
    base = art([iface])
    head = art([iface, sym("p.Port#close()", sig=" abstract void close()")])
    assert "INTERFACE_METHOD_ADDED" in rules_of(run(base, head))
    default = art([iface, sym("p.Port#close()", sig=" void close()")])
    assert "INTERFACE_METHOD_ADDED" not in rules_of(run(base, default))
    private = art([iface, sym("p.Port#close()", vis="PRIVATE", sig="private void close()")])
    assert "INTERFACE_METHOD_ADDED" not in rules_of(run(base, private))


def test_methods_of_a_new_interface_break_nobody():
    iface = sym("p.Port", kind="CLASS", sig="public interface Port")
    nested = sym("p.Svc.Body", kind="CLASS", sig="public interface Body")
    head = art(
        [
            sym(SVC),
            iface,
            sym("p.Port#close()", sig=" abstract void close()"),
            nested,
            sym("p.Svc.Body#run()", sig=" abstract void run()"),
        ]
    )
    assert "INTERFACE_METHOD_ADDED" not in rules_of(run(art([sym(SVC)]), head))


def test_unused_new_code_scores_low_and_no_change_scores_zero():
    base = art([sym(SVC)])
    added = run(base, art([sym(SVC), sym("p.Svc#extra()")]))
    assert added["risk"]["level"] == "LOW" and added["risk"]["score"] < 10
    unchanged = run(base, art([sym(SVC)]))
    assert unchanged["risk"]["score"] == 0 and unchanged["changes"] == []


def test_partial_when_files_do_not_parse():
    base = art([sym(SVC)])
    head = art([sym(SVC)], failed=["src/main/java/p/Broken.java"])
    result = run(base, head)
    assert result["status"] == "PARTIAL"
    assert result["changes"][0]["resolutionStatus"] == "UNPARSED"
    assert "partialIndex" in result["risk"]["missing"]


def test_wide_impact_rule():
    callers = [f"p.C{i}#c()" for i in range(12)]
    base = art([sym(SVC), *map(sym, callers)], [call(c, SVC) for c in callers])
    head = art([sym(SVC, body="v2"), *map(sym, callers)], [call(c, SVC) for c in callers])
    assert "WIDE_IMPACT" in rules_of(run(base, head))


@pytest.mark.parametrize(
    "value,expected", [(0, "LOW"), (29, "LOW"), (30, "MEDIUM"), (60, "HIGH"), (80, "CRITICAL")]
)
def test_levels(value, expected):
    assert level(value) == expected


def test_score_is_bounded_and_test_risk_never_claims_coverage():
    maxed = score(ScoreInputs(100, 10, 100, 10, 0.0, ["CRITICAL"], True))
    assert maxed["score"] == 94 and maxed["components"]["testRisk"] == 0.75
    covered = score(ScoreInputs(0, 0, 1, 0, 1.0, [], False))
    assert covered["components"]["testRisk"] == 0.5


def test_failed_result_matches_contract_and_contract_rejects_unknown_fields():
    result = failed_result(EVENT, "INDEXER_TIMEOUT")
    assert result["risk"] is None and result["status"] == "FAILED"
    with pytest.raises(ValidationError):
        schemas.validator(schemas.RESULT).validate({**result, "extra": 1})
    with pytest.raises(ValidationError):
        schemas.validator(schemas.RESULT).validate({**result, "status": "STUB"})
