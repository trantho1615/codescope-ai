"""Request handling of the test-runner, independent of HTTP: body framing, contract checks, single-flight."""

import json
import threading
from collections.abc import Callable

import httpx

from app.contracts import schemas
from app.runner.sandbox import SandboxResult

MAX_REQUEST_JSON = 200_000


class Busy(RuntimeError):
    pass


class BadRequest(ValueError):
    pass


def docker_client(url: str, timeout_s: float = 30.0) -> httpx.Client:
    """http(s)://host:port of the socket proxy, or unix:///path/to/docker.sock (tests on a Docker host)."""
    if url.startswith("unix://"):
        transport = httpx.HTTPTransport(uds=url.removeprefix("unix://"))
        return httpx.Client(base_url="http://docker", transport=transport, timeout=timeout_s)
    return httpx.Client(base_url=url.rstrip("/"), timeout=timeout_s)


def split_body(body: bytes) -> tuple[dict, bytes]:
    """`<request JSON on one line>\\n<snapshot tar.gz>` -> (validated request, snapshot)."""
    head, separator, snapshot = body.partition(b"\n")
    if not separator or len(head) > MAX_REQUEST_JSON or not snapshot:
        raise BadRequest("INVALID_REQUEST")
    try:
        request = json.loads(head)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise BadRequest("INVALID_REQUEST") from error
    if not schemas.validator(schemas.RUNNER_RUN).is_valid(request):
        raise BadRequest("INVALID_REQUEST")
    return request, snapshot


def result_payload(result: SandboxResult, tests: list[str]) -> dict:
    payload = {
        "schemaVersion": 1,
        "imageDigest": result.image_digest,
        "exitCode": result.exit_code,
        "timedOut": result.timed_out,
        "logExcerpt": result.log_excerpt,
        "results": [
            {
                "testIdentifier": t,
                "status": result.outcomes[t].status,
                "durationMs": result.outcomes[t].duration_ms,
                "reason": result.outcomes[t].reason[:300],
            }
            for t in tests
        ],
    }
    schemas.validator(schemas.RUNNER_RESULT).validate(payload)
    return payload


class RunnerService:
    """One sandbox at a time per runner: the host is small and parallel Maven builds would starve it."""

    def __init__(self, run: Callable[[bytes, list[str]], SandboxResult]):
        self._run = run
        self._lock = threading.Lock()

    def execute(self, request: dict, snapshot: bytes) -> dict:
        if not self._lock.acquire(blocking=False):
            raise Busy()
        try:
            tests = request["tests"]
            return result_payload(self._run(snapshot, tests), tests)
        finally:
            self._lock.release()
