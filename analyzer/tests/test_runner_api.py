import json
import threading

from fastapi.testclient import TestClient

from app.execution.model import Outcome
from app.runner.main import create_app
from app.runner.sandbox import SandboxResult
from app.runner.service import RunnerService

TOKEN = "runner-token-0123456789"
TEST = "com.acme.inventory.policy.StandardPolicyTest#keepsSafetyStock()"


def _body(request: dict | None = None, snapshot: bytes = b"\x1f\x8bfake") -> bytes:
    request = request or {"schemaVersion": 1, "correlationId": "run-1", "tests": [TEST]}
    return json.dumps(request).encode() + b"\n" + snapshot


def _result(tests):
    return SandboxResult({t: Outcome("PASS", 12, "") for t in tests}, 0, "BUILD SUCCESS", "sha256:abc", False)


def _client(run=None, max_body=1000, cleanup=None) -> TestClient:
    service = RunnerService(run or (lambda snapshot, tests: _result(tests)))
    return TestClient(create_app(service, TOKEN, max_body=max_body, on_startup=cleanup))


def _post(client: TestClient, body: bytes, token: str = TOKEN):
    return client.post("/v1/runs", content=body, headers={"Authorization": f"Bearer {token}"})


def test_happy_path_uses_fake_sandbox():
    seen = {}

    def run(snapshot, tests):
        seen["snapshot"], seen["tests"] = snapshot, tests
        return _result(tests)

    response = _post(_client(run), _body())
    assert response.status_code == 200
    assert response.json() == {
        "schemaVersion": 1,
        "imageDigest": "sha256:abc",
        "exitCode": 0,
        "timedOut": False,
        "logExcerpt": "BUILD SUCCESS",
        "results": [{"testIdentifier": TEST, "status": "PASS", "durationMs": 12, "reason": ""}],
    }
    assert seen == {"snapshot": b"\x1f\x8bfake", "tests": [TEST]}


def test_rejects_bad_token():
    client = _client()
    assert _post(client, _body(), token="wrong-token-000000000").status_code == 401
    assert client.post("/v1/runs", content=_body()).status_code == 401


def test_rejects_oversized_snapshot():
    assert _post(_client(max_body=50), _body(snapshot=b"x" * 100)).status_code == 413


def test_rejects_unknown_fields():
    body = _body({"schemaVersion": 1, "correlationId": "run-1", "tests": [TEST], "image": "evil"})
    assert _post(_client(), body).status_code == 422


def test_rejects_missing_separator_or_snapshot():
    client = _client()
    assert _post(client, b'{"schemaVersion":1}').status_code == 422
    assert _post(client, _body(snapshot=b"")).status_code == 422


def test_busy_returns_429():
    entered, release = threading.Event(), threading.Event()

    def slow(snapshot, tests):
        entered.set()
        release.wait(5)
        return _result(tests)

    client = _client(slow)
    first = threading.Thread(target=lambda: _post(client, _body()))
    first.start()
    assert entered.wait(5)
    try:
        assert _post(client, _body()).status_code == 429
    finally:
        release.set()
        first.join()


def test_invalid_snapshot_is_422():
    def broken(snapshot, tests):
        raise ValueError("snapshot is not a tar.gz archive")

    response = _post(_client(broken), _body())
    assert response.status_code == 422
    assert response.json() == {"code": "INVALID_SNAPSHOT"}


def test_sandbox_failure_is_503_without_details():
    from app.runner.docker_api import DockerError

    def down(snapshot, tests):
        raise DockerError("container create", 500)

    response = _post(_client(down), _body())
    assert response.status_code == 503
    assert response.json() == {"code": "SANDBOX_UNAVAILABLE"}


def test_startup_cleans_orphans():
    calls = []
    with _client(cleanup=lambda: calls.append("cleaned")) as client:
        assert client.get("/health").json() == {"status": "UP"}
    assert calls == ["cleaned"]
