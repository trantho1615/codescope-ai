"""Worker configuration from environment variables. Secrets are only read here, never logged."""

import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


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
    max_depth: int = 3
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
    api_key: str = field(default="", repr=False)
    timeout_s: float = 60.0
    max_output_tokens: int = 2000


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
                max_depth=int(os.environ.get("IMPACT_MAX_DEPTH", "3")),
                indexer_timeout_s=float(os.environ.get("INDEXER_TIMEOUT_SECONDS", "120")),
            ),
            llm=LlmSettings(
                enabled=llm_enabled,
                provider=os.environ.get("LLM_PROVIDER", "disabled") if llm_enabled else "disabled",
                model=os.environ.get("LLM_MODEL", ""),
                api_key=os.environ.get("LLM_API_KEY", ""),
            ),
            metrics_port=int(os.environ.get("WORKER_METRICS_PORT", "9100")),
        )
