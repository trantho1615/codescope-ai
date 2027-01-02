"""run_analysis against a fake GitHub: which snapshots are compared and how failures surface."""

import logging
from uuid import uuid4

import httpx
import pytest
from test_source import tarball
from test_worker import event

from app.config import AnalysisLimits, LlmSettings, Settings
from app.pipeline import failed_result
from app.worker import main as worker

BASE, HEAD, FORK_POINT = "a" * 40, "b" * 40, "c" * 40
PUBLIC = {"source": {"kind": "github-public", "fullName": "o/r"}}


@pytest.fixture
def settings(tmp_path):
    return Settings(
        backend_url="http://backend",
        worker_token="w" * 24,
        indexer_jar=tmp_path / "x.jar",
        java_bin="java",
        work_dir=tmp_path / "work",
        fixture_manifest=None,
        limits=AnalysisLimits(),
        llm=LlmSettings(),
        metrics_port=0,
    )


def github(compare: httpx.Response, files=("r/src/main/java/A.java",)):
    fetched = []

    def handler(request):
        if "/compare/" in request.url.path:
            return compare
        fetched.append(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(200, content=tarball([(n, b"class A {}", "file") for n in files]).read())

    return httpx.Client(transport=httpx.MockTransport(handler)), fetched


def analysed(monkeypatch):
    result = {**failed_result(str(uuid4()), "X"), "status": "COMPLETED", "errorCode": None}
    monkeypatch.setattr(worker, "analyze_snapshots", lambda *a, **k: result)


def test_base_is_the_commit_the_branch_forked_from(monkeypatch, settings):
    """pull_request.base.sha moves with the base branch: comparing with it shows its new commits reversed."""
    analysed(monkeypatch)
    client, fetched = github(httpx.Response(200, json={"merge_base_commit": {"sha": FORK_POINT}}))
    result = worker.run_analysis(event(baseSha=BASE, headSha=HEAD), PUBLIC, settings, client)
    assert fetched == [FORK_POINT, HEAD]
    assert result["summary"]["mergeBaseSha"] == FORK_POINT
    assert result["warnings"] == []


def test_unknown_merge_base_is_reported(monkeypatch, settings):
    analysed(monkeypatch)
    client, fetched = github(httpx.Response(404, json={}))
    result = worker.run_analysis(event(baseSha=BASE, headSha=HEAD), PUBLIC, settings, client)
    assert fetched == [BASE, HEAD]
    assert "mergeBaseSha" not in result["summary"]
    assert result["warnings"] == ["MERGE_BASE_UNAVAILABLE"]


def test_skipped_source_folders_are_reported(monkeypatch, settings):
    analysed(monkeypatch)
    client, _ = github(
        httpx.Response(200, json={"merge_base_commit": {"sha": BASE}}), ("r/vendor/A.java", "r/src/B.java")
    )
    result = worker.run_analysis(event(baseSha=BASE, headSha=HEAD), PUBLIC, settings, client)
    assert result["warnings"] == ["PATH_EXCLUDED:vendor"]


def test_an_unexpected_error_fails_the_run_instead_of_looping(monkeypatch, settings):
    def explode(*args, **kwargs):
        raise TypeError("surprise")

    monkeypatch.setattr(worker, "analyze_snapshots", explode)
    client, _ = github(httpx.Response(200, json={"merge_base_commit": {"sha": BASE}}))
    result = worker.run_analysis(event(baseSha=BASE, headSha=HEAD), PUBLIC, settings, client)
    assert result["status"] == "FAILED" and result["errorCode"] == "ANALYSIS_ERROR"


def test_http_client_does_not_log_urls(monkeypatch):
    """GitHub redirects tarball requests to a URL that carries a token; httpx logs every URL at INFO."""
    monkeypatch.setattr(logging.getLogger("httpx"), "level", logging.NOTSET)
    worker.configure_logging()
    assert not logging.getLogger("httpx").isEnabledFor(logging.INFO)
