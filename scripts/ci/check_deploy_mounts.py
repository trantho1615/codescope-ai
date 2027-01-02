"""Fails when a deployed service bind-mounts a host path other than the Docker socket (see the runbook)."""

import json
import sys
from pathlib import Path

ALLOWED = {"/var/run/docker.sock"}


def main(path: str) -> int:
    services = json.loads(Path(path).read_text(encoding="utf-8"))["services"]
    bad = [
        f"{name}: {mount['source']}"
        for name, service in services.items()
        for mount in service.get("volumes", [])
        if mount["type"] == "bind" and mount["source"] not in ALLOWED
    ]
    for line in bad:
        print(f"::error::host bind mount in a deployment: {line}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
