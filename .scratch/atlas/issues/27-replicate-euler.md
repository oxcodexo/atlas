# 27: Replicate to EULER

**What to build:** The ADA pipeline is reused for a second course. EULER's Mathématiques Appliquées à l'IA gets its own sources, tutor prompt, MCP scope, quizzes, and starter golden set without schema changes, proving the architecture is genuinely multi-course.

**Blocked by:** 17 (ATLAS delegation and six-agent topology), 21 (Quiz/progress MCP and exam-critical review), 24 (Golden set evaluation harness).

**Status:** done

- [x] EULER is configured with the display name `Mathématiques Appliquées à l'IA`, scope token, tutor prompt and tool policy, and model assignment.
- [x] At least one EULER source is ingested, one cited source or concept page is approved, and one cited tutor answer works.
- [x] One EULER quiz is generated, taken, scored, and reflected in mastery.
- [x] EULER's token cannot read or write ADA's private data, and ADA's token cannot read or write EULER's.
- [x] A starter EULER golden set exists.
- [x] The replication checklist records every course-specific setting and confirms no schema change was needed.

## Comments

Implemented in `7fb3b07` with review fixes in `b993439`.

Verification:
- `uv run pytest -q` — 420 passed.
- `make lint` — Ruff check and format pass; frontend TypeScript typecheck passes.
- `make typecheck` — mypy reports no issues in 57 source files; frontend typecheck passes.
- `make golden-set-check COURSE=euler` — golden set v1, 20 questions, all 25 reference citations match the live source.
- `make golden-set-check` (ADA compatibility path) — golden set v5, 20 questions, all 20 reference citations match.

Live EULER verification on the local Compose stack (2026-12-14):
- Ingested `evals/euler/sources/mathematiques-appliquees-ia.pdf` as `Mathématiques Appliquées à l'IA — Notes de cours` (`6f4f5452-158e-4724-9fa9-9085895c8c9b`, course `euler`, kind `slides`, sensitivity `course`); ingestion reached `ready` with 6 pages and the source page `euler.source.mathematiques-appliquees-a-l-ia-notes-de-cours` was approved. The PDF is a committed synthetic starter pack, labeled as such in `evals/euler/sources/README.md` and the golden-set notes, so the reference check is reproducible until official EULER material is available.
- Created and approved the cited concept page `euler.concept.derivees-et-gradient` with evidence from the ingested source.
- Asked `openclaw/euler` for the derivative of x^2; the answer quoted `La dérivée de x^2 est 2x.`, cited `Mathématiques Appliquées à l'IA — Notes de cours` p. 1, and returned the unchanged citation URL `http://127.0.0.1:8000/sources/6f4f5452-158e-4724-9fa9-9085895c8c9b?page=1&bbox=0.1008,0.0773,0.7137,0.2804` (HTTP 200). The audit log recorded EULER `source_search`, `source_get_page`, `wiki_get`, `progress_get`, and `quiz_generate` tool calls.
- Generated approved EULER quiz `2e8f8a1c-3633-44e0-87ff-94a8e275c697` (`Derivatives: Basic Rule`, multiple-choice, concept `euler.concept.derivative`, cited to the source page), submitted attempt `6e6e87f1-3162-448d-8aa2-d7cee39931fc` scored `1.0` (1/1), and verified mastery for `euler.concept.derivative` updated to alpha 3 / beta 2 (mastery 0.60, band `developing`).
- Bidirectional isolation: `tests/test_mcp.py::test_ada_and_euler_tokens_cannot_read_each_others_private_data` proves neither token can read the other course's restricted source or personal wiki page, and neither can write across courses. Live probes confirmed EULER→ADA and ADA→EULER `wiki_apply` return `mcp.forbidden_scope`, and ADA `quiz_get`/`progress_get` on EULER return `mcp.forbidden_scope` while EULER's own calls succeed.
- No schema change was needed: `git diff 7dce80b..HEAD -- migrations/` is empty and the course code was already in the v1 topology.

Review fixes: typed the golden-set course with the `Course` literal, replaced substring-prone EULER key-point labels with full phrases and guarded reference-answer scoring with a test, removed duplicated test blocks in the repository golden-set and bidirectional isolation tests, made the EULER prompt language and citation examples course-specific, and added the gateway entrypoint bundle loop and delegation smoke fixture to `docs/replication.md`.
