"""Write analyzer/requirements*.txt from the installed dependency closure. Run inside the project venv
after changing analyzer/pyproject.toml: python scripts/lock-python.py"""

from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

RUNTIME = [
    "fastapi",
    "uvicorn",
    "pika",
    "httpx",
    "jsonschema",
    "prometheus-client",
    "defusedxml",
    "opentelemetry-sdk",
    "opentelemetry-exporter-otlp-proto-http",
]
DEV = ["pytest", "pytest-cov", "ruff"]


def closure(roots: list[str]) -> list[str]:
    pending, seen, resolved = list(roots), set(), []
    while pending:
        distribution = metadata.distribution(pending.pop())
        name = distribution.metadata["Name"]
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        resolved.append(f"{name}=={distribution.version}")
        for value in distribution.requires or []:
            requirement = Requirement(value)
            if not requirement.marker or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
    return sorted(resolved, key=str.lower)


root = Path(__file__).resolve().parents[1] / "analyzer"
(root / "requirements.txt").write_text("\n".join(closure(RUNTIME)) + "\n", encoding="utf-8")
(root / "requirements-dev.txt").write_text("\n".join(closure(RUNTIME + DEV)) + "\n", encoding="utf-8")
