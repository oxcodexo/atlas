# syntax=docker/dockerfile:1.7

FROM node:22-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.11.3 AS uv

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gosu git libgomp1 postgresql-client restic \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 atlas

COPY pyproject.toml uv.lock README.md ./
# Install dependencies in a layer separate from src so source-only rebuilds
# reuse the large dependency layer. Use a build-local uv cache with hardlinks
# so the venv shares cache inodes instead of duplicating them, then remove the
# cache in the same layer so it never ships or remains in BuildKit's cache.
# This lowers the build's peak disk use on constrained hosts. Clean test
# suites, torch C++ headers and test binaries in the same layer so they never
# become part of the image. Torch's CPU wheel ships them, but Docling only
# needs the runtime libraries.
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    uv sync --frozen --no-dev --no-install-project \
        --link-mode hardlink --cache-dir /tmp/uv-cache \
    && rm -rf /tmp/uv-cache \
    && find /app/.venv -type d -name tests -prune -exec rm -rf {} + \
    && rm -rf /app/.venv/lib/python3.13/site-packages/torch/test \
        /app/.venv/lib/python3.13/site-packages/torch/include \
        /app/.venv/lib/python3.13/site-packages/torch/bin/protoc* \
        /app/.venv/lib/python3.13/site-packages/torch/bin/test_* \
        /app/.venv/lib/python3.13/site-packages/torch/bin/*Test \
        /app/.venv/lib/python3.13/site-packages/torch/lib/*test*.so

COPY --chown=atlas:atlas src ./src
# The locked runtime dependencies are already installed in the layer above.
# Install only the local project wheel here; a second full `uv sync` would
# re-check and potentially recopy the large dependency set at build time.
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv pip install --python /app/.venv/bin/python --no-deps .

COPY --chown=atlas:atlas alembic.ini ./
COPY --chown=atlas:atlas migrations ./migrations
COPY --chmod=755 docker/entrypoint.sh /usr/local/bin/atlas-entrypoint
COPY --chown=atlas:atlas --from=frontend /build/frontend/dist /app/static

ENV ATLAS_STATIC_DIR=/app/static

EXPOSE 8000
ENTRYPOINT ["atlas-entrypoint"]
# Only loopback host ports are published for direct local access; the Caddy
# edge reaches this service over the Docker edge network. Compose supplies
# FORWARDED_ALLOW_IPS for loopback and private Docker networks so Caddy's
# X-Forwarded-Proto yields an HTTPS request scheme and Secure cookies. Caddy
# strips spoofed forwarding headers and records the real client IP. Never
# publish a non-loopback host port for this service.
CMD ["uvicorn", "atlas.asgi:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
