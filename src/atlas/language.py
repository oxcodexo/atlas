"""Supported account languages shared by models and API schemas."""

from __future__ import annotations

from typing import Literal, cast

UserLanguage = Literal["en", "fr"]
LanguageSource = Literal["request", "ui"]

DEFAULT_LANGUAGE: UserLanguage = "en"


def ui_language_or_default(value: str | None) -> UserLanguage:
    """Normalize a stored account language to a supported UI language."""

    return cast(UserLanguage, value if value in ("en", "fr") else DEFAULT_LANGUAGE)
