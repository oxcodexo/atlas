"""Agent usage guidance: MCP prompt and public connect information."""

from __future__ import annotations

from typing import Any

import httpx2

from atlas.config import Settings
from atlas.db import Database
from tests.test_friend_mcp import FRIEND_TOOLS, friend_client, issue_friend_key


async def get_connect_info(app: Any) -> httpx2.Response:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://testserver") as http:
        return await http.get("/api/connect")


async def test_atlas_usage_prompt_returns_complete_guidance(app: Any, database: Database) -> None:
    _key_id, secret = await issue_friend_key(database)

    async with friend_client(app, secret) as client:
        listed = await client.list_prompts()
        result = await client.get_prompt("atlas_usage")
        instructions = client.instructions

    assert [prompt.name for prompt in listed.prompts] == ["atlas_usage"]
    text = result.messages[0].content.text  # type: ignore[union-attr]
    for tool in FRIEND_TOOLS:
        assert tool in text
    for phrase in ("read-only", "approved", "cite", "quiz", "personal", "not found"):
        assert phrase in text.casefold()
    assert instructions is not None
    assert text.startswith(instructions)
    assert secret not in text
    assert "atlas_fk_" not in text


async def test_connect_info_is_public_and_matches_the_mcp_prompt(
    app: Any, database: Database, settings: Settings
) -> None:
    _key_id, secret = await issue_friend_key(database)

    response = await get_connect_info(app)
    async with friend_client(app, secret) as client:
        prompt = await client.get_prompt("atlas_usage")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "mcp_url": f"{settings.mcp_origin}/mcp",
        "prompt": prompt.messages[0].content.text,  # type: ignore[union-attr]
    }
