"""Stable course, source-kind, and MCP scope identifiers shared across modules."""

from __future__ import annotations

from typing import Literal

COURSE_CODES = ("ada", "euler", "turing", "codd", "shannon", "berners")
MCP_SCOPES = ("atlas", *COURSE_CODES)

Course = Literal["ada", "euler", "turing", "codd", "shannon", "berners"]
SourceKind = Literal["slides", "td", "exam", "external", "notes"]
