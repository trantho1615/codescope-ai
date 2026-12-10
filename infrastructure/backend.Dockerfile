# syntax=docker/dockerfile:1.7
FROM maven:3.10.0-eclipse-temurin-27 AS build
WORKDIR /workspace
# Dependency layer first: changes to sources do not re-download the world.
COPY pom.xml ./
COPY backend/pom.xml backend/pom.xml
COPY java-indexer/pom.xml java-indexer/pom.xml
RUN --mount=type=cache,target=/root/.m2 mvn -B -q -pl backend -am dependency:go-offline -DexcludeReactor=true || true
COPY contracts ./contracts
COPY backend ./backend
COPY java-indexer ./java-indexer
RUN --mount=type=cache,target=/root/.m2 mvn -B -q -pl backend -am package -DskipTests

FROM eclipse-temurin:25.0.5.1_2-jre-noble
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
ARG APP_VERSION=dev
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="codescope-backend" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.source="https://github.com/trantho1615/codescope-ai"
ENV APP_VERSION=${APP_VERSION} \
    JAVA_TOOL_OPTIONS="-XX:MaxRAMPercentage=75 -XX:+ExitOnOutOfMemoryError -Duser.timezone=UTC"
WORKDIR /app
COPY --from=build /workspace/backend/target/backend.jar app.jar
COPY --chmod=0755 infrastructure/healthcheck-http.sh /usr/local/bin/healthcheck-http
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=6 \
  CMD ["healthcheck-http", "8080", "/actuator/health/readiness"]
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
