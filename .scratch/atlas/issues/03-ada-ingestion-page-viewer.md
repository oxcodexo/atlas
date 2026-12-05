# 03: ADA ingestion and page viewer

**What to build:** The student can upload an ADA deck, TD, exam, or image, tag it with course, kind, and sensitivity, and watch a durable ingestion job turn it into page-level text. A source viewer shows each page, its extracted content, and the bounding box for a cited passage; replacement files create new versions while old citations stay readable.

**Blocked by:** 01 (Walking skeleton: Compose, login, health).

**Status:** done

- [x] PDF, DOCX, PPTX, and image uploads accept course, kind, sensitivity, and title; the file hash is recorded and duplicates are detected.
- [x] Ingestion is a visible job with progress, error details, and retry; retry does not require re-uploading the file.
- [x] Docling extracts page-level text, tables, and formulas with page numbers and bounding boxes.
- [x] A quality gate sends failed pages to LlamaParse only when the key is configured and sensitivity is `course`; the engine used is stored per page.
- [x] The source list and viewer show pages, extracted text, and a highlighted bounding box; a citation link can open the correct page.
- [x] Re-ingesting a changed file creates a new source version; archiving hides a source from new searches while old evidence still resolves.
- [x] Tests use small PDF/DOCX/PPTX/image fixtures, a fake LlamaParse, and real Docling for the fixture pages.

## Comments

- Implemented in `f50c68d`; review fixes in `0971da6`.
- Verified with `uv run pytest -q` (72 passed, including real Docling on the four
  fixtures), `uv run ruff check src tests`, `uv run mypy src`, `npm run build`,
  and `npm run e2e` (login plus citation deep-link and bbox highlight).
- Docling 2.156 extracts the PDF, DOCX, PPTX, and image fixtures. LlamaParse is
  faked at its HTTP boundary. Re-ingest and version/archive flows are covered in
  `tests/test_sources.py`; the sensitivity-aware fallback is covered in
  `tests/test_ingestion.py`; the citation URL and highlight are covered in
  `frontend/e2e/source-citation.spec.ts`.

