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

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from atlas.models import AuditLog

Sensitivity = str
SENSITIVITIES: tuple[str, ...] = ("course", "personal", "restricted")
SENSITIVE: tuple[str, ...] = ("personal", "restricted")
COURSE_SENSITIVITY = "course"


def is_sensitive(sensitivity: str) -> bool:
    """Return whether a sensitivity value is local-only."""

    return sensitivity in SENSITIVE


def may_leave_machine(sensitivity: str) -> bool:
    """Cloud chat, embeddings, and LlamaParse may receive only course material."""

    return sensitivity == COURSE_SENSITIVITY


def may_reach_agent(sensitivity: str) -> bool:
    """MCP and agent prompts may receive only course material."""

    return sensitivity == COURSE_SENSITIVITY


def may_be_embedded(sensitivity: str) -> bool:
    """Only course chunks and pages may be embedded through 9Router."""

    return sensitivity == COURSE_SENSITIVITY


def may_publish_to_agents(sensitivity: str) -> bool:
    """Only course sources may be published into the agent-readable wiki."""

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
