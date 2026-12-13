# 24: Golden set evaluation harness

**What to build:** A repeatable evaluation of ADA quality using twenty reference questions with answers and citations. After a model or prompt change, the student can run the set and compare answer accuracy, citation validity, tool use, and latency instead of guessing whether the change helped.

**Blocked by:** 16 (OpenClaw and ADA tutor cited answer), 19 (Quiz runner and deterministic grading), 21 (Quiz/progress MCP and exam-critical review).

**Status:** done

- [x] The golden set contains twenty ADA questions with reference answers, citations, difficulty, and concept IDs.
- [x] The runner sends each question through the tutor/agent path or the equivalent API and records the answer, citations, tools used, and latency.
- [x] The report shows answer accuracy, citation validity, tool use, failures, and per-question detail.
- [x] Results are saved per run with model, prompt, and version metadata so runs can be compared.
- [x] The harness is documented as a manual or on-demand evaluation, not a pass/fail CI test.
- [x] The student can review and revise reference answers and labels.

## Comments

Implemented in `ab4a1a4` with review fixes in `b3be1e8`.

Verification:
- `uv run pytest -q` — 386 passed.
- `make lint` — Ruff check and format pass; frontend TypeScript typecheck passes.
- `make typecheck` — mypy reports no issues in 55 source files; frontend typecheck passes.
- `make golden-set-check` — golden set v5, 20 questions, all 20 reference citations match the live sources.
- Targeted live run (`--only ada-gs-19`) saved JSON and Markdown reports with the prompt-bundle SHA-256, gateway/observed model, citations, three attributed MCP tool calls, and 44.3 s latency; the saved answer was rescored against the revised labels and matched all three key points.

Review fixes: hash the full ADA prompt bundle (AGENTS.md, SOUL.md, IDENTITY.md), validate concept IDs as `ada.concept.<slug>` page IDs, reject citations to non-ready sources, align reference/citation status names, remove the over-broad `*valeurs` phrase, add natural `None` paraphrases, stop pinning the golden-set version in tests, and document literal scoring plus the time-window limit on tool attribution.
