# 07: Progress mastery widget in ATLAS chat

**What to build:** The ATLAS Study session dashboard carries a pinned interactive mastery overview. It shows per-course mastery bars, weak concepts, a suggested next concept, and Practice buttons that ask ATLAS for a targeted quiz. It refreshes after each graded quiz and never presents session task progress as academic mastery.

**Blocked by:** 06 (prose and code quiz modes in ATLAS chat).

**Status:** done

- [x] ATLAS pins a compact mastery overview to the Study session dashboard with a fixed widget template.
- [x] The overview shows per-course mastery bars, weak concepts, a suggested next concept, and a last-updated timestamp.
- [x] Practice buttons send a prompt to ATLAS to start a targeted quiz on the selected concept.
- [x] The widget refreshes after each graded quiz in every supported mode without requiring a page reload or a separate progress page.
- [x] The widget has a markdown fallback when inline widgets are unavailable or rendering fails.
- [x] `progress_card` is used only for quiz-in-progress status, such as question 3 of 10; it is never used for mastery.
- [x] On request, ATLAS drills into concept detail through the existing progress and mastery read tools, including confidence, prerequisites, and supporting attempts.
- [x] No progress pages or read-only progress archive are added.
- [x] No unsolicited push or daily cron notification is introduced.
- [x] The mastery snapshot respects the sensitivity boundary and never includes personal or restricted material.
- [x] Prompt and gateway smoke coverage verify widget rendering, the markdown fallback, Practice prompts, refresh after each quiz mode, card semantics, drill-down, and the absence of progress pages.

## Comments

Implemented in `02a0045` (`feat(progress): pin mastery overview widget in ATLAS chat`) with review fixes in `fd11134` (`fix(progress): tighten mastery widget boundary and smoke coverage`).

Verification:

- `.venv/bin/python -m pytest -q` — 492 passed.
- `.venv/bin/python -m pytest -q tests/test_progress.py tests/test_mcp_quiz_progress.py tests/test_openclaw_config.py` — 82 passed after the review fixes.
- `.venv/bin/ruff check src tests migrations scripts` and `.venv/bin/ruff format --check src tests migrations scripts` — clean.
- `.venv/bin/mypy src` — 58 source files clean.
- `node --test docker/openclaw/plugin-scope-guard/index.test.cjs` — 8 passed.

The ATLAS prompt pins one compact `study-mastery-overview` widget with the fixed template, per-course mastery bars, weak concepts, suggested next concept, last-updated timestamp, Practice `sendPrompt` buttons, Markdown fallback, quiz-only `progress_card` semantics, mastery drill-down through `progress_get`/`mastery_get`, and no standalone progress page/archive or cron/unsolicited push. Shared visibility helpers keep personal/restricted concepts, prerequisite edges, supporting attempts, and hidden `quiz_attempts` out of progress snapshots and MCP drill-downs; explicit sensitive-frontmatter reads are audited as `mcp.sensitivity_blocked`, while source/evidence-hidden concepts stay indistinguishable as `mcp.not_found`, matching the MCP wiki boundary. Progress reads include `last_updated_at`, and gateway smoke validates the prompt contract, refreshes after each graded quiz mode, exercises mastery drill-down, hides sensitive quiz attempts, and checks that no standalone progress archive surface was added. Legacy study-app `/progress` routes remain untouched until ticket 10. Review fixes also updated stale README/operations notes, removed unused visibility state and MCP aliases, and simplified the prompt-contract test source.
