"""Source snapshot providers.

* FixtureSourceProvider: owned fixture repositories mapped by commit SHA (local demo, CI, benchmark).
* GitHubTarballProvider: downloads the immutable commit tarball, with a short-lived token minted by the
  backend or anonymously for an allowlisted public repository. Enforces size limits and extracts only
  regular .java files and pom.xml (no links, no absolute paths, no traversal). Nothing is built or executed.
"""

import hashlib
import io
import json
import re
import shutil
import tarfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

import httpx

ALLOWED_SUFFIXES = (".java",)
ALLOWED_NAMES = ("pom.xml",)
EXCLUDED_PARTS = {".git", "target", "build", "node_modules", "vendor", "generated"}
JAVA_ROOTS = (("src", "main", "java"), ("src", "test", "java"))
SHA = re.compile(r"[0-9a-f]{40}")


class SourceError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class SourceProvider(Protocol):
    def materialize(self, sha: str, destination: Path) -> Path: ...


def fixture_sha(label: str) -> str:
    """Deterministic synthetic commit SHA used by owned fixtures (not a real git object)."""
    return hashlib.sha1(label.encode("utf-8"), usedforsecurity=False).hexdigest()


@dataclass(frozen=True)
class FixtureSnapshot:
    base_dir: Path
    overlay_dir: Path | None
    deleted: tuple[str, ...]


class FixtureSourceProvider:
    """Manifest format: {"snapshots": {"<sha>": {"base": "repos/x/base", "case": "cases/<id>"}}}."""

    def __init__(self, manifest: Path):
        self.root = manifest.parent
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.snapshots = data["snapshots"]

    def materialize(self, sha: str, destination: Path) -> Path:
        entry = self.snapshots.get(sha)
        if entry is None:
            raise SourceError("FIXTURE_SNAPSHOT_UNKNOWN")
        base = _inside(self.root, self.root / entry["base"])
        shutil.copytree(base, destination, symlinks=False)
        case = entry.get("case")
        if case:
            case_dir = _inside(self.root, self.root / case)
            apply_overlay(case_dir, destination)
        return destination


def apply_overlay(case_dir: Path, destination: Path) -> None:
    head = case_dir / "head"
    if head.is_dir():
        for file in sorted(head.rglob("*")):
            if file.is_file() and not file.is_symlink():
                target = _inside(destination, destination / file.relative_to(head))
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
    case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    for relative in case.get("deleted", []):
        target = _inside(destination, destination / relative)
        target.unlink(missing_ok=True)


def _inside(root: Path, path: Path) -> Path:
    resolved_root = root.resolve()
    resolved = path.resolve()
    if resolved != resolved_root and resolved_root not in resolved.parents:
        raise SourceError("PATH_OUTSIDE_ROOT")
    return resolved


class GitHubTarballProvider:
    def __init__(
        self,
        client: httpx.Client,
        full_name: str,
        token: str | None,
        *,
        api_url: str = "https://api.github.com",
        max_archive_bytes: int = 100_000_000,
        max_extracted_bytes: int = 200_000_000,
        excluded_paths: tuple[str, ...] = (),
    ):
        self.client = client
        self.full_name = full_name
        self.token = token
        self.api_url = api_url.rstrip("/")
        self.max_archive_bytes = max_archive_bytes
        self.max_extracted_bytes = max_extracted_bytes
        self.excluded_paths = excluded_paths
        self.skipped: set[str] = set()  # folders with Java files that were left out as build output

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:  # absent for public repositories (SOURCE_MODE=github-public)
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def merge_base(self, base: str, head: str) -> str | None:
        """The commit the pull request branched from. ``pull_request.base.sha`` is a commit of the base branch
        that may be newer, and comparing with it would show its other commits as reversed by the pull
        request. None when GitHub cannot tell."""
        # The list of files is on page 1 only; the merge base is on every page.
        url = f"{self.api_url}/repos/{self.full_name}/compare/{base}...{head}?per_page=1&page=2"
        try:
            response = self.client.get(url, headers=self._headers(), follow_redirects=True, timeout=30)
            sha = response.json()["merge_base_commit"]["sha"] if response.status_code == 200 else None
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return None
        return sha if isinstance(sha, str) and SHA.fullmatch(sha) else None

    def materialize(self, sha: str, destination: Path) -> Path:
        url = f"{self.api_url}/repos/{self.full_name}/tarball/{sha}"
        buffer = io.BytesIO()
        try:
            with self.client.stream(
                "GET", url, headers=self._headers(), follow_redirects=True, timeout=60
            ) as response:
                if response.status_code == 404:
                    raise SourceError("SOURCE_NOT_FOUND")
                if response.status_code != 200:
                    raise SourceError(f"SOURCE_HTTP_{response.status_code}")
                for chunk in response.iter_bytes():
                    buffer.write(chunk)
                    if buffer.tell() > self.max_archive_bytes:
                        raise SourceError("SOURCE_ARCHIVE_TOO_LARGE")
        except httpx.TransportError as error:
            raise SourceError("SOURCE_UNAVAILABLE") from error
        buffer.seek(0)
        extract_safely(buffer, destination, self.max_extracted_bytes, self.excluded_paths, self.skipped)
        return destination


def _build_output(parts: tuple[str, ...]) -> str | None:
    """The build-output or vendored folder a file is in. Below a Java source root the same names are ordinary
    packages, e.g. ``src/main/java/com/acme/vendor``."""
    for i, part in enumerate(parts[:-1]):
        if parts[i : i + 3] in JAVA_ROOTS:
            return None
        if part in EXCLUDED_PARTS:
            return "/".join(parts[: i + 1])
    return None


def extract_safely(
    archive: io.BytesIO,
    destination: Path,
    max_bytes: int,
    excluded_paths: tuple[str, ...] = (),
    skipped: set[str] | None = None,
) -> int:
    """Extract only regular, allow-listed files; strip GitHub's top-level folder. Returns file count and
    adds the build-output folders that held Java files to ``skipped``."""
    destination.mkdir(parents=True, exist_ok=True)
    total = 0
    count = 0
    try:
        with tarfile.open(fileobj=archive, mode="r:gz") as tar:
            for member in tar:
                if not member.isfile():
                    continue  # skips symlinks, hardlinks, devices and directories
                parts = PurePosixPath(member.name).parts[1:]
                if not parts or any(p in ("..", "") or p.startswith("/") for p in parts):
                    continue
                folder = _build_output(parts)
                if folder is not None:
                    if skipped is not None and parts[-1].endswith(ALLOWED_SUFFIXES):
                        skipped.add(folder)
                    continue
                if any("/".join(parts).startswith(f"{excluded}/") for excluded in excluded_paths):
                    continue
                name = parts[-1]
                if not (name.endswith(ALLOWED_SUFFIXES) or name in ALLOWED_NAMES):
                    continue
                total += member.size
                if total > max_bytes:
                    raise SourceError("SOURCE_EXTRACTED_TOO_LARGE")
                target = _inside(destination, destination.joinpath(*parts))
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is None:
                    continue
                with source, open(target, "wb") as handle:
                    shutil.copyfileobj(source, handle)
                count += 1
    except (tarfile.TarError, EOFError, zlib.error) as error:  # the last two: cut or damaged gzip data
        raise SourceError("SOURCE_ARCHIVE_INVALID") from error
    return count
