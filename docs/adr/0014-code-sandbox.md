# ADR-0014: Isolated code sandbox with a dedicated runner

- Status: Accepted
- Date: 2026-12-13

## Context

ATLAS needs code exercises graded by hidden tests without giving the study
service, the gateway, or student code access to the host, the database, or the
network. The existing stack has one study image, an internal `data` network, and
no container that can start other containers. A code question must still behave
like any other quiz item: deterministic grading, a stored attempt, per-item
feedback, and no hidden-test leakage through the HTTP or MCP surface.

## Decision

Add a dedicated `sandbox` service built from `docker/sandbox/Dockerfile`:

- It joins only the internal `sandbox` network and has no internet access.
- It is the only service that mounts `/var/run/docker.sock`. `study`, `worker`,
  `gateway`, and `router` never receive the socket.
- It exposes `POST /v1/run` with exactly two fields: a registered exercise ID
  and the student's source code. The exercise ID is checked against directories
  baked into the image; the image, command, mounts, network, and test path are
  fixed by the runner, never supplied by the caller.
- Each submission starts a fresh container from the same image with
  `NetworkMode=none`, a read-only root filesystem, `tmpfs` mounts for `/work` and
  `/tmp`, `User=65534:65534`, all capabilities dropped, `no-new-privileges`,
  private IPC, and CPU, memory, PID, and wall-clock limits.
- The study service reaches the runner as `http://sandbox:8090`. Only the runner
  starts exercise containers; the Docker socket stays out of the request path.
- Hidden pytest tests live under `exercises/<exercise-id>/tests` in the runner
  image and are never copied into the study image, the database, or an API
  response. The runner returns a status, short feedback, test counts, and a
  duration. Raw pytest output stays in the runner logs.
- A `sitecustomize` audit hook blocks socket and process-launch audit events with
  a stable marker and exit code. It writes the marker to a saved duplicate of
  stderr so pytest's descriptor capture cannot swallow it. The runner maps that
  exit code to a non-leaking `violation` result.
- The study side keeps an explicit exercise registry and stores only the
  exercise ID, function name, and starter code in the quiz item's `answer_key`.
  Code items use the existing quiz attempt, mastery, review, and audit tables.

The runner process starts as root because the Docker socket is root-equivalent
and Docker needs an owner or group match; exercise containers are the untrusted
boundary and always run as uid/gid 65534. The runner itself runs with a read-only
root filesystem, a small `/tmp` tmpfs, all capabilities dropped,
`no-new-privileges`, and its own CPU, memory, and PID limits. The MCP
`sandbox_run` tool exposes the same runner boundary to tutor agents: it accepts
one registered exercise ID from the token's own course and returns only the
sanitized result. Raw pytest output and hidden tests never cross MCP.

## Consequences

- A code attempt costs one short-lived container and a fixed timeout (15 s
  execution, including container overhead). The HTTP client timeout is 30 s so a
  runner-side timeout still produces structured feedback.
- Adding an exercise means updating two places: the study registry for prompts
  and starter code, and `exercises/<id>/tests` for the hidden tests. Removing it
  from either side fails closed.
- The Docker socket gives the runner host-level power. The runner must stay
  small, own no secrets, publish no port, and remain the only socket holder.
  A socket proxy or a rootless container backend can replace the direct socket
  later without changing the study-side contract.
- Garbage collection is per run: every container is force-removed in a `finally`
  block. Orphaned containers remain possible if the runner is killed mid-run and
  are a future cleanup job.
- The exercise image is the same image as the runner. It contains pytest and the
  hidden tests, and is built by `make dev`, `make up`, or
  `docker compose build sandbox`.
