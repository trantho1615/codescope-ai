"""Images and CI install from the pinned requirements files, not from pyproject.toml. A pin bumped in
pyproject.toml alone (as a bot update may do) would silently never ship, so both must agree."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _pins(lines) -> dict[str, str]:
    pins = {}
    for line in lines:
        match = re.fullmatch(r"\s*([A-Za-z0-9_.-]+)==([^\s;#]+)\s*", line)
        if match:
            pins[_normalise(match.group(1))] = match.group(2)
    return pins


def _lock(name: str) -> dict[str, str]:
    return _pins((ROOT / name).read_text(encoding="utf-8").splitlines())


def test_every_pyproject_pin_matches_the_requirements_files():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    runtime = _pins(project["dependencies"])
    dev = _pins(project["optional-dependencies"]["dev"])
    assert runtime and dev
    runtime_lock, dev_lock = _lock("requirements.txt"), _lock("requirements-dev.txt")
    drift = {
        name: (version, runtime_lock.get(name))
        for name, version in runtime.items()
        if runtime_lock.get(name) != version
    }
    drift |= {
        name: (version, dev_lock.get(name))
        for name, version in (runtime | dev).items()
        if dev_lock.get(name) != version
    }
    assert not drift, f"pyproject pin vs requirements file (run scripts/lock-python.py): {drift}"
