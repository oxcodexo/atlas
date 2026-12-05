"""Stable API errors with French user-facing messages."""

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
        self.details = details
        self.headers = headers


class UnauthenticatedError(ApiError):
    def __init__(self) -> None:
        super().__init__(
            "auth.unauthenticated",
            "Vous devez vous connecter pour continuer.",
            status_code=401,
        )


class CsrfError(ApiError):
    def __init__(self, message: str = "Le jeton CSRF est absent ou invalide.") -> None:
        super().__init__("auth.csrf_invalid", message, status_code=403)


class RateLimitedError(ApiError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            "auth.rate_limited",
            "Trop de tentatives de connexion. Réessayez dans quelques instants.",
            status_code=429,
            details={"retry_after_seconds": retry_after},
            headers={"Retry-After": str(retry_after)},
        )


class InvalidCredentialsError(ApiError):
    def __init__(self) -> None:
        super().__init__(
            "auth.invalid_credentials",
            "Nom d'utilisateur ou mot de passe incorrect.",
            status_code=401,
        )


def error_payload(error: ApiError) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "error": {
            "code": error.code,
            "message": error.message,
        }
    }
    if error.details is not None:
        payload["error"]["details"] = error.details
    return payload
