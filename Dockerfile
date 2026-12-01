# Multi-stage build: uv resolves the locked dependencies into a venv, which is
# copied into a slim runtime image without uv or build tooling.
FROM python:3.13-slim AS builder

# Set by CI from the git tag (e.g. 0.2.0). Local builds without it report 0.0.0.
ARG VERSION=""

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Dependencies first (cached layer), then the project itself.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# The project is built without the uv cache so the version from VERSION is never
# taken from a previously cached wheel.
COPY src ./src
RUN if [ -n "$VERSION" ]; then export SETUPTOOLS_SCM_PRETEND_VERSION="$VERSION"; fi \
    && uv sync --frozen --no-dev --no-editable --no-cache


FROM python:3.13-slim AS runtime

ARG VERSION=""

LABEL org.opencontainers.image.title="gplugd-exporter" \
      org.opencontainers.image.description="Prometheus exporter for the gPlugD (Tasmota) smart meter interface." \
      org.opencontainers.image.version="${VERSION}"

RUN useradd --create-home --uid 10001 exporter

COPY --from=builder /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    GPLUGD_EXPORTER_PORT=9102

USER exporter

EXPOSE 9102

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/metrics' % os.environ.get('GPLUGD_EXPORTER_PORT', '9102'), timeout=4)" || exit 1

ENTRYPOINT ["gplugd-exporter"]
