import pytest

from app.config import AnalysisLimits
from app.execution.executor import RunnerReply, execute
from app.execution.model import Outcome
from app.execution.selection import choose
from app.execution.verdict import classify
from app.pipeline import SKIP_REASON, analyze_artifacts
from app.risk.scoring import ScoreInputs, score
from factories import TEST_FILE, art, call, sym

EVENT = "00000000-0000-4000-8000-000000000001"
API = "p.Api#get()"
SVC = "p.Svc#load(long)"
T = "p.SvcTest#loads()"
T2 = "p.SvcTest#loadsTwice()"
ENTRY = {"httpMethod": "GET", "path": "/items", "certain": True}


class FakeExecutor:
    def __init__(self, head=None, base=None, unsupported=None, available=True):
        self.head, self.base, self._unsupported, self.available = (
            head or {},
            base or {},
            unsupported,
            available,
        )
        self.calls: list[tuple[str, list[str]]] = []

    def unsupported(self):
        return self._unsupported

    def run(self, snapshot, tests):
        self.calls.append((snapshot, list(tests)))
        if not self.available:
            return None
        table = self.head if snapshot == "head" else self.base
        results = {
            t: Outcome(table.get(t, "PASS"), 40, "" if table.get(t, "PASS") == "PASS" else "boom")
            for t in tests
        }
        return RunnerReply(
            "sha256:" + "a" * 64, 1 if "FAIL" in table.values() else 0, False, "[ERROR] boom", results
        )


def _scenario(base_tests=(T,)):
    base_symbols = [sym(API, entry=ENTRY), sym(SVC)] + [sym(t, file=TEST_FILE, test=True) for t in base_tests]
    base = art(base_symbols, [call(API, SVC)] + [call(t, SVC) for t in base_tests])
    head_symbols = [sym(API, entry=ENTRY), sym(SVC, body="v2"), sym(T, file=TEST_FILE, test=True)]
    head = art(head_symbols, [call(API, SVC), call(T, SVC)])
    return base, head


def _run(executor=None, base_tests=(T,)):
    base, head = _scenario(base_tests)
    return analyze_artifacts(base, head, event_id=EVENT, limits=AnalysisLimits(), test_executor=executor)


def _rules(result):
    return {f["ruleId"] for f in result["findings"]}


def test_disabled_runner_output_identical_to_v1_except_scoring_version():
    result = _run()
    assert result["tests"] == [
        {"testIdentifier": T, "status": "SKIPPED", "reason": SKIP_REASON, "selectedBecause": [SVC]}
    ]
    assert result["risk"]["scoringVersion"] == "heuristic-v2"
    assert result["risk"]["complete"] is False and result["risk"]["missing"] == ["testExecution"]
    assert result["risk"]["components"]["testRisk"] == 0.5


def test_choose_caps_and_marks_over_limit_skipped():
    selected = {"a.T#x()": {"s"}, "a.T#y()": {"s"}, "a.T#z()": {"s"}}
    run, over = choose(selected, {"a.T#x()": 3, "a.T#y()": 1, "a.T#z()": 1}, limit=2)
    assert run == ["a.T#y()", "a.T#z()"] and over == ["a.T#x()"]
    execution = execute(FakeExecutor(), selected, {}, set(), limit=2)
    skipped = [e for e in execution.entries if e["status"] == "SKIPPED"]
    assert len(skipped) == 1 and skipped[0]["reason"] == "Not executed: over the per-run limit of 2 tests."
    assert execution.all_executed is False


@pytest.mark.parametrize(
    ("head", "baseline", "expected"),
    [
        ("FAIL", "PASS", "REGRESSION"),
        ("FAIL", "FAIL", "PREEXISTING"),
        ("FAIL", "NOT_PRESENT", "NEW_FAILING"),
        ("FAIL", "ERROR", "UNCOMPARED"),
        ("PASS", None, "OK"),
        ("ERROR", None, "OK"),
    ],
)
def test_classify(head, baseline, expected):
    assert classify(head, baseline) == expected


