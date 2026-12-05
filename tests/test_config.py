from __future__ import annotations

from atlas.config import Settings
from tests.conftest import TEST_SECRET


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
