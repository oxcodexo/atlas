# 03: ADA ingestion and page viewer

**What to build:** The student can upload an ADA deck, TD, exam, or image, tag it with course, kind, and sensitivity, and watch a durable ingestion job turn it into page-level text. A source viewer shows each page, its extracted content, and the bounding box for a cited passage; replacement files create new versions while old citations stay readable.

**Blocked by:** 01 (Walking skeleton: Compose, login, health).

**Status:** ready-for-agent

- [ ] PDF, DOCX, PPTX, and image uploads accept course, kind, sensitivity, and title; the file hash is recorded and duplicates are detected.
- [ ] Ingestion is a visible job with progress, error details, and retry; retry does not require re-uploading the file.
- [ ] Docling extracts page-level text, tables, and formulas with page numbers and bounding boxes.
- [ ] A quality gate sends failed pages to LlamaParse only when the key is configured and sensitivity is `course`; the engine used is stored per page.
- [ ] The source list and viewer show pages, extracted text, and a highlighted bounding box; a citation link can open the correct page.
- [ ] Re-ingesting a changed file creates a new source version; archiving hides a source from new searches while old evidence still resolves.
- [ ] Tests use small PDF/DOCX/PPTX/image fixtures, a fake LlamaParse, and real Docling for the fixture pages.
