# 08: Wiki foundation

**What to build:** A browsable, editable Markdown wiki with typed pages, provenance frontmatter, Git history, generated indexes, and lint. The student can create a note, read a page, search the wiki, and see who wrote what and whether it is approved.

**Blocked by:** 01 (Walking skeleton: Compose, login, health).

**Status:** done

- [x] Wiki pages are Markdown plus `atlas/wiki/v1` frontmatter and live in course-namespaced concept, source, synthesis, report, and note collections.
- [x] Creating or editing a student note commits to Git with actor, page, and status; history and revert are available in the UI.
- [x] Root index, course indexes, write log, and schema document are regenerated on every write.
- [x] Lint reports broken links, invalid frontmatter, missing evidence, orphans, and stale drafts; it runs on write and on demand.
- [x] Browse, search, and read views show provenance and status badges; approved pages rank above drafts.
- [x] Approved pages are read-only in the normal editor; direct edits are rejected, and the review queue later adds the proposal path.
- [x] Tests cover Git commits, lint findings, search ranking, note creation, and approved-page protection.

## Comments

Implemented in `7f17901` (`feat(wiki): add git-backed markdown wiki foundation`).
Review fixes landed in `625d072` (write/editability refactor) and `0a2ab48`
(link navigation, non-note approval, provenance copy, lint ordering, write-log
pending row, revert guard).

Verification:

- `uv run pytest -q` — 140 passed, including the new wiki API coverage for
  Git commits, note create/edit/revert, lint findings, rank ordering, approved
  page protection, non-note approval, link resolution, and YAML timestamp
  round-trips.
- `make lint` — Ruff check and format check passed; frontend typecheck passed.
- `make typecheck` — mypy passed for 34 source files; frontend typecheck passed.
- `npm --prefix frontend run build` — production SPA build passed.
- `npm --prefix frontend run e2e` — 6 Playwright tests passed, including
  `wiki.spec.ts` creating, editing, linking, approving, and searching a note.
- `docker compose config` — resolved with the new `wiki` volume and
  `ATLAS_WIKI_DIR=/data/wiki` configuration.
