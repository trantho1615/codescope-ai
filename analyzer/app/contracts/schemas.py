"""Loads the canonical, versioned JSON Schemas from the repository-level contracts/ directory."""

import json
import os
from datetime import datetime
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def _timestamp_has_timezone(value):
    return datetime.fromisoformat(value).tzinfo is not None


def contracts_dir() -> Path:
    """CODESCOPE_CONTRACTS_DIR wins; otherwise search upwards (source checkout / editable install)."""
    configured = os.environ.get("CODESCOPE_CONTRACTS_DIR")
    if configured:
        return Path(configured)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "contracts"
        if (candidate / "analysis-result-v1.schema.json").is_file():
            return candidate
    raise FileNotFoundError("contracts/ not found; set CODESCOPE_CONTRACTS_DIR")


@cache
def validator(name: str) -> Draft202012Validator:
    schema = json.loads((contracts_dir() / f"{name}.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FORMATS)


EVENT = "analysis-requested-v2"
START = "analysis-start-v1"
RESULT = "analysis-result-v1"
INDEX = "java-index-artifact-v1"
RUNNER_RUN = "test-runner-run-v1"
RUNNER_RESULT = "test-runner-result-v1"
