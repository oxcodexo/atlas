"""Deterministic metadata detection for batch source imports.

The browser prefills the same values before upload; the server falls back to
these helpers when metadata is omitted or malformed so every batch item has a
usable title and pedagogical kind.
"""

from __future__ import annotations

import re
from pathlib import PurePath

SOURCE_KINDS: tuple[str, ...] = ("slides", "td", "exam", "external", "notes")
SENSITIVITY_VALUES: tuple[str, ...] = ("course", "personal", "restricted")

_KIND_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "exam",
        (
            "exam",
            "examen",
            "final",
            "midterm",
            "partiel",
            "controle",
            "contrôle",
            "test",
        ),
    ),
    (
        "td",
        (
            "td",
            "tp",
            "tutorial",
            "tutorials",
            "exercise",
            "exercises",
            "exercice",
            "exercices",
            "pratique",
            "lab",
            "labs",
            "worksheet",
        ),
    ),
    (
        "notes",
        ("notes", "note", "perso", "personal", "brouillon"),
    ),
    (
        "external",
        (
            "external",
            "externe",
            "reference",
            "référence",
            "annexe",
            "reading",
            "lecture",
        ),
    ),
    (
        "slides",
        (
            "slides",
            "slide",
            "diapos",
            "diapo",
            "diaporama",
            "deck",
            "cours",
            "presentation",
            "présentation",
            "cm",
        ),
    ),
)

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


def detect_title(filename: str) -> str:
    """Derive a human-readable, editable title from a filename."""

    stem = PurePath(filename or "").stem.strip()
    cleaned = re.sub(r"[_\-.]+", " ", stem)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return "Document"
    title = cleaned[0].upper() + cleaned[1:]
    return title[:300]


def detect_kind(filename: str) -> str:
    """Infer a pedagogical kind from filename hints and extension."""

    name = PurePath(filename or "").name.casefold()
    stem = PurePath(name).stem.casefold()
    for kind, keywords in _KIND_KEYWORDS:
        for keyword in keywords:
            pattern = rf"(?<![a-z]){re.escape(keyword)}(?![a-z])"
            if re.search(pattern, stem):
                return kind

    suffix = PurePath(name).suffix
    if suffix == ".pptx":
        return "slides"
    if suffix == ".pdf":
        return "slides"
    if suffix == ".docx" or suffix in _IMAGE_SUFFIXES:
        return "notes"
    return "notes"
