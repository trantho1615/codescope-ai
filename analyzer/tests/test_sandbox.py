import io
import json
import tarfile

import httpx
import pytest

from app.runner.docker_api import DockerApi, DockerError, demultiplex
from app.runner.sandbox import SandboxLimits, cleanup_orphans, container_spec, repack_snapshot, run

TEST = "com.acme.inventory.policy.StandardPolicyTest#keepsSafetyStock()"
OTHER = "com.acme.inventory.util.QuantitiesTest#rejectsNegative()"
PASSING = (
    b'<testsuite><testcase classname="com.acme.inventory.policy.StandardPolicyTest" '
    b'name="keepsSafetyStock" time="0.02"/></testsuite>'
)


def _tar(files: dict[str, bytes], gz: bool = False) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz" if gz else "w") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def _frames(text: str) -> bytes:
    data = text.encode()
    return b"\x01\0\0\0" + len(data).to_bytes(4, "big") + data


class FakeDocker:
    """Records Engine API calls; behaviour switches emulate timeouts, missing reports and failures."""

    def __init__(self, exit_code=0, reports: bytes | None = None, timeout=False, fail_start=False, logs="ok"):
        self.calls: list[tuple[str, str]] = []
        self.created_spec = None
        self.exit_code, self.reports, self.timeout, self.fail_start, self.log = (
            exit_code,
            reports,
            timeout,
            fail_start,
            logs,
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1.47")
        self.calls.append((request.method, path))
        if path == "/volumes/create":
            return httpx.Response(201, json={})
        if path == "/containers/create":
            self.created_spec = json.loads(request.content)
            return httpx.Response(201, json={"Id": "c1"})
        if path.endswith("/archive") and request.method == "PUT":
            return httpx.Response(200)
        if path.endswith("/start"):
            return httpx.Response(500) if self.fail_start else httpx.Response(204)
        if path.endswith("/wait"):
            if self.timeout:
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(200, json={"StatusCode": self.exit_code})
        if path.endswith("/archive") and request.method == "GET":
            if self.reports is None:
                return httpx.Response(404)
            return httpx.Response(200, content=_tar({"surefire-reports/TEST-a.xml": self.reports}))
        if path.endswith("/logs"):
            return httpx.Response(200, content=_frames(self.log))
        if path.startswith("/images/"):
            return httpx.Response(200, json={"Id": "sha256:local", "RepoDigests": ["x/sandbox@sha256:abc"]})
        if path == "/containers/json":
            return httpx.Response(200, json=[{"Id": "old"}])
        if path == "/volumes" and request.method == "GET":
            return httpx.Response(200, json={"Volumes": [{"Name": "old-vol"}]})
        if request.method in ("DELETE", "POST"):
            return httpx.Response(204)
        return httpx.Response(404)

    def api(self) -> DockerApi:
        return DockerApi(httpx.Client(base_url="http://proxy", transport=httpx.MockTransport(self.handler)))


SNAPSHOT = _tar({"pom.xml": b"<project/>", "src/main/java/A.java": b"class A {}"}, gz=True)


def test_spec_hardening():
    spec = container_spec("sandbox:1", "vol-1", {"codescope.env": "development"}, SandboxLimits(), ["filter"])
    host = spec["HostConfig"]
    assert host["NetworkMode"] == "none"
    assert host["ReadonlyRootfs"] is True
    assert host["CapDrop"] == ["ALL"]
    assert host["SecurityOpt"] == ["no-new-privileges:true"]
    assert host["Privileged"] is False
    assert host["PidsLimit"] == 256
    assert host["Memory"] == 1073741824 and host["MemorySwap"] == 1073741824
    assert host["NanoCpus"] == 1_000_000_000
    assert host["Tmpfs"] == {"/tmp": "size=64m,noexec,nosuid,nodev"}
    assert host["Mounts"] == [{"Type": "volume", "Source": "vol-1", "Target": "/workspace"}]
    assert "Binds" not in host
    assert spec["User"] == "10001:10001"
    assert spec["NetworkDisabled"] is True
    assert spec["Cmd"] == ["filter"]
    assert spec["Labels"] == {"codescope.env": "development"}


def test_happy_path_reports_outcomes_and_digest():
    docker = FakeDocker(reports=PASSING)
    result = run(docker.api(), "sandbox:1", "development", SNAPSHOT, [TEST], SandboxLimits())
    assert result.outcomes[TEST].status == "PASS"
    assert result.image_digest == "sha256:abc"
    assert result.exit_code == 0 and not result.timed_out
    assert docker.created_spec["Cmd"] == ["com.acme.inventory.policy.StandardPolicyTest#keepsSafetyStock"]


def test_timeout_kills_and_marks_unfinished_timeout():
    docker = FakeDocker(timeout=True, reports=PASSING)
    result = run(
        docker.api(), "sandbox:1", "development", SNAPSHOT, [TEST, OTHER], SandboxLimits(timeout_s=1)
    )
    assert result.timed_out
    assert ("POST", "/containers/c1/kill") in docker.calls
    assert result.outcomes[TEST].status == "PASS"
    assert result.outcomes[OTHER].status == "TIMEOUT"


def test_build_failure_without_reports_is_error_with_log():
    docker = FakeDocker(exit_code=1, reports=None, logs="[ERROR] COMPILATION ERROR : cannot find symbol")
    result = run(docker.api(), "sandbox:1", "development", SNAPSHOT, [TEST], SandboxLimits())
    assert result.outcomes[TEST].status == "ERROR"
    assert result.outcomes[TEST].reason == "build failed before tests ran"
    assert "COMPILATION ERROR" in result.log_excerpt


def test_always_removes_container_and_volume():
    docker = FakeDocker(fail_start=True)
    with pytest.raises(DockerError):
        run(docker.api(), "sandbox:1", "development", SNAPSHOT, [TEST], SandboxLimits())
    assert ("DELETE", "/containers/c1") in docker.calls
    assert any(
        method == "DELETE" and path.startswith("/volumes/codescope-run-") for method, path in docker.calls
    )


def test_log_excerpt_strips_control_chars_and_truncates():
    docker = FakeDocker(exit_code=1, logs="\x1b[31m" + "a" * 5000 + "\x07end")
    result = run(docker.api(), "sandbox:1", "development", SNAPSHOT, [TEST], SandboxLimits(max_log_chars=100))
    assert len(result.log_excerpt) <= 100
    assert "\x1b" not in result.log_excerpt and "\x07" not in result.log_excerpt
    assert result.log_excerpt.endswith("end")


def test_cleanup_only_touches_own_env_labels():
    docker = FakeDocker()
    cleanup_orphans(docker.api(), "production")
    lists = [c for c in docker.calls if c[1] in ("/containers/json", "/volumes")]
    assert lists
    assert ("DELETE", "/containers/old") in docker.calls
    assert ("DELETE", "/volumes/old-vol") in docker.calls


def test_cleanup_filter_uses_env_label():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params.get("filters"))
        if request.url.path.endswith("/containers/json"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={"Volumes": []})

    cleanup_orphans(
        DockerApi(httpx.Client(base_url="http://p", transport=httpx.MockTransport(handler))), "production"
    )
    assert all(json.loads(f) == {"label": ["codescope.env=production"]} for f in seen)


def test_repack_prefixes_src_and_rejects_unsafe_members():
    packed = repack_snapshot(SNAPSHOT, max_bytes=10_000)
    with tarfile.open(fileobj=io.BytesIO(packed)) as tar:
        assert sorted(tar.getnames()) == ["src", "src/pom.xml", "src/src/main/java/A.java"]
        assert all(m.uid == 10001 and m.gid == 10001 for m in tar.getmembers())
    evil = _tar({"../escape.txt": b"x"}, gz=True)
    with pytest.raises(ValueError):
        repack_snapshot(evil, max_bytes=10_000)
    with pytest.raises(ValueError):
        repack_snapshot(SNAPSHOT, max_bytes=5)


def test_repack_skips_links():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        link = tarfile.TarInfo("link")
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/passwd"
        tar.addfile(link)
    with tarfile.open(fileobj=io.BytesIO(repack_snapshot(buffer.getvalue(), max_bytes=100))) as tar:
        assert tar.getnames() == ["src"]


def test_demultiplex_falls_back_to_raw_text():
    assert demultiplex(b"plain text") == "plain text"
    assert demultiplex(_frames("a") + _frames("b")) == "ab"
