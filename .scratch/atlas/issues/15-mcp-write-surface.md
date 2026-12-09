# 15: MCP write surface

**What to build:** Agents can file drafts, propose changes to approved pages, and request review through MCP, but only inside their own course scope. ATLAS can write cross-course syntheses; no agent can overwrite an approved page directly.

**Blocked by:** 11 (Review queue and approval), 13 (MCP read surface and scoped tokens).

**Status:** done

- [x] `wiki_apply`, `wiki_propose`, `review_submit`, and `review_status` are exposed with stable schemas.
- [x] A tutor token can write only its own course; an ATLAS token can write only synthesis pages; cross-course writes are forbidden.
- [x] `wiki_apply` creates or updates a draft and commits it with actor, page, and status.
- [x] `wiki_propose` creates a diff and a review item without changing the approved page.
- [x] `review_submit` creates a tiered review item; `review_status` reports its state.
- [x] All writes are audited and appear in Git history.
- [x] Contract tests cover scope isolation, approved-page protection, diffs, review submission, and error shapes.

## Comments

Implemented in `5c13903` (`feat(mcp): add scoped write and review tools`), with
review fixes in `ee5e2c0` (`fix(mcp): harden scoped writes after review`).

- Added `wiki_apply`, `wiki_propose`, `review_submit`, and `review_status` with
  Pydantic input/output schemas and read/write tool annotations. The MCP
  endpoint now passes the authenticated token scope into tool handlers instead
  of trusting model-supplied scope.
- `wiki_apply` creates or updates drafts through `WikiService`, commits to Git
  with actor, page, and status trailers, and audits `mcp.wiki_apply`. Tutors
  write only their own course; ATLAS creates and updates only synthesis pages.
  Approved and deprecated pages return `mcp.conflict` rather than being
  overwritten, and the token's course defaults when a tutor omits `course`.
- `wiki_propose` builds a pending review item with current/proposed content and
  a line diff, leaving the approved page and Git history unchanged. It reuses
  the review service's proposal validation and receives the exam-critical tier
  from page frontmatter.
- `review_submit` creates normal or exam-critical review items for wiki pages,
  quiz items, and exam simulations. `review_status` returns one item or a
  filtered list; tutors see only their own course and ATLAS sees all courses.
  Both are audited (`mcp.review_submit`).
- Reused the existing sensitivity boundary: `wiki_apply`, `wiki_propose`, and
  `review_submit` refuse `personal`/`restricted` pages and evidence with
  `mcp.sensitivity_blocked` and a `sensitivity.blocked` audit row. `review_status`
  hides review items whose wiki page is local-only.
- Documented the write surface, scope rules, and Git/audit behavior in
  `README.md` and `docs/operations.md`.

Verification:

- `uv run pytest -q` — 226 passed.
- `uv run pytest tests/test_mcp_write.py tests/test_mcp.py -q` — 19 passed
  (tool schemas, draft create/update with Git and audit, approved-page lock,
  tutor/ATLAS scope isolation, proposal diffs and unchanged Git history,
  review submission and status filtering, sensitive-page writes, stable error
  shapes).
- `uv run ruff check src tests` — passed.
- `uv run ruff format --check src tests` — passed.
- `uv run mypy src` — passed.
