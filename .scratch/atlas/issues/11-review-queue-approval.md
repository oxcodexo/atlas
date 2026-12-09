# 11: Review queue and approval

**What to build:** A human review queue for AI-written pages, proposed changes, and exam-critical material. The student sees a diff, approves or rejects it, and the decision becomes a Git commit and an audit record; approved pages cannot be silently overwritten.

**Blocked by:** 08 (Wiki foundation), 09 (Source pages and evidence).

**Status:** done

- [x] Review items support wiki pages, quiz items, and exam simulations, with normal or exam-critical tier, status, requester, assignee, and decision.
- [x] The queue UI filters by tier and status and shows a diff between the proposed and current page.
- [x] Approval updates frontmatter/status and commits to Git; rejection leaves the approved page unchanged and keeps the draft out of canonical retrieval.
- [x] Exam-critical approval requires at least one official or external evidence record and explains the block when evidence is missing.
- [x] Agents and normal edits cannot overwrite an approved page; a proposal creates a review item instead.
- [x] Reviewer, decision, timestamp, and reason are audited.
- [x] A seeded draft can be approved end-to-end in the UI for demonstration.

## Comments

Implemented in `0fb7f6b` (feature) and `488103f` (review fixes).

- `review_items` and `audit_log` are backed by migration `0008_review_queue`.
  Queue endpoints list/filter, expose current/proposed content with a
  metadata-and-body diff, evidence status, and the audit trail.
- Approval applies the page through `WikiService`, updates frontmatter and the
  stored status, commits to Git, reindexes the approved page, and writes an
  audit row. Rejection and changes-requested leave the page untouched and keep
  drafts out of canonical retrieval. A reason is required for both.
- Exam-critical review requires a resolved official or external evidence
  record. The tier is also derived from page frontmatter, so submitting a page
  as normal cannot bypass the gate; missing, broken, and non-official evidence
  blocks explain themselves through a stable code and English fallback.
- Approved pages stay read-only. The wiki page now offers a proposal form that
  creates a review item instead of overwriting the page; the queue can approve,
  reject, or request changes.
- Verification: `uv run pytest -q` (181 passed), `make lint` equivalents
  (`ruff check`, `ruff format --check`, `mypy src`), `npm --prefix frontend run
  build`, and Playwright `review.spec.ts` plus `wiki.spec.ts` (3 passed).
