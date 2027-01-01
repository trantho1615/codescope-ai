"""Per-test outcome of an execution in the isolated runner."""

from dataclasses import dataclass

STATUSES = ("PASS", "FAIL", "ERROR", "TIMEOUT", "SKIPPED")


@dataclass(frozen=True)
class Outcome:
    status: str
    duration_ms: int | None
    reason: str
