"""heuristic-v1 risk score (see docs/adr/0004-risk-scoring-v1.md).

risk = round(100 * (0.30*I + 0.25*C + 0.25*T + 0.20*S)). It is a ranking aid, not a bug probability.
Tests are never executed in this version, so T is bounded to [0.5, 0.75] and the score is always
marked incomplete with "testExecution" missing.
"""

from dataclasses import dataclass

SCORING_VERSION = "heuristic-v1"
SEVERITY_WEIGHT = {"INFO": 0.0, "LOW": 0.25, "MEDIUM": 0.5, "HIGH": 0.75, "CRITICAL": 1.0}


@dataclass(frozen=True)
class ScoreInputs:
    impacted: int
    entrypoints: int
    changed_production: int
    signature_changes: int
    covered_fraction: float | None  # None when no production symbol changed
    severities: list[str]
    partial: bool


def level(score: int) -> str:
    if score >= 80:
        return "CRITICAL"
    if score >= 60:
        return "HIGH"
    if score >= 30:
        return "MEDIUM"
    return "LOW"


def score(inputs: ScoreInputs) -> dict:
    impact = min(1.0, (inputs.impacted + 3 * inputs.entrypoints) / 20)
    complexity = min(1.0, (inputs.changed_production + 2 * inputs.signature_changes) / 15)
    if inputs.covered_fraction is None:
        test_risk = 0.0
    else:
        test_risk = 0.75 - 0.25 * inputs.covered_fraction
    severity = max((SEVERITY_WEIGHT[s] for s in inputs.severities), default=0.0)
    total = round(100 * (0.30 * impact + 0.25 * complexity + 0.25 * test_risk + 0.20 * severity))
    total = max(0, min(100, total))
    missing = ["testExecution"]
    if inputs.partial:
        missing.append("partialIndex")
    return {
        "score": total,
        "level": level(total),
        "scoringVersion": SCORING_VERSION,
        "complete": False,
        "missing": missing,
        "components": {
            "impact": round(impact, 4),
            "complexity": round(complexity, 4),
            "testRisk": round(test_risk, 4),
            "staticSeverity": round(severity, 4),
        },
    }
