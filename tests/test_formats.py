from __future__ import annotations

import pytest

from atlas.formats import format_for_media_type
from atlas.storage import SUPPORTED_MEDIA_TYPES


@pytest.mark.parametrize(
    ("media_type", "expected"),
    [
        ("application/pdf", "pdf"),
        (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "docx",
        ),
        (
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "pptx",
        ),
        ("text/markdown", "md"),
        ("image/png", "image"),
        ("image/jpeg", "image"),
        ("image/webp", "image"),
        ("image/tiff", "image"),
        ("image/bmp", "image"),
    ],
)
def test_supported_media_types_map_to_a_stable_format(media_type: str, expected: str) -> None:
    assert format_for_media_type(media_type) == expected


def test_every_supported_upload_type_has_a_known_format() -> None:
    formats = {format_for_media_type(media_type) for media_type in SUPPORTED_MEDIA_TYPES.values()}

    assert formats == {"pdf", "docx", "pptx", "md", "image"}


@pytest.mark.parametrize(
    ("media_type", "expected"),
    [
        ("text/plain", "other"),
        ("application/octet-stream", "other"),
        ("", "other"),
        ("IMAGE/PNG; charset=binary", "image"),
    ],
)
def test_unknown_or_decorated_media_types_are_normalized(media_type: str, expected: str) -> None:
    assert format_for_media_type(media_type) == expected
