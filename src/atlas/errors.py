"""Stable API errors with parameter details and English fallback messages."""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        self.headers = headers


class UnauthenticatedError(ApiError):
    def __init__(self) -> None:
        super().__init__(
            "auth.unauthenticated",
            "You must sign in to continue.",
            status_code=401,
        )


class CsrfError(ApiError):
    def __init__(self, message: str = "The CSRF token is missing or invalid.") -> None:
        super().__init__("auth.csrf_invalid", message, status_code=403)


class RateLimitedError(ApiError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            "auth.rate_limited",
            "Too many sign-in attempts. Try again shortly.",
            status_code=429,
            details={"retry_after_seconds": retry_after},
            headers={"Retry-After": str(retry_after)},
        )


class InvalidCredentialsError(ApiError):
    def __init__(self) -> None:
        super().__init__(
            "auth.invalid_credentials",
            "Incorrect username or password.",
            status_code=401,
        )


def error_payload(error: ApiError) -> dict[str, Any]:
    return {
        "error": {
            "code": error.code,
            "message": error.message,
            "details": error.details,
        }
    }
