"""Runs selected tests of one snapshot in a fresh, hardened, network-less container (ADR 0009).

This module is the policy enforcement point: the socket proxy limits which Engine API sections exist, but only
`container_spec` decides the flags, so every hardening value is fixed here and unit-tested one by one."""

import io
import re
import tarfile
import uuid
from dataclasses import dataclass, replace

from app.execution.model import Outcome
from app.execution.surefire import NOT_REPORTED, maven_filter, parse_reports
from app.runner.docker_api import DockerApi, DockerError

REPORTS = "/workspace/src/target/surefire-reports"
BUILD_FAILED = "build failed before tests ran"
TIMED_OUT = "run exceeded the time limit"
_CONTROL = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")


@dataclass(frozen=True)
class SandboxLimits:
    timeout_s: float = 180.0
    memory_bytes: int = 1 << 30
    nano_cpus: int = 10**9
    pids: int = 256
    max_report_bytes: int = 5_000_000
    max_log_chars: int = 4000
    max_snapshot_bytes: int = 200_000_000


@dataclass(frozen=True)
class SandboxResult:
    outcomes: dict[str, Outcome]
    exit_code: int | None
    log_excerpt: str
    image_digest: str
    timed_out: bool


def container_spec(
    image: str, volume: str, labels: dict[str, str], limits: SandboxLimits, command: list[str]
) -> dict:
    return {
        "Image": image,
        "Cmd": command,
        "User": "10001:10001",
        "WorkingDir": "/workspace",
        "Labels": labels,
        "NetworkDisabled": True,
        "HostConfig": {
            "NetworkMode": "none",
            "ReadonlyRootfs": True,
            "CapDrop": ["ALL"],
            "SecurityOpt": ["no-new-privileges:true"],
            "Privileged": False,
            "PidsLimit": limits.pids,
            "Memory": limits.memory_bytes,
            "MemorySwap": limits.memory_bytes,
            "NanoCpus": limits.nano_cpus,
            "Tmpfs": {"/tmp": "size=64m,noexec,nosuid,nodev"},  # noqa: S108 - sandbox tmpfs, not host /tmp
            "Mounts": [{"Type": "volume", "Source": volume, "Target": "/workspace"}],
            "LogConfig": {"Type": "json-file", "Config": {"max-size": "1m", "max-file": "1"}},
        },
    }


def repack_snapshot(snapshot_gz: bytes, max_bytes: int) -> bytes:
    """tar.gz of a snapshot root -> plain tar under `src/` for the archive API. Only regular files and
    directories are kept; absolute or parent-relative names are rejected; total size is bounded."""
    out, total = io.BytesIO(), 0
    try:
        source = tarfile.open(fileobj=io.BytesIO(snapshot_gz), mode="r:gz")
    except (tarfile.TarError, OSError, EOFError) as error:
        raise ValueError("snapshot is not a tar.gz archive") from error
    with source, tarfile.open(fileobj=out, mode="w") as target:
        top = tarfile.TarInfo("src")
        top.type, top.mode, top.uid, top.gid = tarfile.DIRTYPE, 0o755, 10001, 10001
        target.addfile(top)
        for member in source:
            name = member.name.removeprefix("./").rstrip("/")
            parts = name.split("/")
            if name.startswith("/") or ".." in parts or "\\" in name:
                raise ValueError("unsafe path in snapshot")
            if not (member.isfile() or member.isdir()) or name in ("", "."):
                continue
            total += member.size
            if total > max_bytes:
                raise ValueError("snapshot exceeds the size limit")
            clean = tarfile.TarInfo("src/" + name)
            clean.size, clean.mode, clean.type = member.size, 0o755 if member.isdir() else 0o644, member.type
            clean.uid = clean.gid = 10001
            target.addfile(clean, source.extractfile(member) if member.isfile() else None)
    return out.getvalue()


def _reports(tar_bytes: bytes | None, max_bytes: int) -> dict[str, bytes]:
    if not tar_bytes:
        return {}
    files, total = {}, 0
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        for member in tar:
            if member.isfile() and member.name.endswith(".xml"):
                total += member.size
                if total > max_bytes:
                    return {"oversized.xml": b"x" * (max_bytes + 1)}
                files[member.name] = tar.extractfile(member).read()
    return files


def _excerpt(log: str, limit: int) -> str:
    return _CONTROL.sub("", log)[-limit:]


def run(
    api: DockerApi, image: str, env: str, snapshot_gz: bytes, test_ids: list[str], limits: SandboxLimits
) -> SandboxResult:
    packed = repack_snapshot(snapshot_gz, limits.max_snapshot_bytes)
    run_id = uuid.uuid4().hex[:12]
    volume = f"codescope-run-{run_id}"
    labels = {"codescope.env": env, "codescope.run": run_id}
    container = None
    api.create_volume(volume, labels)
    try:
        digest = api.image_digest(image)
        spec = container_spec(image, volume, labels, limits, [maven_filter(test_ids)])
        container = api.create_container(volume, spec)
        api.put_archive(container, "/workspace", packed)
        api.start(container)
        exit_code = api.wait(container, limits.timeout_s)
        timed_out = exit_code is None
        if timed_out:
            api.kill(container)
        log = api.logs(container, limits.max_log_chars * 4)
        reports = _reports(
            api.get_archive(container, REPORTS, limits.max_report_bytes * 2), limits.max_report_bytes
        )
    finally:
        if container is not None:
            _quietly(api.remove_container, container)
        _quietly(api.remove_volume, volume)
    outcomes = parse_reports(reports, test_ids, limits.max_report_bytes)
    if not reports and not timed_out and exit_code != 0:
        outcomes = {t: Outcome("ERROR", None, BUILD_FAILED) for t in test_ids}
    elif timed_out:
        outcomes = {
            t: (replace(o, status="TIMEOUT", reason=TIMED_OUT) if o.reason == NOT_REPORTED else o)
            for t, o in outcomes.items()
        }
    return SandboxResult(outcomes, exit_code, _excerpt(log, limits.max_log_chars), digest, timed_out)


def cleanup_orphans(api: DockerApi, env: str) -> int:
    """Removes containers and volumes left by a crashed runner of this environment only."""
    containers, volumes = api.list_labeled(f"codescope.env={env}")
    for container in containers:
        _quietly(api.remove_container, container)
    for volume in volumes:
        _quietly(api.remove_volume, volume)
    return len(containers) + len(volumes)


def _quietly(operation, target: str) -> None:
    try:
        operation(target)
    except DockerError:
        pass
