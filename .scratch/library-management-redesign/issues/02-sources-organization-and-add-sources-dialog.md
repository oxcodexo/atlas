# 02: Sources organization, unified Add sources dialog, and source viewer redesign

**What to build:** Organize the Sources page around the six tutors and one import surface. Rebuild Sources with the new design system into collapsible tutor sections, a URL-backed toolbar with metadata search and tutor/kind/format/status/sensitivity filters, and a header **Add sources** dialog that handles one or many files through the existing durable batch contract. Fold the legacy single-file upload form into that dialog while keeping the backend single-file contract compatible. Restyle source cards and the source viewer, preserving citations, page navigation, evidence, version/replace, reingest, local-only warnings, and badges. Existing source actions, including interim Archive until ticket 03, keep working.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme

**Status:** ready-for-agent

- [ ] Active sources are grouped by tutor in fixed order (ADA, EULER, TURING, CODD, SHANNON, BERNERS); each non-empty section starts expanded with a count; empty tutors are hidden unless selected in the tutor filter; collapse state persists per browser.
- [ ] The toolbar search filters by source title and filename; tutor, kind, format, status, and sensitivity filters plus the query are stored in the URL and reproduced on reload or copied link.
- [ ] The **Add sources** dialog supports drag-and-drop and mixed PDF, DOCX, PPTX, and image selection for one or many files using the existing batch API; pre-upload table, default and per-file course/sensitivity overrides, auto-detected title/kind, per-file progress, isolated retries, per-file duplicate Skip/Add as new version, and the completion "Ask ATLAS about these sources" `?draft=` link all work.
- [ ] The legacy single-file upload form is removed from the UI; the backend single-file upload contract remains available.
- [ ] Source cards and the source viewer use the new components and preserve citation anchors, page navigation, evidence, replace/new-version, reingest, local-only warnings, badges, and existing actions.
- [ ] Loading, empty, filtered-empty, and error states are restyled consistently; stable test IDs exist for new interactions; English/French parity holds; updated source, batch, citation, and format Playwright and API tests pass.
