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
