# syntax=docker/dockerfile:1.7

FROM node:22-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.11.3 AS uv

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY --from=uv /uv /uvx /bin/
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gosu git libgl1 libglib2.0-0 libgomp1 postgresql-client restic \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

COPY alembic.ini ./
COPY migrations ./migrations
COPY docker/entrypoint.sh /usr/local/bin/atlas-entrypoint
COPY --from=frontend /build/frontend/dist /app/static

RUN chmod +x /usr/local/bin/atlas-entrypoint \
    && useradd --create-home --uid 10001 atlas \
    && chown -R atlas:atlas /app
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
