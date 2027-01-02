"""Builds a bounded, redacted context and turns validated LLM output into HYPOTHESIS findings.

Symbols and tests are sent once and cited by short id (S1, T1). The response schema only allows ids
that were sent, so a model cannot name a symbol or a test that does not exist.
"""

import copy
import dataclasses
import json
import re

from jsonschema import Draft202012Validator, ValidationError

from app.llm.base import OUTPUT_SCHEMA, LlmCall, LlmProvider, redact

MAX_CHANGED = 30
MAX_PATHS = 20
MAX_TESTS = 30
NO_TEST = "NONE"  # an empty enum is not a valid schema, so "no test to suggest" needs a value


def build_context(changes, impacted_paths, findings, tests, max_chars: int = 60_000) -> tuple[dict, bool]:
    """Only symbol keys, signatures, graph paths and rule titles are sent: never source bodies.

    Returns the context and whether anything was left out to respect the limits."""
    changes, paths, tests = list(changes), list(impacted_paths), list(tests)
    limits = {"changes": MAX_CHANGED, "paths": MAX_PATHS, "tests": MAX_TESTS}
    complete = len(changes) <= MAX_CHANGED and len(paths) <= MAX_PATHS and len(tests) <= MAX_TESTS
    titles = list(dict.fromkeys(redact(f["title"]) for f in findings))
    shown_titles = titles[:20]
    while True:
        context = _context(
            changes[: limits["changes"]], paths[: limits["paths"]], shown_titles, tests[: limits["tests"]]
        )
        if len(json.dumps(context)) <= max_chars:
            return context, not complete or len(shown_titles) < len(titles)
        complete = False
        # Shrink the longest list first; the first changed symbol always stays.
        sizes = {
            "changes": min(limits["changes"], len(changes)) - 1,
            "paths": min(limits["paths"], len(paths)),
            "tests": min(limits["tests"], len(tests)),
            "titles": len(shown_titles),
        }
        longest = max(sizes, key=sizes.get)
        if sizes[longest] <= 0:
            return context, True
        if longest == "titles":
            shown_titles = shown_titles[:-1]
        else:
            limits[longest] = sizes[longest] - (0 if longest == "changes" else 1)


def _context(changes, paths, titles, tests) -> dict:
    ids: dict[str, str] = {}

    def symbol(key: str) -> str:
        return ids.setdefault(redact(key), f"S{len(ids) + 1}")

    changed = []
    for c in changes:
        entry = {"id": symbol(c.key), "changeType": c.change_type}
        if c.old_signature != c.new_signature:
            entry["oldSignature"] = redact(c.old_signature or "")
            entry["newSignature"] = redact(c.new_signature or "")
        changed.append(entry)
    impact = [[symbol(k) for k in p] for p in paths]
    return {
        "symbols": {i: key for key, i in ids.items()},
        "changedSymbols": changed,
        "impactPaths": impact,
        "staticFindings": titles,
        "relatedTests": {f"T{n}": redact(t) for n, t in enumerate(tests, 1)},
    }


def output_schema(context: dict) -> dict:
    """OUTPUT_SCHEMA narrowed to the ids in this context."""
    schema = copy.deepcopy(OUTPUT_SCHEMA)
    fields = schema["properties"]["hypotheses"]["items"]["properties"]
    for name in ("affectedSymbols", "supportingRefs"):
        fields[name]["items"]["enum"] = list(context["symbols"])
    fields["suggestedTests"]["items"]["enum"] = list(context["relatedTests"]) or [NO_TEST]
    return schema


def _with_names(text: str, context: dict) -> str:
    """Models sometimes write an id in the prose; readers need the name ("S1" -> "Order#total")."""
    names = {**context["symbols"], **context["relatedTests"]}

    def name(match: re.Match) -> str:
        key = names.get(match.group())
        if key is None:
            return match.group()
        owner, _, member = key.partition("#")
        return owner.rsplit(".", 1)[-1] + (f"#{member.split('(')[0]}" if member else "")

    return re.sub(r"\b[ST]\d{1,3}\b", name, text)


def validate_output(output: dict, context: dict) -> list[dict] | None:
    """Rejects the whole response if it breaks the schema or cites any id not in the context;
    otherwise returns the hypotheses with ids replaced by the real keys."""
    try:
        Draft202012Validator(output_schema(context)).validate(output)
    except ValidationError:
        return None
    resolved = []
    for item in output["hypotheses"]:
        if not item["supportingRefs"]:
            return None
        symbols, tests = context["symbols"], context["relatedTests"]
        resolved.append(
            {
                **{k: _with_names(item[k], context) for k in ("title", "hypothesis", "limitations")},
                "confidenceLabel": item["confidenceLabel"],
                "affectedSymbols": [symbols[i] for i in dict.fromkeys(item["affectedSymbols"])],
                "supportingRefs": [symbols[i] for i in dict.fromkeys(item["supportingRefs"])],
                "suggestedTests": [tests[i] for i in dict.fromkeys(item["suggestedTests"]) if i in tests],
            }
        )
    return resolved


def to_findings(hypotheses: list[dict], call: LlmCall) -> list[dict]:
    findings = []
    for item in hypotheses:
        description = (
            f"{item['hypothesis']}\n\nLimitations: {item['limitations']}\n"
            "Generated by an LLM from static analysis context; not verified."
        )
        findings.append(
            {
                "ruleId": None,
                "title": f"[LLM hypothesis] {item['title']}"[:300],
                "description": description[:4000],
                "severity": "INFO",
                "confidenceLabel": "LOW" if item["confidenceLabel"] == "LOW" else "MEDIUM",
                "verificationStatus": "HYPOTHESIS",
                "filePath": None,
                "lineStart": None,
                "lineEnd": None,
                "source": "LLM",
                "evidence": [
                    {
                        "evidenceType": "LLM_RATIONALE",
                        "sourceRef": f"{call.provider}:{call.model_id}",
                        "payload": {
                            "affectedSymbols": item["affectedSymbols"],
                            "suggestedTests": item["suggestedTests"],
                            "supportingRefs": item["supportingRefs"],
                            "modelConfidence": item["confidenceLabel"],
                        },
                    }
                ],
            }
        )
    return findings


def explain(provider: LlmProvider | None, context: dict) -> tuple[list[dict], LlmCall | None]:
    if provider is None:
        return [], None
    call = provider.explain(context)
    if call.status != "SUCCEEDED" or call.output is None:
        return [], call
    hypotheses = validate_output(call.output, context)
    if hypotheses is None:
        rejected = dataclasses.replace(
            call, status="REJECTED_OUTPUT", output=None, error_code="INVALID_OUTPUT"
        )
        return [], rejected
    return to_findings(hypotheses, call), call
