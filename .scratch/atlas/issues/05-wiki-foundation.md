# 05: Wiki foundation

**What to build:** A browsable, editable Markdown wiki with typed pages, provenance frontmatter, Git history, generated indexes, and lint. The student can create a note, read a page, search the wiki, and see who wrote what and whether it is approved.

**Blocked by:** 01 (Walking skeleton: Compose, login, health).

**Status:** ready-for-agent

- [ ] Wiki pages are Markdown plus `atlas/wiki/v1` frontmatter and live in course-namespaced concept, source, synthesis, report, and note collections.
- [ ] Creating or editing a student note commits to Git with actor, page, and status; history and revert are available in the UI.
- [ ] Root index, course indexes, write log, and schema document are regenerated on every write.
- [ ] Lint reports broken links, invalid frontmatter, missing evidence, orphans, and stale drafts; it runs on write and on demand.
- [ ] Browse, search, and read views show provenance and status badges; approved pages rank above drafts.
- [ ] Approved pages are read-only in the normal editor; direct edits are rejected, and the review queue later adds the proposal path.
- [ ] Tests cover Git commits, lint findings, search ranking, note creation, and approved-page protection.
