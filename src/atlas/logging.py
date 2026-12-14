"""Structured JSON logging with secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from atlas.config import Settings

_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/=-]+"), "Bearer ***"),
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|token|api[_-]?key)\b"
            r"([\"']?\s*[:=]\s*[\"']?)([^\"'\s,;}]+)"
        ),
        r"\1\2***",
    ),
    (re.compile(r"(?i)(://[^/\s:@]+:)[^@\s/]+(@)"), r"\1***\2"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "***@***"),
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{8,}\b"), "***"),
)


class JsonFormatter(logging.Formatter):
    def __init__(self, redact: list[str]) -> None:
        super().__init__()
        self._redact = [value for value in redact if value]

    def _redact_text(self, text: str) -> str:
        for secret in self._redact:
            text = text.replace(secret, "***")
        for pattern, replacement in _REDACTION_PATTERNS:
            text = pattern.sub(replacement, text)
        return text

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": self._redact_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = self._redact_text(self.formatException(record.exc_info))
        for key in ("service", "worker_id", "job_id", "kind", "duration_ms"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(settings: Settings) -> None:
    database_password = settings.db_password.get_secret_value() if settings.db_password else ""
    secrets = [
        settings.secret_key.get_secret_value() if settings.secret_key else "",
        database_password,
        quote(database_password, safe="") if database_password else "",
        settings.admin_password.get_secret_value() if settings.admin_password else "",
        settings.gateway_token.get_secret_value() if settings.gateway_token else "",
        settings.router_api_key.get_secret_value() if settings.router_api_key else "",
        settings.backup_restic_password.get_secret_value()
        if settings.backup_restic_password
        else "",
    ]
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(secrets))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level.upper())
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
