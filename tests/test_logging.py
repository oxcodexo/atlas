from __future__ import annotations

import logging
import sys

from atlas.logging import JsonFormatter


def test_json_formatter_redacts_secrets_in_messages_and_tracebacks() -> None:
    formatter = JsonFormatter(["super-secret-value"])
    try:
        raise RuntimeError("connection failed for super-secret-value")
    except RuntimeError:
        record = logging.LogRecord(
            name="atlas.test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="request failed with super-secret-value",
            args=(),
            exc_info=sys.exc_info(),
        )

    output = formatter.format(record)
    assert "super-secret-value" not in output
    assert output.count("***") >= 2


def test_json_formatter_redacts_structured_secrets_and_sensitive_values() -> None:
    formatter = JsonFormatter([])
    record = logging.LogRecord(
        name="atlas.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=(
            "login password=hunter2 token: abc123 "
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload "
            "dsn=postgresql://atlas:db-pass@db:5432/atlas "
            "student@example.com"
        ),
        args=(),
        exc_info=None,
    )

    output = formatter.format(record)
    for secret in (
        "hunter2",
        "abc123",
        "eyJhbGciOiJIUzI1NiJ9.payload",
        "db-pass",
        "student@example.com",
    ):
        assert secret not in output
    assert "password=***" in output
    assert "Bearer ***" in output
    assert "***@***" in output
