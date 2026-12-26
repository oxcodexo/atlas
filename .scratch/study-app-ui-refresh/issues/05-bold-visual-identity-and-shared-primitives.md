# 05: Establish bold visual identity and refresh shared primitives

**What to build:** Apply the `frontend-design` and `web-design-guidelines`
skills to create a bold new visual identity for the Study app: a distinct new
accent palette and stronger typography hierarchy with a more intentional
surface/spacing/elevation treatment in both light and dark themes. Keep the
CSS-variable token architecture and semantic token names, keep the system font
stack only (no bundled webfonts, no CDN), and refresh shared primitives and
shared state/feedback components using tokens and utilities rather than
page-specific CSS. Preserve the pre-paint theme contract, sidebar shell,
routes, behaviors, copy, and test IDs. Amend ADR-0017 with the refreshed visual
direction.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] The refreshed identity introduces a distinct accent palette and
      typographic hierarchy using only the system font stack, with no bundled
      font files or external font/CDN requests.
- [ ] Semantic CSS-variable token names and architecture are preserved; both
      light and dark themes have readable contrast and visible focus states;
      the pre-paint theme contract stays aligned with the theme provider.
- [ ] Shared primitives and shared state/feedback components are refreshed
      consistently through tokens/utilities; no page-specific CSS is added.
- [ ] ADR-0017 is amended with the refreshed visual direction, and the glossary
      remains unchanged because no new domain terms are introduced.
- [ ] Existing shell/theme Playwright specs and the frontend build pass with
      no behavior, copy, or test-ID regressions.
