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


def test_public_origin_defaults_are_loopback() -> None:
    settings = _settings()

    assert settings.public_base_url == "http://127.0.0.1:8000"
    assert settings.control_ui_origin == "http://127.0.0.1:18789"
    assert settings.sandbox_origin == "http://127.0.0.1:18790"
    assert settings.allowed_origins == [
        "http://127.0.0.1:8000",
        "http://127.0.0.1:18789",
    ]


def test_allowed_origins_include_configured_public_origins_and_extras() -> None:
    settings = _settings(
        public_base_url="https://study.example.test/",
        control_ui_origin="https://ctrl.example.test/",
        sandbox_origin="https://sandbox.example.test/",
        extra_allowed_origins=(
            "https://preview.example.test/, https://study.example.test, https://other.example.test "
        ),
    )

    assert settings.public_base_url == "https://study.example.test"
    assert settings.control_ui_origin == "https://ctrl.example.test"
    assert settings.sandbox_origin == "https://sandbox.example.test"
    assert settings.allowed_origins == [
        "https://study.example.test",
        "https://ctrl.example.test",
        "https://preview.example.test",
        "https://other.example.test",
    ]
    # The widget sandbox origin is for OpenClaw widgets, not a Study API origin.
    assert "https://sandbox.example.test" not in settings.allowed_origins


def test_origin_settings_are_loaded_from_generic_environment_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_CONTROL_UI_ORIGIN", "https://ctrl.example.test")
    monkeypatch.setenv("ATLAS_SANDBOX_ORIGIN", "https://sandbox.example.test")
    monkeypatch.setenv("ATLAS_EXTRA_ALLOWED_ORIGINS", "https://preview.example.test")

    settings = _settings()

    assert settings.control_ui_origin == "https://ctrl.example.test"
    assert settings.sandbox_origin == "https://sandbox.example.test"
    assert settings.allowed_origins == [
        "http://127.0.0.1:8000",
        "https://ctrl.example.test",
        "https://preview.example.test",
    ]


@pytest.mark.parametrize(
    ("field", "env_name"),
    [
        ("public_base_url", "ATLAS_PUBLIC_BASE_URL"),
        ("control_ui_origin", "ATLAS_CONTROL_UI_ORIGIN"),
        ("sandbox_origin", "ATLAS_SANDBOX_ORIGIN"),
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        "study.example.test",
        "https://",
        "//study.example.test",
        "ftp://study.example.test",
        "https://study.example.test/path",
        "https://study.example.test/?query=1",
        "https://study.example.test/#fragment",
        "https://exa mple.test",
        "https://study.example.test:notaport",
    ],
)
def test_malformed_origin_settings_are_rejected(
    field: str,
    env_name: str,
    value: str,
) -> None:
    with pytest.raises(ValidationError) as exc_info:
        _settings(**{field: value})

    message = str(exc_info.value)
    assert env_name in message
    assert "origin" in message.lower()


def test_malformed_extra_allowed_origins_are_rejected() -> None:
    with pytest.raises(ValidationError) as exc_info:
        _settings(extra_allowed_origins="https://ok.example.test,not-an-origin")

    message = str(exc_info.value)
    assert "ATLAS_EXTRA_ALLOWED_ORIGINS" in message
    assert "not-an-origin" in message
