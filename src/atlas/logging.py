"""Structured JSON logging with secret redaction."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from atlas.config import Settings


class JsonFormatter(logging.Formatter):
    def __init__(self, redact: list[str]) -> None:
        super().__init__()
        self._redact = [value for value in redact if value]

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        for secret in self._redact:
            message = message.replace(secret, "***")
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        for key in ("service", "worker_id", "job_id", "kind", "duration_ms"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(settings: Settings) -> None:
    secrets = [
        settings.secret_key.get_secret_value() if settings.secret_key else "",
        settings.db_password.get_secret_value() if settings.db_password else "",
        settings.admin_password.get_secret_value() if settings.admin_password else "",
        settings.gateway_token.get_secret_value() if settings.gateway_token else "",
        settings.router_api_key.get_secret_value() if settings.router_api_key else "",
    ]
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(secrets))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(settings.log_level.upper())
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
