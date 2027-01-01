# syntax=docker/dockerfile:1.7
# Isolated test sandbox (ADR 0009). Runs selected tests of an allowlisted, owned repository with no network:
# every dependency and Maven plugin the owned fixtures need is resolved here, at image build time, from our own
# fixture sources, and kept read-only under /opt/m2. The analysed snapshot is copied into /workspace at run time.
FROM maven:3.9.16-eclipse-temurin-25 AS warm
COPY benchmark/fixtures/repos/orders-service/base /warm/orders-service
COPY benchmark/fixtures/repos/inventory-service/base /warm/inventory-service
RUN for dir in /warm/orders-service /warm/inventory-service; do \
      ok=""; \
      for attempt in 1 2 3 4; do \
        if mvn -B -q -f "$dir/pom.xml" -Dmaven.repo.local=/opt/m2 test; then ok=1; break; fi; \
        echo "warm-up failed (attempt ${attempt}), retrying"; sleep $((attempt * 30)); \
      done; \
      test -n "$ok" || exit 1; \
    done \
    && find /opt/m2 -name '_remote.repositories' -delete \
    && find /opt/m2 -name '*.lastUpdated' -delete

FROM maven:3.9.16-eclipse-temurin-25
ARG APP_VERSION=local
ARG VCS_REF=local
LABEL org.opencontainers.image.title="codescope-test-sandbox" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}"
COPY --from=warm /opt/m2 /opt/m2
COPY infrastructure/run-tests.sh /usr/local/bin/run-tests
RUN chmod 0555 /usr/local/bin/run-tests && chmod -R a-w /opt/m2 \
    && groupadd --gid 10001 sandbox && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin sandbox \
    && mkdir /workspace && chown 10001:10001 /workspace
ENV MAVEN_CONFIG="" HOME=/tmp
USER 10001:10001
WORKDIR /workspace
ENTRYPOINT ["/usr/local/bin/run-tests"]
