"""FAIL covers a failed assertion and a thrown exception. ERROR means the test produced no result of its own:
the build failed, the sandbox broke or the report lacks the test.

What a head failure means once compared with the base (design §6, spec §6.7).

REGRESSION   head FAIL, base PASS: this change broke the test (traceable, TEST_SUPPORTED).
NEW_FAILING  head FAIL, test absent in base: a new test fails; no baseline to compare with.
PREEXISTING  head FAIL, base FAIL: already failing; not attributed to the change.
UNCOMPARED   head FAIL, base ERROR/TIMEOUT/unavailable: cannot attribute either way.
OK           anything else (PASS, or ERROR/TIMEOUT/SKIPPED which prove nothing about behaviour)."""


def classify(head_status: str, baseline: str | None) -> str:
    if head_status != "FAIL":
        return "OK"
    return {"PASS": "REGRESSION", "NOT_PRESENT": "NEW_FAILING", "FAIL": "PREEXISTING"}.get(
        baseline or "", "UNCOMPARED"
    )
