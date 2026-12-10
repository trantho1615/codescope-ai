# syntax=docker/dockerfile:1.7
FROM maven:3.9.16-eclipse-temurin-25 AS indexer
WORKDIR /workspace
COPY pom.xml ./
COPY backend/pom.xml backend/pom.xml
COPY java-indexer/pom.xml java-indexer/pom.xml
# Same 429/503 handling as the backend image (see backend.Dockerfile).
COPY .mvn .mvn
RUN --mount=type=cache,target=/root/.m2 \
    for attempt in 1 2 3 4; do \
      mvn -B -q -pl java-indexer dependency:go-offline && break; \
      echo "dependency download failed (attempt ${attempt}), retrying"; sleep $((attempt * 30)); \
    done
COPY java-indexer ./java-indexer
RUN --mount=type=cache,target=/root/.m2 mvn -B -q -pl java-indexer package -DskipTests

FROM python:3.13.18-slim-trixie AS deps
COPY analyzer/requirements.lock /tmp/requirements.lock
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.lock

FROM python:3.13.18-slim-trixie
ARG APP_VERSION=dev
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="codescope-analyzer" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}"
# Patch OS packages, then remove installers the runtime never uses (pip/setuptools carry their own CVEs).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*  && rm -rf /usr/local/lib/python3.13/site-packages/pip* /usr/local/lib/python3.13/site-packages/setuptools*            /usr/local/bin/pip* /usr/local/bin/idle* /usr/local/bin/pydoc*
# The worker runs the Java indexer as a subprocess, so it needs a JRE (copied, not apt-installed).
COPY --from=eclipse-temurin:25.0.5.1_2-jre-noble /opt/java/openjdk /opt/java/openjdk
COPY --from=deps /opt/venv /opt/venv
RUN rm -rf /opt/venv/lib/python3.13/site-packages/pip* /opt/venv/lib/python3.13/site-packages/setuptools* /opt/venv/bin/pip*
ENV PATH="/opt/venv/bin:/opt/java/openjdk/bin:${PATH}" \
    JAVA_HOME=/opt/java/openjdk \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    CODESCOPE_CONTRACTS_DIR=/app/contracts \
    INDEXER_JAR=/app/java-indexer.jar \
    ANALYSIS_WORK_DIR=/tmp/codescope-work \
    APP_VERSION=${APP_VERSION}
WORKDIR /app
COPY --from=indexer /workspace/java-indexer/target/java-indexer.jar /app/java-indexer.jar
COPY contracts /app/contracts
COPY analyzer/app /app/app
# Owned fixtures for SOURCE_MODE=fixture (demo, CI e2e, smoke). No third-party code is shipped.
COPY benchmark/manifest.json /app/benchmark/manifest.json
COPY benchmark/fixtures/repos /app/benchmark/fixtures/repos
COPY benchmark/cases /app/benchmark/cases
USER 10001:10001
EXPOSE 8000 9100
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
