# 04: Approvals in ATLAS chat

**What to build:** ATLAS becomes the primary approval path. It reads a pending item, explains the proposal and evidence, asks for a decision in chat, and records that decision through a dedicated ATLAS-only tool. The Approvals page remains the full-diff fallback.

**Blocked by:** 01 (ATLAS chat UI tool policy), 03 (study-app shell, merged System, and Approvals page).

**Status:** done

- [x] A new `review_decide` MCP tool accepts **Approve**, **Reject**, or **Request changes**, with an optional reason, and returns the updated review item.
- [x] `review_decide` is available only through the ATLAS token; tutor tokens are rejected even if they borrow the ATLAS prefix.
- [x] The decision path reuses the existing rules: a reason is required for Reject and Request changes, evidence gates block approval when unsatisfied, and the decision, actor, timestamp, and reason are audited.
- [x] The scope guard treats `review_decide` as an ATLAS-only write and blocks unknown agents and non-ATLAS callers fail-closed.
- [x] The gateway exposes `review_decide` to ATLAS only and does not add it to any tutor bundle.
- [x] ATLAS reads the item through the existing review read tool, summarizes the proposal, current content, proposed content, diff, evidence, and audit trail, then asks through the structured question tool.
- [x] ATLAS links complex or exam-critical items to the full Approvals page when the chat summary is not enough.
- [x] ATLAS mentions pending approvals when asked about quizzes or progress; there is no unsolicited push or daily cron notification.
- [x] README and operations document `review_decide` and the ATLAS-only approval path.
- [x] Contract, scope-guard, and prompt tests cover approval, rejection with a reason, request changes with a reason, evidence-gate failure, non-ATLAS rejection, unknown-agent rejection, and audit output.

## Comments

Implemented in `f892a02` (`feat(mcp): add ATLAS-only review_decide approval tool`) with review fixes in `fb74140` (`fix(approvals): tighten review_decide errors, audit snapshot, and guidance`).

Verification:

- `.venv/bin/python -m pytest -q` — 459 passed.
- `make lint` — ruff check/format and frontend typecheck clean.
- `make typecheck` — mypy (57 source files) and frontend typecheck clean.
- `node --test docker/openclaw/plugin-scope-guard/index.test.cjs` — 8 passed.

`review_decide` lives in `src/atlas/mcp.py` and reuses `ReviewService.decide`, so the existing reason rule (`review.reason_required`), evidence gate (`review.evidence_required`), and `review.*` audit row are unchanged. The MCP envelope maps `ReviewError` to `mcp.validation_error` / `mcp.conflict` and preserves the domain code in `details.review_error`; a missing or invalid `review_item_id` returns `mcp.validation_error`/`mcp.not_found`. The tool is ATLAS-only by scope in the handler and is also listed only in `ATLAS_WRITE_TOOLS` in `gateway-entrypoint.sh`. The scope guard adds `review_decide` to `WRITE_TOOLS` plus an `ATLAS_ONLY_WRITE_TOOLS` rule that blocks non-ATLAS callers through their own or the ATLAS prefix, with unknown agents failing closed before it.

ATLAS reads `review_status`, which now returns `approvals_url` (computed from `public_base_url`) only for the ATLAS scope, and the workspace contract tells ATLAS to summarize proposal, current content, proposed content, diff, evidence status, and audit trail, ask through `ask_user`, and avoid unsolicited or cron approval reminders. Each MCP decision writes `mcp.review_decide` beside the `review.*` audit row and returns the item re-read after that audit so it matches a later `review_status`.

Code review fixes: extracted shared review-item UUID parsing and visibility lookup; widened `review_decide` error mapping to all `WikiError` subclasses raised by the decision path; the returned item audit now includes `mcp.review_decide` and matches a later `review_status` read; the `mcp.review_decide` audit records the decision reason supplied rather than a stale submitter reason; `approvals_url` is emitted only for ATLAS MCP output rather than every HTTP review response; prompt and operations docs now name the `mcp.conflict` envelope with `details.review_error: "review.evidence_required"`; the Scope guard glossary entry was updated; and the prompt test assertions were strengthened while a tautological test assertion was removed.
