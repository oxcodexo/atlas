"""Hybrid retrieval: full-text and vector results fused with RRF.

PostgreSQL remains the retrieval engine. Full-text search covers exact terms,
acronyms, and quoted evidence; pgvector cosine similarity covers paraphrase.
The two rankings are fused with reciprocal rank fusion (RRF), then a small
trust and recency boost reorders results that are already relevant. The boost
never introduces a result that neither retriever found.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

RRF_K = 60

STATUS_BOOST = {
    "approved": 0.02,
    "draft": 0.0,
    "deprecated": -0.01,
}
ORIGIN_BOOST = {
    "official": 0.012,
    "external": 0.008,
    "mixed": 0.005,
    "student": 0.002,
    "ai": 0.0,
}
EXAM_BOOST = 0.012
RECENCY_WEIGHT = 0.006
RECENCY_HALF_LIFE_DAYS = 180.0


@dataclass(frozen=True)
class RankingSignals:
    """Trust and recency inputs for one candidate result."""

    status: str
    origin: str
    exam_relevant: bool
    updated_at: datetime | None


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]],
    *,
    k: int = RRF_K,
) -> dict[str, float]:
    """Fuse ordered result keys, summing ``1 / (k + rank)`` per retriever."""

    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        seen: set[str] = set()
        for rank, key in enumerate(ranking, start=1):
            if key in seen:
                continue
            seen.add(key)
            scores[key] += 1.0 / (k + rank)
    return dict(scores)


def ranking_boost(signals: RankingSignals, *, now: datetime | None = None) -> float:
    """Return a relative trust, exam, and recency boost for one result.

    The boost is applied as ``fused_score * (1 + boost)`` so fusion remains the
    primary signal and trust only reorders results that were already retrieved.
    """

    moment = now or datetime.now(UTC)
    boost = STATUS_BOOST.get(signals.status, 0.0)
    boost += ORIGIN_BOOST.get(signals.origin, 0.0)
    if signals.exam_relevant:
        boost += EXAM_BOOST
    if signals.updated_at is not None:
        age_days = max(0.0, (moment - signals.updated_at).total_seconds() / 86400.0)
        boost += RECENCY_WEIGHT * 0.5 ** (age_days / RECENCY_HALF_LIFE_DAYS)
    return boost
