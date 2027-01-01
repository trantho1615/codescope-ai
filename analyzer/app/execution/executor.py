"""Runs the selected tests of an analysis through a TestExecutor (the isolated runner in production) and
turns the replies into result-contract test entries. Without an executor every test stays SKIPPED."""

from dataclasses import dataclass, field
from typing import Protocol

from app.execution.model import Outcome
from app.execution.selection import choose
from app.execution.verdict import classify

SKIP_REASON = "Not executed: test execution is disabled until an isolated runner is configured."
UNAVAILABLE = "Not executed: the test runner was unavailable."
PREEXISTING = "Failing before this change as well (base run failed)."
UNCOMPARED = "Failing; the base comparison is unavailable."
EXECUTED = ("PASS", "FAIL")


@dataclass(frozen=True)
class RunnerReply:
    image_digest: str
    exit_code: int | None
    timed_out: bool
    log_excerpt: str
    results: dict[str, Outcome]


class TestExecutor(Protocol):
    def unsupported(self) -> str | None:
        """A SKIPPED reason when this snapshot cannot be built by the sandbox, else None."""

    def run(self, snapshot: str, tests: list[str]) -> RunnerReply | None:
        """snapshot is "head" or "base"; None when the runner is unavailable."""


@dataclass
class Execution:
    entries: list[dict]
    verdicts: dict[str, str] = field(default_factory=dict)
    executed: bool = False
    all_executed: bool = False
    warnings: list[str] = field(default_factory=list)


def _skipped(selected: dict[str, set[str]], reason: str, tests=None) -> list[dict]:
    return [
        {
            "testIdentifier": t,
            "status": "SKIPPED",
            "reason": reason,
            "selectedBecause": sorted(selected[t])[:20],
        }
        for t in (tests if tests is not None else sorted(selected))
    ]


def _entry(test: str, because: set[str], outcome: Outcome, reply: RunnerReply) -> dict:
    entry = {
        "testIdentifier": test,
        "status": outcome.status,
        "reason": outcome.reason[:300],
        "selectedBecause": sorted(because)[:20],
    }
    if outcome.status != "SKIPPED":
        entry["runnerImageDigest"] = reply.image_digest
        entry["durationMs"] = outcome.duration_ms
        entry["exitCode"] = reply.exit_code
        if outcome.status != "PASS" and reply.log_excerpt:
            entry["logExcerpt"] = reply.log_excerpt[-4000:]
    return entry


def execute(
    executor: TestExecutor | None,
    selected: dict[str, set[str]],
    depth: dict[str, int],
    base_tests: set[str],
    limit: int,
) -> Execution:
    if executor is None or not selected:
        return Execution(_skipped(selected, SKIP_REASON), all_executed=executor is not None)
    reason = executor.unsupported()
    if reason:
        return Execution(_skipped(selected, reason))
    to_run, over = choose(selected, depth, limit)
    head = executor.run("head", to_run)
    if head is None:
        return Execution(_skipped(selected, UNAVAILABLE), warnings=["TEST_RUNNER_UNAVAILABLE"])

    entries = {t: _entry(t, selected[t], head.results[t], head) for t in to_run}
    failed = [t for t in to_run if head.results[t].status == "FAIL"]
    baseline = {t: "NOT_PRESENT" for t in failed if t not in base_tests}
    comparable = [t for t in failed if t in base_tests]
    warnings = []
    if comparable:
        base = executor.run("base", comparable)
        if base is None:
            warnings.append("TEST_RUNNER_UNAVAILABLE")
        for t in comparable:
            baseline[t] = base.results[t].status if base is not None else "ERROR"
    verdicts = {}
    for t in to_run:
        verdicts[t] = classify(head.results[t].status, baseline.get(t))
        if t in baseline:
            entries[t]["baseline"] = baseline[t]
        if verdicts[t] == "PREEXISTING":
            entries[t]["reason"] = PREEXISTING
        elif verdicts[t] == "UNCOMPARED":
            entries[t]["reason"] = UNCOMPARED
    limit_reason = f"Not executed: over the per-run limit of {limit} tests."
    rows = list(entries.values()) + _skipped(selected, limit_reason, over)
    rows.sort(key=lambda e: e["testIdentifier"])
    all_executed = not over and all(head.results[t].status in EXECUTED for t in to_run)
    return Execution(rows, verdicts, True, all_executed, warnings)
