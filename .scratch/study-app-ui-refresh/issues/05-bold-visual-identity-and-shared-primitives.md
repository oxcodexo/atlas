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

**Status:** done

- [x] The refreshed identity introduces a distinct accent palette and
      typographic hierarchy using only the system font stack, with no bundled
      font files or external font/CDN requests.
- [x] Semantic CSS-variable token names and architecture are preserved; both
      light and dark themes have readable contrast and visible focus states;
      the pre-paint theme contract stays aligned with the theme provider.
- [x] Shared primitives and shared state/feedback components are refreshed
      consistently through tokens/utilities; no page-specific CSS is added.
- [x] ADR-0017 is amended with the refreshed visual direction, and the glossary
      remains unchanged because no new domain terms are introduced.
- [x] Existing shell/theme Playwright specs and the frontend build pass with
      no behavior, copy, or test-ID regressions.

## Comments

Implemented in 5eb8aaf (`Refresh study app visual identity and shared primitives`).

- Replaced the green/neutral identity with an ultramarine-ink, saffron-highlighter
  system in `frontend/src/styles.css`: cool paper light surfaces, deep
  ink-indigo dark surfaces, dark ink sidebar tokens in both themes, crisp
  indigo borders, compact layered elevation, and a `0.5rem` base radius. All
  existing semantic token names and the CSS-variable architecture are
  preserved; only additive tokens (`--scrim`/`--color-scrim`, `--font-system`)
  were introduced.
- Removed `"Inter"` and switched to a system-only font stack declared as
  `--font-system` and mapped to Tailwind's `--font-sans`; no webfonts,
  `@font-face` rules, or external/CDN assets are requested. Strengthened the
  shared hierarchy via `lib/styles.ts`, headings with balanced wrapping and
  tighter tracking, and refreshed shared primitives and feedback components
  (`button`, `card`, `badge`, form controls, `dialog`, `alert-dialog`, `sheet`,
  `dropdown-menu`, `select`, `tabs`, `tooltip`, `notice`, `state`,
  `LoadingScreen`). No page-specific CSS was added, and no shell, route, copy,
  behavior, or test-ID changes were made.
- Amended `docs/adr/0017-design-system-shell-theme.md` with the refreshed
  palette, typography, contrast/focus, and shared-primitive direction.
  `GLOSSARY.md` is unchanged. The pre-paint theme contract
  (`frontend/index.html` and `frontend/src/theme.tsx`) is untouched and its
  spec still passes.
- Added `frontend/e2e/design-system.spec.ts` covering semantic token
  preservation, light/dark contrast, theme differentiation, system-only font
  stack with no font/external requests, and visible keyboard focus on shared
  primitives in both themes.
- Verification: `npm --prefix frontend run build` passed (locale parity 856
  keys, `tsc --noEmit`, Vite build); full Playwright suite passed 43/43 tests.
  Browser-checked light and dark themes at 1280x900 (login, wiki, sources,
  system, approvals, settings, dialogs) plus mobile drawer at 390x844, with
  Playwright CLI artifacts removed and dev server stopped afterward.
