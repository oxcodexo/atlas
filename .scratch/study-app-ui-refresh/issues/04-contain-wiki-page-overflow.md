# 04: Contain Wiki page width overflow

**What to build:** Keep Wiki pages within the viewport width. Constrain page
grid tracks and cards so wide Markdown content cannot stretch the page, wrap
long words, URLs, and unbroken inline code inside the reading card, wrap wide
Markdown tables in their own bounded horizontally scrollable container inside
the card, and keep fenced code blocks scrolling internally. Header, notices,
evidence, history, and lint sections must also stay within the viewport width,
with no content clipped.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] A Wiki page containing a wide Markdown table has no horizontal page
      scroll (`scrollWidth <= clientWidth`) at desktop and mobile viewports.
- [ ] Wide tables scroll horizontally inside a bounded container within the
      card; code blocks scroll internally; long words/URLs wrap in prose; no
      content is hidden or clipped.
- [ ] Page header, notices, evidence, history, and lint cards remain within the
      viewport width.
- [ ] Existing Wiki edit, review, evidence, and history flows and test IDs are
      preserved; a Playwright e2e regression with a wide table passes.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
