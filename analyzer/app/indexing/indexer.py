"""Runs the java-indexer CLI as a controlled subprocess. Python never parses Java itself."""

import json
import subprocess
from pathlib import Path

from jsonschema import ValidationError

from app.contracts import schemas


class IndexerError(RuntimeError):
    """Indexing failed; ``code`` is a stable, non-sensitive error code."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def run_indexer(root: Path, out: Path, *, jar: Path, java: str = "java", timeout_s: float = 120.0) -> dict:
    command = [
        java,
        "-XX:+UseSerialGC",
        "-Xmx1g",
        "-jar",
        str(jar),
        "--root",
        str(root),
        "--out",
        str(out),
    ]
    try:
        # Fixed argv, no shell: repository content never reaches a command line.
        completed = subprocess.run(
            command, capture_output=True, timeout=timeout_s, check=False, stdin=subprocess.DEVNULL
        )
    except subprocess.TimeoutExpired as error:
        raise IndexerError("INDEXER_TIMEOUT") from error
    except OSError as error:
        raise IndexerError("INDEXER_UNAVAILABLE") from error
    if completed.returncode < 0:  # ended by a signal, e.g. 9 from the kernel's out-of-memory killer
        raise IndexerError(f"INDEXER_KILLED_{-completed.returncode}")
    if completed.returncode != 0:
        raise IndexerError(f"INDEXER_EXIT_{completed.returncode}")
    try:
        artifact = json.loads(out.read_text(encoding="utf-8"))
        schemas.validator(schemas.INDEX).validate(artifact)
    except (OSError, ValueError, ValidationError) as error:
        raise IndexerError("INDEXER_INVALID_OUTPUT") from error
    return artifact
