# 04: Contain Wiki page width overflow

**What to build:** Keep Wiki pages within the viewport width. Constrain page
grid tracks and cards so wide Markdown content cannot stretch the page, wrap
long words, URLs, and unbroken inline code inside the reading card, wrap wide
Markdown tables in their own bounded horizontally scrollable container inside
the card, and keep fenced code blocks scrolling internally. Header, notices,
evidence, history, and lint sections must also stay within the viewport width,
with no content clipped.

**Blocked by:** 01

**Status:** done

- [x] A Wiki page containing a wide Markdown table has no horizontal page
      scroll (`scrollWidth <= clientWidth`) at desktop and mobile viewports.
- [x] Wide tables scroll horizontally inside a bounded container within the
      card; code blocks scroll internally; long words/URLs wrap in prose; no
      content is hidden or clipped.
- [x] Page header, notices, evidence, history, and lint cards remain within the
      viewport width.
- [x] Existing Wiki edit, review, evidence, and history flows and test IDs are
      preserved; a Playwright e2e regression with a wide table passes.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

Implemented in e9d7004 (`Contain Wiki page width overflow`).

- Constrained the Wiki page grid to a single `minmax(0, 1fr)` track, added
  `min-w-0` to page sections, cards, and grid children, and allowed long prose,
  URLs, and inline code to wrap with `overflow-wrap: anywhere`.
- Wrapped Markdown tables in a bounded, horizontally scrollable
  `wiki-table-scroll` container inside the reading card while preserving
  natural table column widths. Fenced code blocks scroll internally with
  `whitespace-pre` code so long lines are not clipped.
- Added `frontend/e2e/wiki-overflow.spec.ts` covering a newly created
  wide-table note at desktop (1280x900) and mobile (390x844), edit/save/approve
  states, and a stubbed source page for header, source-managed, read-only,
  evidence, and history containment. Assertions cover document overflow,
  top-level section bounds, table container bounds and scrollability, internal
  code-block scrolling, and wrapped prose.
- Verified `npm --prefix frontend run build` (locale parity at 856 keys,
  `tsc --noEmit`, Vite production build) and a serialized Playwright run of
  `wiki-overflow.spec.ts`, `wiki.spec.ts`, `wiki-home.spec.ts`,
  `wiki-search.spec.ts`, `source-metadata.spec.ts`, and `review.spec.ts`
  (17 passed).
- Verified live source page
  `shannon.source.partie-03-assistants-ia-demander-verifier-citer` via the
  Vite dev server: `scrollWidth === clientWidth` at 1280x900 and 390x844, no
  elements outside bounded scroll containers exceeded the viewport, and
  desktop/mobile screenshots were reviewed.
