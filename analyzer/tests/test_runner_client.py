import io
import json
import tarfile

import httpx
import pytest

from app.config import RunnerSettings, _runner_settings
from app.execution.client import TOO_LARGE, UNSUPPORTED, RunnerClient, SnapshotExecutor, pack

TEST = "p.SvcTest#loads()"
DIGEST = "sha256:" + "b" * 64


def _reply(status="PASS", tests=(TEST,)):
    return {
        "schemaVersion": 1,
        "imageDigest": DIGEST,
        "exitCode": 0,
        "timedOut": False,
        "logExcerpt": "",
        "results": [{"testIdentifier": t, "status": status, "durationMs": 5, "reason": ""} for t in tests],
    }


def _client(handler) -> RunnerClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return RunnerClient(http, "http://test-runner:8090", "runner-token-0123456789", 180)


def _snapshot(tmp_path, pom="<project/>"):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "A.java").write_text("class A {}", encoding="utf-8")
    if pom is not None:
        (tmp_path / "pom.xml").write_text(pom, encoding="utf-8")
    return tmp_path


def test_not_allowlisted_repo_never_calls_runner():
    assert not RunnerSettings().allows({"kind": "fixture"})
    settings = RunnerSettings(enabled=True, allowlist=("acme/shop",))
    assert not settings.allows({"kind": "fixture"})
    assert not settings.allows({"kind": "github", "fullName": "acme/other", "token": "t" * 20})
    assert settings.allows({"kind": "github", "fullName": "ACME/shop", "token": "t" * 20})
    assert RunnerSettings(enabled=True, allowlist=("fixture:*",)).allows({"kind": "fixture"})


def test_enabled_runner_requires_a_token(monkeypatch):
    monkeypatch.setenv("RUNNER_ENABLED", "true")
    monkeypatch.setenv("RUNNER_TOKEN", "short")
    with pytest.raises(ValueError):
        _runner_settings()
    monkeypatch.setenv("RUNNER_TOKEN", "runner-token-0123456789")
    monkeypatch.setenv("RUNNER_REPOSITORY_ALLOWLIST", "fixture:*, acme/shop ,")
    monkeypatch.setenv("RUNNER_MAX_TESTS", "500")
    settings = _runner_settings()
    assert settings.allowlist == ("fixture:*", "acme/shop") and settings.max_tests == 100


def test_client_posts_framed_body_and_parses_reply():
    seen = {}

    def handler(request):
        head, _, snapshot = request.content.partition(b"\n")
        seen.update(request=json.loads(head), snapshot=snapshot, auth=request.headers["authorization"])
        return httpx.Response(200, json=_reply("FAIL"))

    reply = _client(handler).run(b"tar-bytes", [TEST], "run-1:head")
    assert seen == {
        "request": {"schemaVersion": 1, "correlationId": "run-1:head", "tests": [TEST]},
        "snapshot": b"tar-bytes",
        "auth": "Bearer runner-token-0123456789",
    }
    assert reply.image_digest == DIGEST and reply.results[TEST].status == "FAIL"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, json={"code": "RUNNER_BUSY"}),
        httpx.Response(503, json={"code": "SANDBOX_UNAVAILABLE"}),
        httpx.Response(200, json={**_reply(), "extra": 1}),
        httpx.Response(200, json=_reply(tests=("p.Other#x()",))),
        httpx.Response(200, content=b"not json"),
    ],
)
def test_client_returns_none_for_unusable_replies(response):
    assert _client(lambda request: response).run(b"x", [TEST], "c") is None


def test_client_returns_none_when_unreachable():
    def handler(request):
        raise httpx.ConnectError("down", request=request)

    assert _client(handler).run(b"x", [TEST], "c") is None


def test_pack_contains_only_regular_files(tmp_path):
    root = _snapshot(tmp_path)
    with tarfile.open(fileobj=io.BytesIO(pack(root))) as tar:
        assert sorted(tar.getnames()) == ["pom.xml", "src/A.java"]


def test_unsupported_without_root_pom_or_with_modules(tmp_path):
    client = _client(lambda request: httpx.Response(200, json=_reply()))
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    missing = _snapshot(tmp_path / "a", pom=None)
    multi = _snapshot(tmp_path / "b", pom="<project><modules><module>x</module></modules></project>")
    assert SnapshotExecutor(client, missing, missing, "r").unsupported() == UNSUPPORTED
    assert SnapshotExecutor(client, multi, multi, "r").unsupported() == UNSUPPORTED


def test_too_large_snapshot_is_unsupported(tmp_path, monkeypatch):
    import app.execution.client as module

    monkeypatch.setattr(module, "MAX_SNAPSHOT_BYTES", 10)
    root = _snapshot(tmp_path)
    executor = SnapshotExecutor(_client(lambda r: httpx.Response(200, json=_reply())), root, root, "r")
    assert executor.unsupported() == TOO_LARGE


def test_executor_reuses_packed_head_and_tags_correlation(tmp_path):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content.partition(b"\n")[0])["correlationId"])
        return httpx.Response(200, json=_reply())

    root = _snapshot(tmp_path)
    executor = SnapshotExecutor(_client(handler), root, root, "run-9")
    assert executor.unsupported() is None
    assert executor.run("head", [TEST]).results[TEST].status == "PASS"
    assert executor.run("base", [TEST]) is not None
    assert seen == ["run-9:head", "run-9:base"]
