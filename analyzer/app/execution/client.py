"""Worker side of the isolated runner: packs a snapshot, calls POST /v1/runs, validates the reply."""

import io
import json
import logging
import re
import tarfile
from pathlib import Path

import httpx
from jsonschema import ValidationError

from app import tracing
from app.contracts import schemas
from app.execution.executor import RunnerReply
from app.execution.model import Outcome

LOG = logging.getLogger("codescope.worker")
MAX_SNAPSHOT_BYTES = 20_000_000
UNSUPPORTED = (
    "Not executed: unsupported build (a single-module Maven project with a root pom.xml is required)."
)
TOO_LARGE = "Not executed: the snapshot exceeds the runner size limit."
_MODULES = re.compile(rb"<modules\s*>")


def pack(directory: Path) -> bytes:
    """tar.gz of a snapshot directory (regular files only), or ValueError past MAX_SNAPSHOT_BYTES."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and not path.is_symlink():
                tar.add(path, arcname=path.relative_to(directory).as_posix(), recursive=False)
            if buffer.tell() > MAX_SNAPSHOT_BYTES:
                raise ValueError("snapshot too large")
    data = buffer.getvalue()
    if len(data) > MAX_SNAPSHOT_BYTES:
        raise ValueError("snapshot too large")
    return data


class RunnerClient:
    def __init__(self, http: httpx.Client, url: str, token: str, timeout_s: float):
        self.http, self.url, self.token, self.timeout_s = http, url, token, timeout_s

    def run(self, snapshot: bytes, tests: list[str], correlation: str) -> RunnerReply | None:
        request = {"schemaVersion": 1, "correlationId": correlation, "tests": tests}
        body = json.dumps(request, separators=(",", ":")).encode() + b"\n" + snapshot
        try:
            response = self.http.post(
                f"{self.url}/v1/runs",
                content=body,
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/octet-stream"},
                timeout=self.timeout_s + 60,
            )
        except httpx.HTTPError as error:
            LOG.warning("runner_unreachable correlationId=%s errorType=%s", correlation, type(error).__name__)
            return None
        if response.status_code != 200:
            LOG.warning("runner_rejected correlationId=%s status=%d", correlation, response.status_code)
            return None
        try:
            payload = response.json()
            schemas.validator(schemas.RUNNER_RESULT).validate(payload)
        except (ValueError, ValidationError):
            LOG.warning("runner_invalid_reply correlationId=%s", correlation)
            return None
        results = {
            r["testIdentifier"]: Outcome(r["status"], r["durationMs"], r["reason"])
            for r in payload["results"]
        }
        if set(results) != set(tests):
            LOG.warning("runner_incomplete_reply correlationId=%s", correlation)
            return None
        return RunnerReply(
            payload["imageDigest"], payload["exitCode"], payload["timedOut"], payload["logExcerpt"], results
        )


class SnapshotExecutor:
    """TestExecutor over the two materialised snapshots of a run."""

    def __init__(self, client: RunnerClient, head: Path, base: Path, correlation: str):
        self.client, self.dirs, self.correlation = client, {"head": head, "base": base}, correlation
        self._packed: dict[str, bytes] = {}

    def unsupported(self) -> str | None:
        pom = self.dirs["head"] / "pom.xml"
        if not pom.is_file() or _MODULES.search(pom.read_bytes()):
            return UNSUPPORTED
        try:
            self._packed["head"] = pack(self.dirs["head"])
        except ValueError:
            return TOO_LARGE
        return None

    def run(self, snapshot: str, tests: list[str]) -> RunnerReply | None:
        try:
            packed = self._packed.get(snapshot) or pack(self.dirs[snapshot])
        except ValueError:
            return None
        self._packed[snapshot] = packed
        # The runner's network has no route to the trace store, so this span covers the sandbox run.
        with tracing.span(f"run tests {snapshot}", kind=tracing.CLIENT, tests=len(tests)) as current:
            reply = self.client.run(packed, tests, f"{self.correlation}:{snapshot}")
            if reply is None:
                tracing.fail(current, "RUNNER_UNAVAILABLE")
            return reply
