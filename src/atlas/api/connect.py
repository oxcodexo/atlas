"""Public, secret-free information for connecting an agent to ATLAS."""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from atlas.friend_guidance import FRIEND_USAGE_PROMPT

router = APIRouter(prefix="/api/connect", tags=["connect"])


class ConnectInfo(BaseModel):
    mcp_url: str
    prompt: str


@router.get("", response_model=ConnectInfo)
async def connect_info(request: Request) -> ConnectInfo:
    return ConnectInfo(
        mcp_url=f"{request.app.state.settings.mcp_origin}/mcp",
        prompt=FRIEND_USAGE_PROMPT,
    )
