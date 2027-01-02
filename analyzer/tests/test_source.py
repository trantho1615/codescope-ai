import io
import json
import tarfile

import httpx
import pytest

from app.indexing.indexer import IndexerError, run_indexer
from app.indexing.source import (
    FixtureSourceProvider,
    GitHubTarballProvider,
    SourceError,
    extract_safely,
    fixture_sha,
)


def tarball(entries):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data, kind in entries:
            info = tarfile.TarInfo(name)
            if kind == "symlink":
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    buffer.seek(0)
    return buffer


def test_extraction_keeps_only_safe_java_and_pom(tmp_path):
    archive = tarball(
        [
            ("repo-sha/pom.xml", b"<project/>", "file"),
            ("repo-sha/src/main/java/A.java", b"class A {}", "file"),
            ("repo-sha/src/main/java/Link.java", b"", "symlink"),
            ("repo-sha/../../evil.java", b"x", "file"),
            ("repo-sha/target/Gen.java", b"x", "file"),
            ("repo-sha/run.sh", b"rm -rf /", "file"),
        ]
    )
    assert extract_safely(archive, tmp_path / "out", 10_000) == 2
    files = sorted(
        p.relative_to(tmp_path / "out").as_posix() for p in (tmp_path / "out").rglob("*") if p.is_file()
    )
    assert files == ["pom.xml", "src/main/java/A.java"]
    assert not (tmp_path / "evil.java").exists()


def test_extraction_size_limit(tmp_path):
    archive = tarball([("r/src/A.java", b"x" * 500, "file")])
    with pytest.raises(SourceError) as error:
        extract_safely(archive, tmp_path / "out", 100)
    assert error.value.code == "SOURCE_EXTRACTED_TOO_LARGE"


def test_github_provider_streams_with_token_and_limits(tmp_path):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        seen["path"] = request.url.path
        return httpx.Response(200, content=tarball([("r/A.java", b"class A {}", "file")]).read())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        GitHubTarballProvider(client, "o/r", "tkn-123456789").materialize("a" * 40, tmp_path / "s")
        assert seen == {"auth": "Bearer tkn-123456789", "path": f"/repos/o/r/tarball/{'a' * 40}"}
        assert (tmp_path / "s/A.java").exists()
        big = GitHubTarballProvider(client, "o/r", "tkn-123456789", max_archive_bytes=10)
        with pytest.raises(SourceError, match="SOURCE_ARCHIVE_TOO_LARGE"):
            big.materialize("a" * 40, tmp_path / "t")

    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as client:
        with pytest.raises(SourceError, match="SOURCE_NOT_FOUND"):
            GitHubTarballProvider(client, "o/r", "tkn-123456789").materialize("b" * 40, tmp_path / "u")


def test_public_repository_is_fetched_without_a_token_and_without_excluded_folders(tmp_path):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        names = ("r/src/A.java", "r/benchmark/cases/B.java", "r/benchmarks/C.java", "r/src/benchmark/D.java")
        return httpx.Response(200, content=tarball([(n, b"class X {}", "file") for n in names]).read())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = GitHubTarballProvider(client, "o/r", None, excluded_paths=("benchmark",))
        provider.materialize("a" * 40, tmp_path / "s")
    assert seen["auth"] is None
    kept = sorted(p.relative_to(tmp_path / "s").as_posix() for p in (tmp_path / "s").rglob("*.java"))
    assert kept == ["benchmarks/C.java", "src/A.java", "src/benchmark/D.java"]


def test_fixture_provider_overlays_cases_and_rejects_unknown_or_escaping(tmp_path):
    (tmp_path / "base/src").mkdir(parents=True)
    (tmp_path / "base/src/A.java").write_text("class A {}")
    case = tmp_path / "cases/c1"
    (case / "head/src").mkdir(parents=True)
    (case / "head/src/A.java").write_text("class A { int x; }")
    (case / "case.json").write_text(json.dumps({"deleted": []}))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "snapshots": {
                    "1" * 40: {"base": "base"},
                    "2" * 40: {"base": "base", "case": "cases/c1"},
                    "3" * 40: {"base": "../outside"},
                }
            }
        )
    )
    provider = FixtureSourceProvider(manifest)
    head = provider.materialize("2" * 40, tmp_path / "h")
    assert "int x" in (head / "src/A.java").read_text()
    with pytest.raises(SourceError, match="FIXTURE_SNAPSHOT_UNKNOWN"):
        provider.materialize("9" * 40, tmp_path / "x")
    with pytest.raises(SourceError, match="PATH_OUTSIDE_ROOT"):
        provider.materialize("3" * 40, tmp_path / "y")
    assert len(fixture_sha("case:x")) == 40


def test_indexer_errors_are_coded(tmp_path):
    with pytest.raises(IndexerError) as missing:
        run_indexer(tmp_path, tmp_path / "o.json", jar=tmp_path / "x.jar", java="no-such-java-binary")
    assert missing.value.code == "INDEXER_UNAVAILABLE"
