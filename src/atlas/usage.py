"""Model usage accounting extracted from OpenAI-compatible responses.

9Router forwards the provider's ``usage`` block when it is available. The
router may also attach a cost estimate; when it does not, the cost stays null
instead of being guessed. Token counts and latency are always recorded for a
successful model call.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from atlas.models import UsageEvent

logger = logging.getLogger("atlas.usage")


@dataclass(frozen=True)
class UsageRecord:
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float | None
    request_id: str | None
    details: dict[str, Any]


def _token_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    return max(0, int(value))


def _cost(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    cost = float(value)
    if cost < 0:
        return None
    return round(cost, 6)


def extract_usage(
    body: Any,
    *,
    fallback_model: str,
    latency_ms: int,
) -> UsageRecord | None:
    """Read the OpenAI ``usage`` object, including optional router cost."""

    if not isinstance(body, dict):
        return None
    usage = body.get("usage")
    if not isinstance(usage, dict):
        return None

    prompt_tokens = _token_count(usage.get("prompt_tokens", usage.get("input_tokens")))
    completion_tokens = _token_count(usage.get("completion_tokens", usage.get("output_tokens")))
    total_tokens = _token_count(usage.get("total_tokens"))
    if total_tokens == 0:
        total_tokens = prompt_tokens + completion_tokens
    if total_tokens == 0:
        return None

    model = body.get("model")
    if not isinstance(model, str) or not model.strip():
        model = fallback_model
    cost = None
    for key in ("cost", "total_cost", "estimated_cost", "total_cost_usd"):
        if key in usage:
            cost = _cost(usage.get(key))
            if cost is not None:
                break
    request_id = body.get("id")
    return UsageRecord(
        model=model.strip(),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=cost,
        request_id=str(request_id) if isinstance(request_id, str) and request_id else None,
        details={"latency_ms": latency_ms},
    )


async def record_usage(
    session: AsyncSession,
    *,
    actor: str,
    task: str,
    record: UsageRecord,
    latency_ms: int,
    details: dict[str, Any] | None = None,
) -> UsageEvent:
    event = UsageEvent(
        actor=actor[:64],
        task=task[:64],
        model=record.model[:200],
        prompt_tokens=record.prompt_tokens,
        completion_tokens=record.completion_tokens,
        total_tokens=record.total_tokens,
        latency_ms=max(0, latency_ms),
        estimated_cost_usd=record.estimated_cost_usd,
        request_id=record.request_id,
        details={**(record.details if record.details else {}), **(details or {})},
    )
    session.add(event)
    return event


async def record_response_usage(
    session: AsyncSession,
    *,
    body: Any,
    actor: str,
    task: str,
    fallback_model: str,
    latency_ms: int,
    details: dict[str, Any] | None = None,
) -> UsageEvent | None:
    record = extract_usage(
        body,
        fallback_model=fallback_model,
        latency_ms=latency_ms,
    )
    if record is None:
        return None
    return await record_usage(
        session,
        actor=actor,
        task=task,
        record=record,
        latency_ms=latency_ms,
        details=details,
    )


async def record_response_usage_safely(
    session: AsyncSession,
    *,
    body: Any,
    actor: str,
    task: str,
    fallback_model: str,
    latency_ms: int,
    details: dict[str, Any] | None = None,
) -> UsageEvent | None:
    """Record usage without letting accounting fail the model operation."""

    try:
        return await record_response_usage(
            session,
            body=body,
            actor=actor,
            task=task,
            fallback_model=fallback_model,
            latency_ms=latency_ms,
            details=details,
        )
    except Exception:
        logger.exception("model usage recording failed", extra={"task": task})
        return None
