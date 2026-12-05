"""Cheap, deterministic quality gate for converted pages.

Docling is good at born-digital documents and can still return an empty or
garbage page for a scan. The gate keeps the decision local and inspectable; a
failed page is the only thing that may be sent to LlamaParse.
"""

from __future__ import annotations

import re

_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]{2,}")
_FRENCH_MARKERS = {
    "le",
    "la",
    "les",
    "des",
    "une",
    "un",
    "et",
    "pour",
    "dans",
    "est",
    "fonction",
    "liste",
    "avec",
    "sur",
    "par",
}
_ENGLISH_MARKERS = {
    "the",
    "and",
    "of",
    "to",
    "in",
    "is",
    "function",
    "list",
    "with",
    "for",
    "page",
    "data",
}


def assess_page(
    text: str,
    *,
    min_chars: int,
    threshold: float,
    scan_confidence: float | None = None,
) -> tuple[float, str, str | None]:
    clean = " ".join(text.split())
    if not clean:
        return 0.0, "failed", None
    length = len(clean)
    alphanumeric = sum(character.isalnum() for character in clean)
    ratio = alphanumeric / length
    replacement_ratio = clean.count("\ufffd") / length
    length_factor = min(1.0, length / 120)
    score = 0.30 + (0.45 * ratio) + (0.25 * length_factor) - replacement_ratio
    low_confidence = False
    if scan_confidence is not None:
        confidence = max(0.0, min(1.0, scan_confidence))
        score *= 0.6 + (0.4 * confidence)
        low_confidence = confidence < 0.4
    score = round(max(0.0, min(1.0, score)), 3)

    words = _WORD.findall(clean)
    if length < min_chars or not words or low_confidence:
        score = min(score, 0.2)
        status = "failed"
    else:
        status = "pass" if score >= threshold else "failed"
    return score, status, detect_language(clean)


def detect_language(text: str) -> str | None:
    lowered = text.lower()
    if any(character in lowered for character in "àâçéèêëîïôùûüÿœæ"):
        return "fr"
    words = set(re.findall(r"[a-z]+", lowered))
    french = len(words & _FRENCH_MARKERS)
    english = len(words & _ENGLISH_MARKERS)
    if french == english == 0:
        return None
    return "fr" if french >= english else "en"
