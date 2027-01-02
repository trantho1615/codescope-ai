"""Worker configuration from environment variables. Secrets are only read here, never logged."""

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


def _float_or_none(name: str) -> float | None:
    value = os.environ.get(name, "").strip()
    return float(value) if value else None


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    if value.lower() not in {"true", "false"}:
        raise ValueError(f"{name} must be true or false")
    return value.lower() == "true"


def _default_work_dir() -> str:
    return str(Path(tempfile.gettempdir()) / "codescope-work")


@dataclass(frozen=True)
class AnalysisLimits:
    max_depth: int = 5  # calls; dispatch steps are free (ADR 0010)
    max_impacted_nodes: int = 2000
    max_result_nodes: int = 2000
    max_changed_files: int = 200
    indexer_timeout_s: float = 120.0
    archive_max_bytes: int = 100_000_000
    extracted_max_bytes: int = 200_000_000


@dataclass(frozen=True)
class LlmSettings:
    enabled: bool = False
    provider: str = "disabled"
    model: str = ""
    base_url: str = ""
    api_key: str = field(default="", repr=False)
    timeout_s: float = 60.0
    max_output_tokens: int = 2000
    # Optional USD prices per million tokens, used only to estimate cost in llmInvocations.
    input_usd_per_mtok: float | None = None
    output_usd_per_mtok: float | None = None


@dataclass(frozen=True)
class RunnerSettings:
    """Isolated test runner (ADR 0009). Off unless RUNNER_ENABLED=true and the repository is allowlisted."""

    enabled: bool = False
    url: str = ""
    token: str = field(default="", repr=False)
    allowlist: tuple[str, ...] = ()
    max_tests: int = 20
    timeout_s: float = 180.0

    def allows(self, source: dict) -> bool:
        if not self.enabled:
            return False
        if source["kind"] == "fixture":
            return "fixture:*" in self.allowlist
        return source.get("fullName", "").lower() in {a.lower() for a in self.allowlist}


@dataclass(frozen=True)
class Settings:
    backend_url: str
    worker_token: str = field(repr=False)
    indexer_jar: Path
    java_bin: str
    work_dir: Path
    fixture_manifest: Path | None
    limits: AnalysisLimits
    llm: LlmSettings
    metrics_port: int
    runner: RunnerSettings = RunnerSettings()

    @staticmethod
    def from_env() -> "Settings":
        llm_enabled = _bool("LLM_ENABLED", False)
        manifest = os.environ.get("FIXTURE_MANIFEST")
        return Settings(
            backend_url=os.environ.get("BACKEND_URL", "http://localhost:8080").rstrip("/"),
            worker_token=os.environ["WORKER_TOKEN"],
            indexer_jar=Path(os.environ.get("INDEXER_JAR", "java-indexer/target/java-indexer.jar")),
            java_bin=os.environ.get("JAVA_BIN", "java"),
            work_dir=Path(os.environ.get("ANALYSIS_WORK_DIR", _default_work_dir())),
            fixture_manifest=Path(manifest) if manifest else None,
            limits=AnalysisLimits(
                max_depth=int(os.environ.get("IMPACT_MAX_DEPTH", "5")),
                indexer_timeout_s=float(os.environ.get("INDEXER_TIMEOUT_SECONDS", "120")),
            ),
            llm=LlmSettings(
                enabled=llm_enabled,
                provider=os.environ.get("LLM_PROVIDER", "disabled") if llm_enabled else "disabled",
                model=os.environ.get("LLM_MODEL", ""),
                base_url=os.environ.get("LLM_BASE_URL", "").rstrip("/"),
                api_key=os.environ.get("LLM_API_KEY", ""),
                input_usd_per_mtok=_float_or_none("LLM_INPUT_USD_PER_MTOK"),
                output_usd_per_mtok=_float_or_none("LLM_OUTPUT_USD_PER_MTOK"),
            ),
            metrics_port=int(os.environ.get("WORKER_METRICS_PORT", "9100")),
            runner=_runner_settings(),
        )


def _runner_settings() -> RunnerSettings:
    enabled = _bool("RUNNER_ENABLED", False)
    if not enabled:
        return RunnerSettings()
    token = os.environ.get("RUNNER_TOKEN", "")
    if len(token) < 16:
        raise ValueError("RUNNER_TOKEN must be set (16+ characters) when RUNNER_ENABLED=true")
    allowlist = tuple(
        a.strip() for a in os.environ.get("RUNNER_REPOSITORY_ALLOWLIST", "").split(",") if a.strip()
    )
    return RunnerSettings(
        enabled=True,
        url=os.environ.get("RUNNER_URL", "http://test-runner:8090").rstrip("/"),
        token=token,
        allowlist=allowlist,
        max_tests=max(1, min(100, int(os.environ.get("RUNNER_MAX_TESTS", "20")))),
        timeout_s=float(os.environ.get("RUNNER_TIMEOUT_SECONDS", "180")),
    )
