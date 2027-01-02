"""LLM boundary: optional, disabled by default. Deterministic analysis never depends on it."""

import re
from dataclasses import dataclass
from typing import Protocol

PROMPT_VERSION = "explain-v2"

# Strict output contract requested from the model (also enforced locally after the call).
OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["hypotheses"],
    "properties": {
        "hypotheses": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "title",
                    "hypothesis",
                    "affectedSymbols",
                    "suggestedTests",
                    "supportingRefs",
                    "limitations",
                    "confidenceLabel",
                ],
                "properties": {
                    "title": {"type": "string", "maxLength": 200},
                    "hypothesis": {"type": "string", "maxLength": 1500},
                    "affectedSymbols": {"type": "array", "maxItems": 10, "items": {"type": "string"}},
                    "suggestedTests": {"type": "array", "maxItems": 10, "items": {"type": "string"}},
                    "supportingRefs": {"type": "array", "maxItems": 10, "items": {"type": "string"}},
                    "limitations": {"type": "string", "maxLength": 800},
                    "confidenceLabel": {"enum": ["LOW", "MEDIUM", "HIGH"]},
                },
            },
        }
    },
}


def without_limits(schema):
    """Hosted structured outputs accept a JSON Schema subset; limits are re-checked locally instead."""
    if isinstance(schema, dict):
        return {k: without_limits(v) for k, v in schema.items() if k not in ("maxItems", "maxLength")}
    if isinstance(schema, list):
        return [without_limits(v) for v in schema]
    return schema


@dataclass(frozen=True)
class LlmCall:
    provider: str
    model_id: str
    status: str  # SUCCEEDED | FAILED | REJECTED_OUTPUT | SKIPPED
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    output: dict | None = None
    error_code: str | None = None  # stable and non-sensitive, e.g. HTTP_401; never provider text

    def invocation(self) -> dict:
        return {
            "provider": self.provider,
            "modelId": self.model_id,
            "promptVersion": PROMPT_VERSION,
            "inputTokens": self.input_tokens,
            "outputTokens": self.output_tokens,
            "latencyMs": self.latency_ms,
            "status": self.status,
            "estimatedCostUsd": self.estimated_cost_usd,
        }


class LlmProvider(Protocol):
    name: str

    def explain(self, context: dict) -> LlmCall: ...


_SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|secret|password|passwd|token|credential)\s*[=:]\s*\S+"),
    re.compile(r"\b(ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def redact(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text