def test_regression_when_base_passes():
    executor = FakeExecutor(head={T: "FAIL"}, base={T: "PASS"})
    result = _run(executor)
    assert executor.calls == [("head", [T]), ("base", [T])]
    test = result["tests"][0]
    assert test["status"] == "FAIL" and test["baseline"] == "PASS"
    assert test["runnerImageDigest"].startswith("sha256:") and test["durationMs"] == 40
    assert test["exitCode"] == 1 and "boom" in test["logExcerpt"]
    finding = next(f for f in result["findings"] if f["ruleId"] == "TEST_REGRESSION")
    assert finding["severity"] == "HIGH" and finding["verificationStatus"] == "TEST_SUPPORTED"
    assert finding["confidenceLabel"] == "HIGH"
    assert finding["evidence"][0]["evidenceType"] == "TEST_RESULT"
    assert finding["evidence"][0]["payload"]["test"] == T
    assert finding["evidence"][0]["payload"]["changedSymbols"] == [SVC]
    assert result["risk"]["components"]["testRisk"] == 1.0


def test_preexisting_when_base_fails():
    result = _run(FakeExecutor(head={T: "FAIL"}, base={T: "FAIL"}))
    assert not _rules(result) & {"TEST_REGRESSION", "NEW_TEST_FAILING"}
    assert result["tests"][0]["baseline"] == "FAIL"
    assert result["tests"][0]["reason"] == "Failing before this change as well (base run failed)."


def test_new_failing_when_absent_in_base():
    executor = FakeExecutor(head={T: "FAIL"})
    result = _run(executor, base_tests=())
    assert executor.calls == [("head", [T])]
    assert result["tests"][0]["baseline"] == "NOT_PRESENT"
    finding = next(f for f in result["findings"] if f["ruleId"] == "NEW_TEST_FAILING")
    assert finding["severity"] == "MEDIUM" and finding["verificationStatus"] == "STATIC_SUPPORTED"
    assert result["risk"]["components"]["testRisk"] == 0.9


def test_runner_unavailable_is_skipped_and_incomplete():
    result = _run(FakeExecutor(available=False))
    assert result["status"] == "COMPLETED"
    assert result["tests"][0]["status"] == "SKIPPED"
    assert result["tests"][0]["reason"] == "Not executed: the test runner was unavailable."
    assert result["risk"]["complete"] is False
    assert "TEST_RUNNER_UNAVAILABLE" in result["warnings"]


def test_all_pass_gives_low_test_risk_and_complete_score():
    result = _run(FakeExecutor())
    assert result["tests"][0]["status"] == "PASS" and "baseline" not in result["tests"][0]
    assert "logExcerpt" not in result["tests"][0]
    assert result["risk"]["complete"] is True and result["risk"]["missing"] == []
    assert result["risk"]["components"]["testRisk"] == 0.25


def test_multimodule_or_missing_pom_unsupported_build():
    executor = FakeExecutor(
        unsupported="Not executed: unsupported build (a single-module Maven project is required)."
    )
    result = _run(executor)
    assert executor.calls == []
    assert result["tests"][0]["status"] == "SKIPPED"
    assert result["tests"][0]["reason"].startswith("Not executed: unsupported build")


def test_score_v2_formula():
    base = dict(
        impacted=0, entrypoints=0, changed_production=1, signature_changes=0, severities=[], partial=False
    )
    assert score(ScoreInputs(**base, covered_fraction=1.0))["components"]["testRisk"] == 0.5
    half = score(ScoreInputs(**base, covered_fraction=1.0, passed_fraction=0.5, all_executed=True))
    assert half["components"]["testRisk"] == 0.375
    regression = score(
        ScoreInputs(**base, covered_fraction=1.0, passed_fraction=1.0, regression=True, all_executed=True)
    )
    assert regression["components"]["testRisk"] == 1.0 and regression["complete"] is True
    partial = score(ScoreInputs(**{**base, "partial": True}, covered_fraction=1.0, all_executed=True))
    assert partial["complete"] is False and partial["missing"] == ["partialIndex"]
