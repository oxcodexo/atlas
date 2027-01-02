"""Stable course, source-kind, and MCP scope identifiers shared across modules."""

from __future__ import annotations

from typing import Literal

COURSE_CODES = ("ada", "euler", "turing", "codd", "shannon", "berners")
MCP_SCOPES = ("atlas", *COURSE_CODES)
# Reserved stored scope for the single owner/internal token. It is accepted on
# every /mcp/{scope} path, where the path scope remains the effective scope.
MCP_OWNER_SCOPE = "owner"
MCP_TOKEN_SCOPES = (*MCP_SCOPES, MCP_OWNER_SCOPE)

Course = Literal["ada", "euler", "turing", "codd", "shannon", "berners"]
SOURCE_KINDS: tuple[str, ...] = ("slides", "td", "exam", "external", "notes")
SourceKind = Literal["slides", "td", "exam", "external", "notes"]
