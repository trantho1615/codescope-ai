"""heuristic-v2 risk score (see docs/adr/0004-risk-scoring-v1.md and ADR 0009).

risk = round(100 * (0.30*I + 0.25*C + 0.25*T + 0.20*S)). It is a ranking aid, not a bug probability.
T uses executed tests when the isolated runner ran them: 1.0 for a traceable regression, 0.9 for a failing
new test, otherwise 0.75 - 0.25*(f_cov - f_pass) - 0.5*f_pass, which equals v1 when nothing was executed.
The score is complete only when every selected test was executed and the index is complete.
"""

from dataclasses import dataclass

SCORING_VERSION = "heuristic-v2"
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
    passed_fraction: float | None = None  # share of regression candidates with an executed, passing test
    regression: bool = False
    new_failing: bool = False
    all_executed: bool = False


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
    passed = inputs.passed_fraction or 0.0
    if inputs.regression:
        test_risk = 1.0
    elif inputs.new_failing:
        test_risk = 0.9
    elif inputs.covered_fraction is None:
        test_risk = 0.0
    else:
        test_risk = 0.75 - 0.25 * (inputs.covered_fraction - passed) - 0.5 * passed
    severity = max((SEVERITY_WEIGHT[s] for s in inputs.severities), default=0.0)
    total = round(100 * (0.30 * impact + 0.25 * complexity + 0.25 * test_risk + 0.20 * severity))
    total = max(0, min(100, total))
    missing = [] if inputs.all_executed else ["testExecution"]
    if inputs.partial:
        missing.append("partialIndex")
    return {
        "score": total,
        "level": level(total),
        "scoringVersion": SCORING_VERSION,
        "complete": not missing,
        "missing": missing,
        "components": {
            "impact": round(impact, 4),
            "complexity": round(complexity, 4),
            "testRisk": round(test_risk, 4),
            "staticSeverity": round(severity, 4),
        },
    }
