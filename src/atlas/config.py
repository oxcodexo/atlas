"""Application configuration.

All required values are validated at boot. Secrets may be supplied directly
through the environment or through files, which is how Docker secrets are
mounted.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    app_name: str = "ATLAS"
    version: str = "0.1.0"
    environment: str = "local"
    log_level: str = "INFO"

    # Base hostname for the public VPS ingress (for example
    # ``atlas-demo.duckdns.org``; ``localhost`` keeps local loopback defaults).
    # Blank or unset public origin settings are derived from this base.
    duckdns_base: str = ""
    public_base_url: str = "http://127.0.0.1:8000"
    control_ui_origin: str = "http://127.0.0.1:18789"
    sandbox_origin: str = "http://127.0.0.1:18790"
    mcp_origin: str = "http://127.0.0.1:8000"
    auth_origin: str = "http://127.0.0.1:8000"
    extra_allowed_origins: str = ""
    # Interactive API docs and the OpenAPI schema are disabled by default so a
    # public deployment never exposes them; the Caddy edge blocks them too.
    api_docs_enabled: bool = False
    # ``auto`` marks cookies Secure only when the request arrives over HTTPS,
    # so direct loopback HTTP keeps working while a TLS-terminating reverse
    # proxy gets Secure cookies. ``true``/``false`` force the class of service.
    cookie_secure: bool | Literal["auto"] = "auto"

    # Database: either a complete URL or the individual parts. The password may
    # come from a Docker secret file.
    database_url: str | None = None
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "atlas"
    db_user: str = "atlas"
    db_password: SecretStr | None = None
    db_password_file: Path | None = None

    secret_key: SecretStr | None = None
    secret_key_file: Path | None = None

    admin_username: str = "student"
    admin_password: SecretStr | None = None
    admin_password_file: Path | None = None

    session_cookie_name: str = "atlas_session"
    csrf_cookie_name: str = "atlas_csrf"
    session_ttl_hours: int = 168

    login_max_attempts: int = 5
    login_window_minutes: int = 15
    oauth_code_seconds: int = 60
    oauth_access_token_seconds: int = 3600
    oauth_refresh_token_seconds: int = 30 * 24 * 3600
    oauth_consent_max_attempts: int = 10
    oauth_consent_window_seconds: int = 300
    # Requests to the friend MCP endpoint, per friend key.
    friend_rate_limit_per_minute: int = Field(default=60, ge=1)
    # Dynamic registration, per address and across all addresses.
    oauth_register_max_attempts: int = 10
    oauth_register_global_max_attempts: int = 100
    oauth_register_window_seconds: int = 3600
    # Metadata-document downloads per address, per consent window.
    oauth_metadata_fetch_max_attempts: int = 20

    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536
    argon2_parallelism: int = 4

    gateway_url: str = "http://127.0.0.1:18789"
    gateway_token: SecretStr | None = None
    router_url: str = "http://127.0.0.1:20128/v1"
    router_api_key: SecretStr | None = None
    health_timeout_seconds: float = 2.0

    chat_model: str = "openai/gpt-4o-mini"
    embedding_model: str = "openai/text-embedding-3-small"
    embedding_dimension: int | None = None
    doctor_timeout_seconds: float = 30.0
    drafting_timeout_seconds: float = 60.0
    drafting_max_evidence: int = 8
    quiz_generation_timeout_seconds: float = 60.0
    quiz_max_evidence: int = 8

    # Code exercises run in a separate container through the sandbox runner.
    # The HTTP timeout must stay above the runner's own execution limit so a
    # timed-out exercise still returns structured feedback instead of a 502.
    sandbox_url: str = "http://sandbox:8090"
    sandbox_timeout_seconds: float = 30.0
    sandbox_max_code_bytes: int = 8000

    embedding_timeout_seconds: float = 30.0
    embedding_batch_size: int = 32
    embedding_max_chars: int = 6000
    hybrid_rrf_k: int = 60
    hybrid_candidate_limit: int = 50
    hybrid_max_cosine_distance: float = 1.0

    worker_heartbeat_seconds: float = 5.0
    worker_stale_seconds: float = 30.0
    worker_poll_seconds: float = 1.0
    worker_id: str | None = None

    # Encrypted backups. Restic owns the encrypted repository; the study
    # service stages a dump, wiki bundle, sources, and configuration into it.
    backup_enabled: bool = True
    backup_dir: Path = Field(default=Path("backups"))
    backup_interval_hours: float = 24.0
    backup_keep_daily: int = 7
    backup_keep_weekly: int = 4
    backup_keep_monthly: int = 3
    backup_restic_repository: Path | None = None
    backup_restic_password: SecretStr | None = None
    backup_restic_password_file: Path | None = None
    backup_command_timeout_seconds: float = 3600.0
    backup_restore_test: bool = True
    backup_restore_test_database: bool = True
    backup_pg_dump: str = "pg_dump"
    backup_pg_restore: str = "pg_restore"
    backup_restic: str = "restic"
    backup_psql: str = "psql"
    backup_config_root: Path = Field(default=Path("."))
    backup_config_paths: str = (
        ".env,compose.yaml,compose.dev.yaml,alembic.ini,pyproject.toml,Dockerfile"
    )
    backup_config_dirs: str = "docker,scripts"

    source_dir: Path = Field(default=Path("sources"))
    wiki_dir: Path = Field(default=Path("wiki"))
    wiki_stale_draft_days: int = 30
    ingestion_max_upload_bytes: int = 100 * 1024 * 1024
    ingestion_min_page_chars: int = 20
    ingestion_quality_threshold: float = 0.5
    ingestion_max_attempts: int = 3

    docling_formula_enrichment: bool = True
    llamaparse_fallback_enabled: bool = True

    llama_cloud_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ATLAS_LLAMA_CLOUD_API_KEY", "LLAMA_CLOUD_API_KEY"),
    )
    llamaparse_base_url: str = "https://api.cloud.llamaindex.ai"
    llamaparse_tier: str = "cost_effective"
    llamaparse_version: str = "latest"
    llamaparse_timeout_seconds: float = 180.0
    llamaparse_poll_seconds: float = 2.0

    static_dir: Path = Field(default=Path("static"))

    @property
    def allowed_origins(self) -> list[str]:
        origins = [self.public_base_url, self.control_ui_origin]
        origins.extend(
            origin.strip() for origin in self.extra_allowed_origins.split(",") if origin.strip()
        )
        # Keep insertion order while avoiding duplicates when an extra origin
        # repeats one of the primary configured origins.
        return list(dict.fromkeys(origins))

    def cookie_secure_for(self, scheme: str) -> bool:
        """Whether cookies on a request with this URL scheme need ``Secure``."""
        if isinstance(self.cookie_secure, bool):
            return self.cookie_secure
        return scheme.lower() == "https"

    @field_validator("embedding_dimension", mode="before")
    @classmethod
    def _blank_dimension_means_unset(cls, value: Any) -> Any:
        if value in (None, "", "0", 0):
            return None
        return value

    @model_validator(mode="after")
    def load_secret_files_and_validate(self) -> Settings:
        if self.secret_key is None and self.secret_key_file is not None:
            self.secret_key = SecretStr(_read_secret(self.secret_key_file))
        if self.admin_password is None and self.admin_password_file is not None:
            self.admin_password = SecretStr(_read_secret(self.admin_password_file))
        if self.db_password is None and self.db_password_file is not None:
            self.db_password = SecretStr(_read_secret(self.db_password_file))

        for field in ("db_password", "admin_password", "gateway_token", "router_api_key"):
            secret = getattr(self, field)
            if secret is not None and not secret.get_secret_value().strip():
                setattr(self, field, None)

        if (
            self.backup_restic_password is not None
            and not self.backup_restic_password.get_secret_value().strip()
        ):
            self.backup_restic_password = None

        if (
            self.llama_cloud_api_key is not None
            and not self.llama_cloud_api_key.get_secret_value().strip()
        ):
            self.llama_cloud_api_key = None

        if self.database_url is None:
            if self.db_password is None:
                raise ValueError(
                    "database credentials are required: set ATLAS_DATABASE_URL or "
                    "ATLAS_DB_PASSWORD / ATLAS_DB_PASSWORD_FILE"
                )
            password = quote(self.db_password.get_secret_value(), safe="")
            user = quote(self.db_user, safe="")
            self.database_url = (
                f"postgresql+asyncpg://{user}:{password}"
                f"@{self.db_host}:{self.db_port}/{self.db_name}"
            )
        elif self.database_url.startswith("postgresql://"):
            self.database_url = self.database_url.replace(
                "postgresql://", "postgresql+asyncpg://", 1
            )
        elif self.database_url.startswith("postgres://"):
            self.database_url = self.database_url.replace("postgres://", "postgresql+asyncpg://", 1)

        if self.secret_key is None or len(self.secret_key.get_secret_value()) < 32:
            raise ValueError(
                "ATLAS_SECRET_KEY or ATLAS_SECRET_KEY_FILE is required and must be at "
                "least 32 characters long"
            )

        self.chat_model = self.chat_model.strip()
        self.embedding_model = self.embedding_model.strip()
        if not self.chat_model:
            raise ValueError("ATLAS_CHAT_MODEL must not be empty")
        if not self.embedding_model:
            raise ValueError("ATLAS_EMBEDDING_MODEL must not be empty")
        if self.embedding_dimension is not None and self.embedding_dimension <= 0:
            raise ValueError("ATLAS_EMBEDDING_DIMENSION must be a positive integer when set")

        self.duckdns_base = _validate_duckdns_base(self.duckdns_base)
        origin_specs = (
            ("public_base_url", "http://127.0.0.1:8000", "study"),
            ("control_ui_origin", "http://127.0.0.1:18789", "ctrl"),
            ("sandbox_origin", "http://127.0.0.1:18790", "sandbox"),
            ("mcp_origin", "http://127.0.0.1:8000", "mcp"),
            ("auth_origin", "http://127.0.0.1:8000", "auth"),
        )
        public_hosts = bool(self.duckdns_base) and self.duckdns_base != "localhost"
        for field, loopback_default, subdomain in origin_specs:
            value = getattr(self, field)
            # A blank value (as passed by Compose when no override is set) or
            # an omitted field derives from the configured public base.
            if field not in self.model_fields_set or not value.strip():
                setattr(
                    self,
                    field,
                    f"https://{subdomain}.{self.duckdns_base}"
                    if public_hosts
                    else loopback_default,
                )

        self.public_base_url = _validate_origin(self.public_base_url, "ATLAS_PUBLIC_BASE_URL")
        self.control_ui_origin = _validate_origin(self.control_ui_origin, "ATLAS_CONTROL_UI_ORIGIN")
        self.sandbox_origin = _validate_origin(self.sandbox_origin, "ATLAS_SANDBOX_ORIGIN")
        self.mcp_origin = _validate_origin(self.mcp_origin, "ATLAS_MCP_ORIGIN")
        self.auth_origin = _validate_origin(self.auth_origin, "ATLAS_AUTH_ORIGIN")
        extra_origins = [
            _validate_origin(origin, "ATLAS_EXTRA_ALLOWED_ORIGINS")
            for origin in self.extra_allowed_origins.split(",")
            if origin.strip()
        ]
        self.extra_allowed_origins = ",".join(dict.fromkeys(extra_origins))
        self.gateway_url = self.gateway_url.rstrip("/")
        self.router_url = self.router_url.rstrip("/")
        self.sandbox_url = self.sandbox_url.rstrip("/")
        self.llamaparse_base_url = self.llamaparse_base_url.rstrip("/")
        if self.wiki_stale_draft_days < 1:
            raise ValueError("ATLAS_WIKI_STALE_DRAFT_DAYS must be at least 1")
        if self.ingestion_max_upload_bytes <= 0:
            raise ValueError("ATLAS_INGESTION_MAX_UPLOAD_BYTES must be positive")
        if self.ingestion_min_page_chars < 1:
            raise ValueError("ATLAS_INGESTION_MIN_PAGE_CHARS must be at least 1")
        if not 0 <= self.ingestion_quality_threshold <= 1:
            raise ValueError("ATLAS_INGESTION_QUALITY_THRESHOLD must be between 0 and 1")
        if self.ingestion_max_attempts < 1:
            raise ValueError("ATLAS_INGESTION_MAX_ATTEMPTS must be at least 1")
        if self.llamaparse_timeout_seconds <= 0:
            raise ValueError("ATLAS_LLAMAPARSE_TIMEOUT_SECONDS must be positive")
        if self.llamaparse_poll_seconds < 0:
            raise ValueError("ATLAS_LLAMAPARSE_POLL_SECONDS must not be negative")
        if self.embedding_timeout_seconds <= 0:
            raise ValueError("ATLAS_EMBEDDING_TIMEOUT_SECONDS must be positive")
        if self.drafting_timeout_seconds <= 0:
            raise ValueError("ATLAS_DRAFTING_TIMEOUT_SECONDS must be positive")
        if self.drafting_max_evidence < 1:
            raise ValueError("ATLAS_DRAFTING_MAX_EVIDENCE must be at least 1")
        if self.quiz_generation_timeout_seconds <= 0:
            raise ValueError("ATLAS_QUIZ_GENERATION_TIMEOUT_SECONDS must be positive")
        if self.quiz_max_evidence < 1:
            raise ValueError("ATLAS_QUIZ_MAX_EVIDENCE must be at least 1")
        if not self.sandbox_url:
            raise ValueError("ATLAS_SANDBOX_URL must not be empty")
        if self.sandbox_timeout_seconds <= 0:
            raise ValueError("ATLAS_SANDBOX_TIMEOUT_SECONDS must be positive")
        if self.sandbox_max_code_bytes < 100:
            raise ValueError("ATLAS_SANDBOX_MAX_CODE_BYTES must be at least 100")
        if self.embedding_batch_size < 1:
            raise ValueError("ATLAS_EMBEDDING_BATCH_SIZE must be at least 1")
        if self.embedding_max_chars < 100:
            raise ValueError("ATLAS_EMBEDDING_MAX_CHARS must be at least 100")
        if self.hybrid_rrf_k < 1:
            raise ValueError("ATLAS_HYBRID_RRF_K must be at least 1")
        if self.hybrid_candidate_limit < 1:
            raise ValueError("ATLAS_HYBRID_CANDIDATE_LIMIT must be at least 1")
        if not 0 <= self.hybrid_max_cosine_distance <= 2:
            raise ValueError("ATLAS_HYBRID_MAX_COSINE_DISTANCE must be between 0 and 2")
        if self.backup_interval_hours <= 0:
            raise ValueError("ATLAS_BACKUP_INTERVAL_HOURS must be positive")
        if self.backup_keep_daily < 1:
            raise ValueError("ATLAS_BACKUP_KEEP_DAILY must be at least 1")
        if self.backup_keep_weekly < 1:
            raise ValueError("ATLAS_BACKUP_KEEP_WEEKLY must be at least 1")
        if self.backup_keep_monthly < 1:
            raise ValueError("ATLAS_BACKUP_KEEP_MONTHLY must be at least 1")
        if self.backup_command_timeout_seconds <= 0:
            raise ValueError("ATLAS_BACKUP_COMMAND_TIMEOUT_SECONDS must be positive")
        if not str(self.backup_dir).strip():
            raise ValueError("ATLAS_BACKUP_DIR must not be empty")
        return self

    @property
    def database_dsn(self) -> str:
        assert self.database_url is not None
        return self.database_url

    @property
    def router_health_url(self) -> str:
        base = self.router_url.removesuffix("/v1")
        return f"{base}/api/health"

    @property
    def gateway_health_url(self) -> str:
        return f"{self.gateway_url}/"

    @property
    def restic_repository(self) -> Path:
        return self.backup_restic_repository or (self.backup_dir / "restic")

    @property
    def backup_configured(self) -> bool:
        return self.backup_enabled and (
            self.backup_restic_password is not None or self.backup_restic_password_file is not None
        )

    @property
    def backup_config_path_list(self) -> list[str]:
        return [item.strip() for item in self.backup_config_paths.split(",") if item.strip()]

    @property
    def backup_config_dir_list(self) -> list[str]:
        return [item.strip() for item in self.backup_config_dirs.split(",") if item.strip()]


def _validate_duckdns_base(value: str) -> str:
    """Validate a bare public base hostname such as ``name.duckdns.org``."""

    candidate = value.strip().lower()
    if not candidate:
        return ""
    if candidate == "localhost":
        return candidate
    labels = candidate.split(".")
    valid_label = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
    if (
        len(labels) < 2
        or len(candidate) > 253
        or any(not valid_label.fullmatch(label) for label in labels)
    ):
        raise ValueError(
            "ATLAS_DUCKDNS_BASE must be a bare base hostname such as "
            f"name.duckdns.org or localhost, got {value!r}"
        )
    return candidate


def _validate_origin(value: str, env_name: str) -> str:
    """Validate and normalize an absolute http(s) origin."""

    candidate = value.strip()
    if not candidate:
        raise ValueError(
            f"{env_name} must be an absolute http(s) origin with a scheme and host, got {value!r}"
        )
    if any(char.isspace() or ord(char) < 0x20 for char in candidate):
        raise ValueError(f"{env_name} is not a valid origin: {value!r}")
    try:
        parsed = urlsplit(candidate)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"{env_name} is not a valid origin: {value!r}") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError(
            f"{env_name} must be an absolute http(s) origin with an http or https "
            f"scheme, got {value!r}"
        )
    if not parsed.netloc or not hostname or parsed.netloc.endswith(":"):
        raise ValueError(
            f"{env_name} must be an absolute http(s) origin with a scheme and host, got {value!r}"
        )
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{env_name} must be an origin without credentials, got {value!r}")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError(
            f"{env_name} must be an origin without a path, query, or fragment, got {value!r}"
        )
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _read_secret(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise ValueError(f"cannot read secret file {path}: {exc}") from exc
    if not value:
        raise ValueError(f"secret file {path} is empty")
    return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
