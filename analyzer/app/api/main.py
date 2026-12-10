from fastapi import FastAPI

from app.pipeline import ANALYSIS_VERSION

app = FastAPI(title="CodeScope Analyzer", version="0.2.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness only; worker readiness is exposed by the worker's own metrics endpoint."""
    return {"status": "UP", "analysisVersion": ANALYSIS_VERSION}
