"""Supported account languages shared by models and API schemas."""

from __future__ import annotations

from typing import Literal

UserLanguage = Literal["en", "fr"]

DEFAULT_LANGUAGE: UserLanguage = "en"
