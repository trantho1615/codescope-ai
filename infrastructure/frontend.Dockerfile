# syntax=docker/dockerfile:1.7
FROM node:24.23.0-alpine AS build
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-fund --no-audit
COPY frontend ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.31.7-alpine
ARG APP_VERSION=dev
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="codescope-frontend" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}"
# The base image lags Alpine security fixes; apply them at build time.
USER root
RUN apk upgrade --no-cache
USER 101
COPY infrastructure/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /ui/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=3 CMD wget -qO- http://127.0.0.1:8080/healthz >/dev/null || exit 1
