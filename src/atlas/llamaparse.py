"""Optional LlamaParse page fallback.

Only pages that fail the local quality gate are sent. The caller enforces the
sensitivity rule; this client owns the HTTP contract and never receives a
`personal` or `restricted` document.
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from atlas.config import Settings
from atlas.sensitivity import may_leave_machine


class LlamaParseError(Exception):
    pass


class LlamaParseSensitivityError(LlamaParseError):
    """Raised when a caller tries to send local-only material to the cloud."""


class LlamaParseNotConfigured(LlamaParseError):
    pass


@dataclass
class FallbackPage:
    markdown: str
    text: str


class LlamaParseClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        fallback_enabled: bool | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.fallback_enabled = (
            settings.llamaparse_fallback_enabled if fallback_enabled is None else fallback_enabled
        )

    @property
    def key_configured(self) -> bool:
        key = self.settings.llama_cloud_api_key
        return key is not None and bool(key.get_secret_value().strip())

    @property
    def configured(self) -> bool:
        """Fallback needs both an API key and the runtime enable flag."""

        return self.key_configured and self.fallback_enabled

    async def parse_pages(
        self,
        path: Path,
        page_numbers: list[int],
        *,
        filename: str | None = None,
        media_type: str | None = None,
        sensitivity: str = "course",
    ) -> dict[int, FallbackPage]:
        if not may_leave_machine(sensitivity):
            raise LlamaParseSensitivityError(
                f"LlamaParse cannot receive {sensitivity} content; it stays local."
            )
        if not self.configured:
            raise LlamaParseNotConfigured("LlamaParse fallback is disabled or not configured.")
        if not page_numbers:
            return {}

        key = self.settings.llama_cloud_api_key
        assert key is not None
        base_url = self.settings.llamaparse_base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {key.get_secret_value()}"}
        name = filename or path.name
        content_type = media_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        configuration = {
            "tier": self.settings.llamaparse_tier,
            "version": self.settings.llamaparse_version,
            "page_ranges": {"target_pages": _target_pages(page_numbers)},
        }

        async with httpx.AsyncClient(
            base_url=base_url,
            headers=headers,
            timeout=self.settings.llamaparse_timeout_seconds,
            transport=self.transport,
        ) as client:
            created = await client.post(
                "/api/v2/parse/upload",
                files={"file": (name, path.read_bytes(), content_type)},
                data={"configuration": json.dumps(configuration)},
            )
            body = _json_body(created)
            job_id = body.get("id") or (body.get("job") or {}).get("id")
            if not job_id:
                raise LlamaParseError("LlamaParse did not return a job identifier.")

            deadline = time.monotonic() + self.settings.llamaparse_timeout_seconds
            result: dict[str, Any] = body
            while True:
                status = _job_status(result)
                if status in {"COMPLETED", "SUCCESS"}:
                    break
                if status in {"FAILED", "CANCELLED"}:
                    detail = _job_error(result) or status
                    raise LlamaParseError(f"LlamaParse failed: {detail}")
                if time.monotonic() >= deadline:
                    raise LlamaParseError(
                        "LlamaParse did not finish before the configured timeout."
                    )
                await asyncio.sleep(self.settings.llamaparse_poll_seconds)
                polled = await client.get(
                    f"/api/v2/parse/{job_id}",
                    params={"expand": "markdown,text"},
                )
                result = _json_body(polled)

            if not _has_result_content(result):
                result = await self._fetch_result(client, job_id)
        return _fallback_pages(result, page_numbers)

    async def _fetch_result(self, client: httpx.AsyncClient, job_id: str) -> dict[str, Any]:
        response = await client.get(
            f"/api/v2/parse/{job_id}",
            params={"expand": "markdown,text"},
        )
        return _json_body(response)


def _json_body(response: httpx.Response) -> dict[str, Any]:
    if response.status_code >= 400:
        try:
            body = response.json()
        except ValueError:
            body = {}
        detail = body.get("error") or body.get("detail") or body.get("message")
        message = f"LlamaParse rejected the request (HTTP {response.status_code})."
        if detail:
            message = f"{message} {str(detail)[:300]}"
        raise LlamaParseError(message)
    try:
        body = response.json()
    except ValueError as exc:
        raise LlamaParseError("LlamaParse returned an unreadable response.") from exc
    if not isinstance(body, dict):
        raise LlamaParseError("LlamaParse returned an unexpected response.")
    return body


def _job_status(body: dict[str, Any]) -> str:
    job_value = body.get("job")
    job: dict[str, Any] = job_value if isinstance(job_value, dict) else body
    return str(job.get("status") or body.get("status") or "PENDING").upper()


def _job_error(body: dict[str, Any]) -> str | None:
    job_value = body.get("job")
    job: dict[str, Any] = job_value if isinstance(job_value, dict) else body
    error = job.get("error_message") or body.get("error_message")
    return str(error) if error else None


def _has_result_content(body: dict[str, Any]) -> bool:
    markdown = body.get("markdown")
    return isinstance(markdown, dict) and isinstance(markdown.get("pages"), list)


def _fallback_pages(body: dict[str, Any], page_numbers: list[int]) -> dict[int, FallbackPage]:
    markdown_pages = {
        int(page["page_number"]): page
        for page in ((body.get("markdown") or {}).get("pages") or [])
        if page.get("success", True) and "page_number" in page
    }
    text_pages = {
        int(page["page_number"]): page
        for page in ((body.get("text") or {}).get("pages") or [])
        if "page_number" in page
    }

    result: dict[int, FallbackPage] = {}
    for page_number in page_numbers:
        page = markdown_pages.get(page_number)
        if page is None:
            continue
        markdown = str(page.get("markdown") or "").strip()
        text = str(text_pages.get(page_number, {}).get("text") or markdown).strip()
        result[page_number] = FallbackPage(markdown=markdown, text=text)
    return result


def _target_pages(page_numbers: list[int]) -> str:
    numbers = sorted({number for number in page_numbers if number > 0})
    if not numbers:
        return ""
    ranges: list[str] = []
    start = previous = numbers[0]
    for number in numbers[1:]:
        if number == previous + 1:
            previous = number
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = number
    ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(ranges)
