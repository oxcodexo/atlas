# syntax=docker/dockerfile:1.7

# One image serves two roles: the trusted runner process and the untrusted
# exercise containers it starts from the Docker socket. Exercise containers are
# created with User=65534:65534, a read-only root, and tmpfs workspaces by
# ``atlas.sandbox_runner``; the runner itself needs the socket and therefore
# starts as root, with all capabilities dropped by Compose.
FROM python:3.13-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install --no-cache-dir --no-compile \
    "fastapi>=0.115,<1" \
    "httpx>=0.28,<1" \
    "pytest>=8.3,<9" \
    "uvicorn>=0.34,<1"

WORKDIR /app
COPY src/atlas/__init__.py src/atlas/sandbox_runner.py /app/atlas/
COPY exercises /opt/atlas/exercises
COPY docker/sandbox/sitecustomize.py /opt/atlas/guard/sitecustomize.py
COPY docker/sandbox/run_sandbox.py /opt/atlas/run_sandbox.py

RUN chmod -R a+rX /opt/atlas /app

EXPOSE 8090
CMD ["uvicorn", "atlas.sandbox_runner:app", "--host", "0.0.0.0", "--port", "8090"]
