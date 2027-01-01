"""Minimal Docker Engine API client (HTTP, through the restricted socket proxy). Only the calls the sandbox
needs: volumes, containers, archives, logs and image inspect. No exec, build, pull or network call."""

import json
import struct

import httpx

API = "/v1.47"


class DockerError(RuntimeError):
    def __init__(self, operation: str, status: int | None = None):
        super().__init__(f"{operation} failed" + (f" ({status})" if status else ""))
        self.operation = operation


class DockerApi:
    def __init__(self, client: httpx.Client):
        self.client = client

    def _call(self, operation: str, method: str, path: str, ok=(200, 201, 204), **kwargs) -> httpx.Response:
        try:
            response = self.client.request(method, API + path, **kwargs)
        except httpx.HTTPError as error:
            raise DockerError(operation) from error
        if response.status_code not in ok:
            raise DockerError(operation, response.status_code)
        return response

    def create_volume(self, name: str, labels: dict[str, str]) -> None:
        self._call("volume create", "POST", "/volumes/create", json={"Name": name, "Labels": labels})

    def remove_volume(self, name: str) -> None:
        self._call("volume remove", "DELETE", f"/volumes/{name}", ok=(204, 404), params={"force": "true"})

    def create_container(self, name: str, spec: dict) -> str:
        return self._call(
            "container create", "POST", "/containers/create", params={"name": name}, json=spec
        ).json()["Id"]

    def put_archive(self, container: str, path: str, tar_bytes: bytes) -> None:
        self._call(
            "archive upload",
            "PUT",
            f"/containers/{container}/archive",
            params={"path": path},
            content=tar_bytes,
            headers={"Content-Type": "application/x-tar"},
        )

    def start(self, container: str) -> None:
        self._call("container start", "POST", f"/containers/{container}/start", ok=(204, 304))

    def wait(self, container: str, timeout_s: float) -> int | None:
        """Exit code, or None when the container is still running after timeout_s."""
        try:
            response = self.client.post(f"{API}/containers/{container}/wait", timeout=timeout_s)
        except httpx.TimeoutException:
            return None
        except httpx.HTTPError as error:
            raise DockerError("container wait") from error
        if response.status_code != 200:
            raise DockerError("container wait", response.status_code)
        return int(response.json().get("StatusCode", -1))

    def kill(self, container: str) -> None:
        self._call("container kill", "POST", f"/containers/{container}/kill", ok=(204, 404, 409))

    def logs(self, container: str, max_bytes: int) -> str:
        response = self._call(
            "container logs",
            "GET",
            f"/containers/{container}/logs",
            params={"stdout": "1", "stderr": "1", "tail": "400"},
        )
        return demultiplex(response.content)[-max_bytes:]

    def get_archive(self, container: str, path: str, max_bytes: int) -> bytes | None:
        """Tar of `path`, None when it does not exist. Raises when larger than max_bytes."""
        with self.client.stream(
            "GET", f"{API}/containers/{container}/archive", params={"path": path}
        ) as response:
            if response.status_code == 404:
                return None
            if response.status_code != 200:
                raise DockerError("archive download", response.status_code)
            data = bytearray()
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > max_bytes:
                    raise DockerError("archive download too large")
            return bytes(data)

    def remove_container(self, container: str) -> None:
        self._call(
            "container remove",
            "DELETE",
            f"/containers/{container}",
            ok=(204, 404),
            params={"force": "true", "v": "true"},
        )

    def image_digest(self, image: str) -> str:
        data = self._call("image inspect", "GET", f"/images/{image}/json").json()
        digests = data.get("RepoDigests") or []
        return (digests[0].split("@", 1)[1] if digests else data["Id"])[:100]

    def list_labeled(self, label: str) -> tuple[list[str], list[str]]:
        filters = json.dumps({"label": [label]})
        containers = self._call(
            "container list", "GET", "/containers/json", params={"all": "true", "filters": filters}
        )
        volumes = self._call("volume list", "GET", "/volumes", params={"filters": filters})
        return [c["Id"] for c in containers.json()], [v["Name"] for v in volumes.json().get("Volumes") or []]


def demultiplex(raw: bytes) -> str:
    """Decode Docker's stdout/stderr multiplexed log stream (8-byte frame headers); falls back to raw text."""
    out, i = bytearray(), 0
    while i + 8 <= len(raw) and raw[i] in (0, 1, 2) and raw[i + 1 : i + 4] == b"\0\0\0":
        (size,) = struct.unpack(">I", raw[i + 4 : i + 8])
        out += raw[i + 8 : i + 8 + size]
        i += 8 + size
    if i == 0:
        out = bytearray(raw)
    return out.decode("utf-8", errors="replace")
