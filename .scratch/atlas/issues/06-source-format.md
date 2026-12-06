# 06: Source format visibility

**What to build:** The student can see a source's file format alongside its pedagogical kind, without confusing the two. Sources show a derived format badge, the Sources page filters by format, and the upload form calls `kind` “Document type.” The format is derived from the recorded media type, so there is no migration and no new upload field.

**Blocked by:** 03 (ADA ingestion and page viewer), 04 (UI language and localized diagnostics).

**Status:** ready-for-agent

- [ ] A single mapping derives `format` from `media_type` with stable codes `pdf`, `docx`, `pptx`, `image`, and `other` for unknown values. The mapping covers every supported upload type and has unit tests.
- [ ] `source_dict` includes the derived `format` field, and the source list, source detail, and page APIs keep their existing shape otherwise.
- [ ] Source cards and the source viewer show kind and format as separate translated badges; the pedagogical kind remains `slides`, `td`, `exam`, `external`, or `notes`.
- [ ] The upload form label changes from “Type” to “Document type” / “Type de document”; the kind options and API field names are unchanged.
- [ ] The Sources page has a translated format filter that composes with the archived toggle, shows the correct empty state, and does not trigger a server-side schema or query change beyond the existing source list.
- [ ] Ticket 07 adds the same format filter and result field to source search, using the same derivation helper.
- [ ] API tests cover each supported media type and the unknown fallback; Playwright covers the badge and filter for a PDF source while keeping the French source title unchanged.
- [ ] README and `docs/operations.md` describe the kind/format distinction.
