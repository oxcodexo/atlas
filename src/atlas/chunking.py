"""Deterministic page chunking for full-text retrieval.

The chunker targets roughly 800 whitespace-delimited tokens with about 100
tokens of overlap. It keeps the source page's bounding boxes by carrying each
block's box alongside its words and taking the union for the words in a chunk.
This is deliberately simpler than a model tokenizer: course pages are prose and
code listings, and a whitespace count keeps ingestion fast, local, and stable.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TypeGuard

from atlas.conversion import ConvertedPage

DEFAULT_TARGET_TOKENS = 800
DEFAULT_OVERLAP_TOKENS = 100
WHOLE_PAGE_BBOX = [0.0, 0.0, 1.0, 1.0]

_TOKEN = re.compile(r"\S+")


@dataclass(frozen=True)
class ChunkDraft:
    """A chunk ready to be stored with its citation metadata."""

    text: str
    token_count: int
    bbox: list[float]
    content_hash: str


@dataclass(frozen=True)
class _Token:
    text: str
    bbox: list[float] | None


def chunk_page(
    page: ConvertedPage,
    *,
    target_tokens: int = DEFAULT_TARGET_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> list[ChunkDraft]:
    """Split one converted page into non-empty, de-duplicated chunks."""

    if target_tokens < 1:
        raise ValueError("target_tokens must be positive")
    if overlap_tokens < 0 or overlap_tokens >= target_tokens:
        raise ValueError("overlap_tokens must be between 0 and target_tokens")

    tokens = _page_tokens(page)
    if not tokens:
        return []

    chunks: list[ChunkDraft] = []
    seen: set[str] = set()
    for window in _windows(tokens, target_tokens=target_tokens, overlap_tokens=overlap_tokens):
        text = " ".join(token.text for token in window)
        normalized = " ".join(text.split())
        if not normalized:
            continue
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        chunks.append(
            ChunkDraft(
                text=normalized,
                token_count=len(window),
                bbox=_union_bbox(token.bbox for token in window),
                content_hash=digest,
            )
        )
    return chunks


def _page_tokens(page: ConvertedPage) -> list[_Token]:
    segments = _page_segments(page)
    tokens: list[_Token] = []
    for text, bbox in segments:
        tokens.extend(_Token(text=word, bbox=bbox) for word in _TOKEN.findall(text))
    return tokens


def _page_segments(page: ConvertedPage) -> list[tuple[str, list[float] | None]]:
    segments: list[tuple[str, list[float] | None]] = []
    for block in page.blocks:
        text = _clean(block.text)
        if text:
            segments.append((text, _clean_bbox(block.bbox)))
    if segments:
        return segments

    # Fallback pages (for example LlamaParse output) may not carry positioned
    # blocks. Prefer the plain text and use the whole page as the citation box.
    text = _clean(page.text) or _clean(page.markdown)
    return [(text, None)] if text else []


def _windows(
    tokens: list[_Token],
    *,
    target_tokens: int,
    overlap_tokens: int,
) -> list[list[_Token]]:
    if len(tokens) <= target_tokens:
        return [tokens]

    windows: list[list[_Token]] = []
    start = 0
    while start < len(tokens):
        end = min(start + target_tokens, len(tokens))
        # A final window smaller than the overlap would only repeat text. Fold
        # it into the current window instead of emitting a near-duplicate chunk.
        if len(tokens) - end <= overlap_tokens:
            end = len(tokens)
        windows.append(tokens[start:end])
        if end >= len(tokens):
            break
        start = end - overlap_tokens
    return windows


def _union_bbox(boxes: Iterable[list[float] | None]) -> list[float]:
    valid = [box for box in boxes if _is_bbox(box)]
    if not valid:
        return list(WHOLE_PAGE_BBOX)
    return [
        round(min(box[0] for box in valid), 4),
        round(min(box[1] for box in valid), 4),
        round(max(box[2] for box in valid), 4),
        round(max(box[3] for box in valid), 4),
    ]


def _is_bbox(value: object) -> TypeGuard[list[float]]:
    return (
        isinstance(value, list)
        and len(value) == 4
        and all(isinstance(number, int | float) for number in value)
    )


def _clean_bbox(bbox: list[float] | None) -> list[float] | None:
    if not _is_bbox(bbox):
        return None
    return [round(max(0.0, min(1.0, float(value))), 4) for value in bbox]


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())
