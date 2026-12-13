"""Runtime guard loaded through ``sitecustomize`` inside the sandbox.

The container is the real boundary: it has no network namespace, a read-only
root, and dropped capabilities. This guard adds a second, visible line of
defence so an attempted network call or shell command exits with a stable code
instead of surfacing as an opaque pytest failure. The marker is consumed by the
runner and never returned raw to the study app.
"""

from __future__ import annotations

import os
import sys

_MARKER = "ATLAS_SANDBOX_VIOLATION"
# pytest captures file descriptors 1 and 2 while tests run. Keep a duplicate of
# the real stderr so a violation marker cannot be swallowed by that capture.
_ORIGINAL_STDERR_FD = os.dup(2)

_BLOCKED_EXACT = {
    "os.system",
    "os.exec",
    "os.fork",
    "os.forkpty",
    "os.posix_spawn",
    "os.spawn",
    "os.startfile",
    "subprocess.Popen",
}
_BLOCKED_PREFIXES = ("socket.",)


def _violation(kind: str) -> None:
    try:
        os.write(_ORIGINAL_STDERR_FD, f"\n{_MARKER}:{kind}\n".encode())
    finally:
        os._exit(97)


def _audit(event: str, _args: tuple[object, ...]) -> None:
    if event in _BLOCKED_EXACT:
        _violation("process")
    if event.startswith(_BLOCKED_PREFIXES):
        _violation("network")


sys.addaudithook(_audit)
