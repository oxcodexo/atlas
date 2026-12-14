from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from atlas.config import Settings
from tests.conftest import TEST_SECRET


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "database_url": "postgresql://atlas:atlas@localhost:5432/atlas",
        "secret_key": TEST_SECRET,
    }
    values.update(overrides)
    return Settings(**values)


def test_blank_optional_secrets_are_treated_as_absent() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://atlas:atlas@localhost:5432/atlas",
        secret_key=TEST_SECRET,
        db_password=" ",
        admin_password="",
        gateway_token="\t",
        router_api_key="\n",
    )

    assert settings.db_password is None
    assert settings.admin_password is None
    assert settings.gateway_token is None
    assert settings.router_api_key is None
    assert settings.database_dsn.startswith("postgresql+asyncpg://")


def test_blank_embedding_dimension_is_unset_and_models_are_trimmed() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://atlas:atlas@localhost:5432/atlas",
        secret_key=TEST_SECRET,
        embedding_dimension="",
        chat_model=" openai/gpt-4o-mini ",
        embedding_model=" openai/text-embedding-3-small ",
    )

    assert settings.embedding_dimension is None
    assert settings.chat_model == "openai/gpt-4o-mini"
    assert settings.embedding_model == "openai/text-embedding-3-small"


def test_cookie_secure_auto_tracks_the_request_scheme() -> None:
    settings = _settings(cookie_secure="auto")

    assert settings.cookie_secure == "auto"
    assert settings.cookie_secure_for("http") is False
    assert settings.cookie_secure_for("https") is True
    assert settings.cookie_secure_for("HTTPS") is True


def test_cookie_secure_boolean_forces_the_class_of_service() -> None:
    assert _settings(cookie_secure=True).cookie_secure_for("http") is True
    assert _settings(cookie_secure="false").cookie_secure_for("https") is False


def test_cookie_secure_rejects_unknown_modes() -> None:
    with pytest.raises(ValidationError):
        _settings(cookie_secure="sometimes")
