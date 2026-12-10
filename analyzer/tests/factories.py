"""Small builders for JavaIndexArtifactV1 dicts used by unit tests."""

import hashlib


def h(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def sym(
    key,
    *,
    kind="METHOD",
    file="src/main/java/p/A.java",
    body="v1",
    vis="PUBLIC",
    test=False,
    entry=None,
    overrides=(),
    resolved=True,
    sig=None,
    start=1,
    end=2,
):
    symbol = {
        "key": key,
        "kind": kind,
        "file": file,
        "startLine": start,
        "endLine": end,
        "signature": sig or f"public void {key.split('#')[-1]}",
        "visibility": vis,
        "bodyHash": h(body),
        "isTest": test,
        "keyResolved": resolved,
        "annotations": [],
        "overrides": list(overrides),
    }
    if entry:
        symbol["entrypoint"] = entry
    return symbol


def call(caller, callee=None, *, name="m", args=0, reason=None):
    result = {
        "caller": caller,
        "status": "RESOLVED" if callee else "UNRESOLVED",
        "name": name,
        "argCount": args,
        "line": 1,
    }
    if callee:
        result["callee"] = callee
    if reason:
        result["reason"] = reason
    return result


def art(symbols, calls=(), *, failed=(), complete=True):
    files = {s["file"] for s in symbols} | set(failed)
    return {
        "schemaVersion": 1,
        "indexerVersion": "test",
        "complete": complete,
        "files": [
            {"path": f, "status": "FAILED" if f in failed else "PARSED", "testSource": "src/test/" in f}
            for f in sorted(files)
        ],
        "symbols": list(symbols),
        "calls": list(calls),
        "warnings": [],
        "stats": {
            "files": len(files),
            "parsedFiles": len(files),
            "failedFiles": len(failed),
            "symbols": len(symbols),
            "resolvedCalls": 0,
            "unresolvedCalls": 0,
            "externalCalls": 0,
            "durationMs": 0,
        },
    }


TEST_FILE = "src/test/java/p/ATest.java"
