from app.execution.model import Outcome
from app.execution.surefire import maven_filter, parse_reports

A = "com.acme.policy.StandardPolicyTest#keepsSafetyStock()"
B = "com.acme.policy.StandardPolicyTest#capsAtLimit(int)"
C = "com.acme.util.QuantitiesTest#rejectsNegative()"


def _report(cases: str, name: str = "TEST-x.xml") -> dict[str, bytes]:
    return {name: f'<?xml version="1.0"?><testsuite name="s">{cases}</testsuite>'.encode()}


def _case(cls: str, name: str, body: str = "", time: str = "0.010") -> str:
    return f'<testcase classname="{cls}" name="{name}" time="{time}">{body}</testcase>'


def test_filter_groups_methods_by_class():
    assert (
        maven_filter([A, C, B]) == "com.acme.policy.StandardPolicyTest#keepsSafetyStock+capsAtLimit,"
        "com.acme.util.QuantitiesTest#rejectsNegative"
    )


def test_pass_fail_error_mapped():
    reports = _report(
        _case("com.acme.policy.StandardPolicyTest", "keepsSafetyStock")
        + _case(
            "com.acme.policy.StandardPolicyTest",
            "capsAtLimit",
            '<failure message="expected 3">trace</failure>',
        )
        + _case("com.acme.util.QuantitiesTest", "rejectsNegative", '<error type="NPE"/>')
    )
    result = parse_reports(reports, [A, B, C])
    assert result[A] == Outcome("PASS", 10, "")
    assert result[B].status == "FAIL" and "expected 3" in result[B].reason
    # JUnit reports an exception as <error>. The test ran and did not pass, so it is compared with the base.
    assert result[C].status == "FAIL" and "NPE" in result[C].reason


def test_skipped_by_framework():
    result = parse_reports(
        _report(_case("com.acme.util.QuantitiesTest", "rejectsNegative", "<skipped/>")), [C]
    )
    assert result[C] == Outcome("SKIPPED", 10, "skipped by the test framework")


def test_parameterized_runs_collapse_and_any_failure_fails():
    reports = _report(
        _case("com.acme.policy.StandardPolicyTest", "capsAtLimit(int)[1]", time="0.5")
        + _case("com.acme.policy.StandardPolicyTest", "capsAtLimit(int)[2]", "<failure/>", time="0.25")
    )
    result = parse_reports(reports, [B])
    assert result[B].status == "FAIL"
    assert result[B].duration_ms == 750


def test_nested_class_dollar_name_maps_to_outer_id():
    reports = _report(_case("com.acme.policy.StandardPolicyTest$Limits", "keepsSafetyStock"))
    nested = "com.acme.policy.StandardPolicyTest$Limits#keepsSafetyStock()"
    assert parse_reports(reports, [nested])[nested].status == "PASS"
    dotted = "com.acme.policy.StandardPolicyTest.Limits#keepsSafetyStock()"
    assert parse_reports(reports, [dotted])[dotted].status == "PASS"


def test_missing_test_is_error_not_reported():
    result = parse_reports(_report(_case("com.acme.util.QuantitiesTest", "rejectsNegative")), [A, C])
    assert result[A] == Outcome("ERROR", None, "not reported by the test run")
    assert result[C].status == "PASS"


def test_malicious_xml_rejected():
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        b'<testsuite><testcase classname="com.acme.util.QuantitiesTest" name="rejectsNegative">&b;'
        b"</testcase></testsuite>"
    )
    result = parse_reports({"TEST-bomb.xml": bomb}, [C])
    assert result[C].status == "ERROR"
    assert result[C].reason == "not reported by the test run"


def test_oversized_reports_rejected():
    big = _report(_case("com.acme.util.QuantitiesTest", "rejectsNegative", "x" * 2000))
    result = parse_reports(big, [C], max_bytes=1000)
    assert result[C] == Outcome("ERROR", None, "test reports exceed the size limit")


def test_non_report_files_ignored():
    files = {"x.txt": b"not xml", **_report(_case("com.acme.util.QuantitiesTest", "rejectsNegative"))}
    assert parse_reports(files, [C])[C].status == "PASS"
