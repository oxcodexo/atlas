# 06: Source format visibility

**What to build:** The student can see a source's file format alongside its pedagogical kind, without confusing the two. Sources show a derived format badge, the Sources page filters by format, and the upload form calls `kind` “Document type.” The format is derived from the recorded media type, so there is no migration and no new upload field.

**Blocked by:** 03 (ADA ingestion and page viewer), 04 (UI language and localized diagnostics).

**Status:** done

- [x] A single mapping derives `format` from `media_type` with stable codes `pdf`, `docx`, `pptx`, `image`, and `other` for unknown values. The mapping covers every supported upload type and has unit tests.
- [x] `source_dict` includes the derived `format` field, and the source list, source detail, and page APIs keep their existing shape otherwise.
- [x] Source cards and the source viewer show kind and format as separate translated badges; the pedagogical kind remains `slides`, `td`, `exam`, `external`, or `notes`.
- [x] The upload form label changes from “Type” to “Document type” / “Type de document”; the kind options and API field names are unchanged.
- [x] The Sources page has a translated format filter that composes with the archived toggle, shows the correct empty state, and does not trigger a server-side schema or query change beyond the existing source list.
- [x] Ticket 07 adds the same format filter and result field to source search, using the same derivation helper.
- [x] API tests cover each supported media type and the unknown fallback; Playwright covers the badge and filter for a PDF source while keeping the French source title unchanged.
- [x] README and `docs/operations.md` describe the kind/format distinction.

## Comments

- Implementation: `9b28473` (`feat(sources): derive and show source formats`).
- Review fixes: `8b49b69` (`fix(sources): address source format review findings`).
- The Sources page also filters by pedagogical kind, matching spec user story 3; the kind and format filters compose with each other and with the archived toggle.
- The shared `format_for_media_type` helper is exported for ticket 07; search itself lands with that ticket.
- Verification: `uv run pytest` (114 passed), `make lint`, `make typecheck`, `npm --prefix frontend run build` (locale parity 313 keys, typecheck, Vite build), and `cd frontend && npx playwright test` (4 passed: login/language, runtime settings, source citation fidelity, source kind/format badges and filters).

