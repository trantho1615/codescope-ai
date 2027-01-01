"""Real sandbox runs against a Docker Engine (opt-in: RUNNER_DOCKER_TESTS=true). They build nothing: the
`test-sandbox` image must exist (RUNNER_SANDBOX_IMAGE, default codescope/test-sandbox:local) and the Engine is
reached through RUNNER_DOCKER_URL (http://host:port of the socket proxy, or unix:///var/run/docker.sock)."""

import io
import os
import shutil
import tarfile
from pathlib import Path

import pytest

from app.runner.docker_api import DockerApi
from app.runner.sandbox import SandboxLimits, cleanup_orphans, run
from app.runner.service import docker_client

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(
        os.environ.get("RUNNER_DOCKER_TESTS") != "true", reason="needs Docker and the sandbox image"
    ),
]

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "benchmark" / "fixtures" / "repos" / "inventory-service" / "base"
IMAGE = os.environ.get("RUNNER_SANDBOX_IMAGE", "codescope/test-sandbox:local")
ENV = "pytest"
POLICY = "com.acme.inventory.policy.StandardPolicyTest#keepsSafetyStock()"
PROBE_CLASS = "com.acme.inventory.policy.SandboxProbeTest"


@pytest.fixture(scope="module")
def api():
    client = docker_client(os.environ.get("RUNNER_DOCKER_URL", "unix:///var/run/docker.sock"))
    yield DockerApi(client)
    cleanup_orphans(DockerApi(client), ENV)
    client.close()


def _snapshot(tmp_path: Path, extra: dict[str, str] | None = None) -> bytes:
    tree = tmp_path / "tree"
    shutil.copytree(BASE, tree)
    for relative, content in (extra or {}).items():
        target = tree / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        tar.add(tree, arcname=".")
    return buffer.getvalue()


def _probe(body: str) -> dict[str, str]:
    return {
        "src/test/java/com/acme/inventory/policy/SandboxProbeTest.java": (
            "package com.acme.inventory.policy;\n"
            "import org.junit.jupiter.api.Test;\n"
            "class SandboxProbeTest {\n"
            f"    @Test void probe() throws Exception {{ {body} }}\n"
            "}\n"
        )
    }


def test_real_sandbox_passes_base(api, tmp_path):
    result = run(api, IMAGE, ENV, _snapshot(tmp_path), [POLICY], SandboxLimits())
    assert result.outcomes[POLICY].status == "PASS", result.log_excerpt
    assert result.exit_code == 0
    assert result.image_digest.startswith("sha256:")


def test_real_sandbox_has_no_network(api, tmp_path):
    connect = 'new java.net.Socket().connect(new java.net.InetSocketAddress("1.1.1.1", 53), 2000);'
    probe = PROBE_CLASS + "#probe()"
    result = run(api, IMAGE, ENV, _snapshot(tmp_path, _probe(connect)), [probe], SandboxLimits())
    assert result.outcomes[probe].status in ("FAIL", "ERROR"), result.log_excerpt
    assert result.outcomes[probe].reason != "not reported by the test run"


def test_real_sandbox_timeout(api, tmp_path):
    probe = PROBE_CLASS + "#probe()"
    result = run(
        api,
        IMAGE,
        ENV,
        _snapshot(tmp_path, _probe("Thread.sleep(120_000);")),
        [probe],
        SandboxLimits(timeout_s=20),
    )
    assert result.timed_out
    assert result.outcomes[probe].status == "TIMEOUT"
    containers, volumes = api.list_labeled(f"codescope.env={ENV}")
    assert containers == [] and volumes == []
