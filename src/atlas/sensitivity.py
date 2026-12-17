"""One policy boundary for content that must stay on this machine.

Sensitivity is a property of a source (or of a wiki page's frontmatter). The
matrix is deliberately small and enforced in one place:

``course``
    May be stored, converted locally, embedded through 9Router, published to the
    agent-readable wiki, and returned by MCP.

``personal`` / ``restricted``
    May be stored, converted locally with Docling, and read in the owner's
    study UI and owner-local search. They must never be sent to 9Router,
    LlamaParse, embeddings, or an agent/MCP surface.

Every boundary asks this module instead of comparing strings, so a new caller
cannot accidentally invent its own rule.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from atlas.models import AuditLog

Sensitivity = Literal["course", "personal", "restricted"]
SENSITIVITY_VALUES: tuple[str, ...] = ("course", "personal", "restricted")
SENSITIVE: tuple[str, ...] = ("personal", "restricted")
COURSE_SENSITIVITY = "course"


def is_sensitive(sensitivity: str) -> bool:
    """Return whether a sensitivity value is local-only.

    Unknown values fail closed: only a blank frontmatter value (treated as
    ``course``) and the explicit ``course`` value are non-sensitive.
    """

    return sensitivity not in ("", COURSE_SENSITIVITY)


def frontmatter_sensitivity(frontmatter: Mapping[str, Any] | None) -> str:
    """Read the normalized sensitivity declared by wiki frontmatter."""

    value = (frontmatter or {}).get("sensitivity")
    return str(value or "").lower()


def may_leave_machine(sensitivity: str) -> bool:
    """Only course material may cross any cloud or agent boundary.

    That includes 9Router chat and embeddings, LlamaParse, evidence placed in
    a draft prompt, publication into the agent-readable wiki, and MCP reads.
    """

    return sensitivity == COURSE_SENSITIVITY


def blocked_details(
    *,
    boundary: str,
    sensitivity: str,
    **extra: Any,
) -> dict[str, Any]:
    """Stable details attached to a boundary error or blocked-content audit row."""

    return {"boundary": boundary, "sensitivity": sensitivity, **extra}


async def audit_blocked(
    session: AsyncSession,
    *,
    actor: str,
    boundary: str,
    target_type: str,
    target_id: str,
    sensitivity: str,
    **extra: Any,
) -> None:
    """Record one attempted crossing of the sensitivity boundary.

    Normal local reads are not audited; only an explicit attempt to send
    sensitive content to a cloud or agent boundary reaches this helper. The
    row is committed immediately so it survives the error returned to the
    caller.
    """

    details = blocked_details(boundary=boundary, sensitivity=sensitivity, **extra)
    session.add(
        AuditLog(
            actor=actor,
            action="sensitivity.blocked",
            target_type=target_type,
            target_id=target_id,
            details=details,
        )
    )
    await session.commit()
