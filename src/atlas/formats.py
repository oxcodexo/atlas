"""Derive a stable presentation format from a source's recorded media type.

``kind`` is the pedagogical role chosen at upload. ``format`` is the file
presentation derived here, so the API, source list, and search cannot disagree
about a source's format. Format is never stored as a database column.
"""

from __future__ import annotations

from typing import Literal

SourceFormat = Literal["pdf", "docx", "pptx", "md", "image", "other"]

FORMAT_BY_MEDIA_TYPE: dict[str, SourceFormat] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "text/markdown": "md",
    "image/png": "image",
    "image/jpeg": "image",
    "image/webp": "image",
    "image/tiff": "image",
    "image/bmp": "image",
}


def format_for_media_type(media_type: str) -> SourceFormat:
    """Return the display format, falling back to ``other`` for unknown types."""

    # Recorded types can carry parameters or unusual casing; normalize both so
    # an equivalent type does not silently become ``other``.
    normalized = media_type.split(";", 1)[0].strip().lower()
    return FORMAT_BY_MEDIA_TYPE.get(normalized, "other")


def media_types_for_format(source_format: SourceFormat) -> tuple[str, ...]:
    """Return the recorded media types that derive to ``source_format``."""

    return tuple(
        media_type
        for media_type, derived in FORMAT_BY_MEDIA_TYPE.items()
        if derived == source_format
    )
