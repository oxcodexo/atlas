# 01: Design-system foundation, sidebar shell, and theme

**What to build:** Establish the new visual foundation for the study app: Tailwind CSS v4 with the Vite integration, shadcn/ui-style local components built on Radix primitives, lucide icons, and CSS-variable tokens for an evolved ATLAS light/dark identity. Rework the shell into a left sidebar for the four destinations (Sources, Wiki, System, Settings), a compact top bar with page context, theme control, account, and Open ATLAS, and an accessible mobile drawer. Support system-first theming with a persisted Light/Dark/System choice. Restyle Login and moved-to-chat notices on the new system while existing pages keep working until their redesign tickets land.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] Tailwind CSS v4, the Vite plugin, Radix-based local UI primitives (dialog, alert dialog, tabs, dropdown menu, tooltip, switch, select), and lucide icons are integrated and pass the existing locale-parity, TypeScript, and Vite production build checks.
- [x] CSS-variable design tokens define light and dark themes in the evolved ATLAS green identity; shared button, card, badge, input, dialog, and state primitives exist for later page tickets.
- [x] The shell renders a left sidebar with exactly Sources, Wiki, System, and Settings and collapses into an accessible mobile drawer; the top bar contains page context, theme control, account, and a prominent Open ATLAS link that preserves origin-aware behavior without embedding the gateway token.
- [x] The theme follows the operating system preference on first visit; the Light/Dark/System control persists per browser and applies before first paint; both themes have readable contrast and visible keyboard focus.
- [x] Login and moved-to-chat pages are restyled; Wiki login landing, moved-route notices, redirects, existing routes, and authentication remain intact.
- [x] The design-system decision is recorded in an ADR; all new shell/theme copy has English and French parity; browser tests cover sidebar navigation, mobile drawer, theme selection and persistence, and Open ATLAS origins.

## Comments

Implemented in `705a283` (design-system foundation, sidebar shell, theme, ADR-0017, and Playwright coverage) and `ae9502e` (code-review fixes).

Verification:

- `npm --prefix frontend run build` — locale parity (702 keys), `tsc --noEmit`, and Vite production build pass.
- `cd frontend && npx playwright test` — 24 passed (includes new `e2e/shell.spec.ts` coverage for sidebar navigation, mobile drawer focus/Escape/navigation, theme system/light/dark persistence and pre-paint application, and origin-aware Open ATLAS; updated login account-menu sign-out).
- Manual visual check of Login, Wiki/moved-route states, and mobile drawer in light and dark themes at desktop and mobile widths.
- Code review (Standards + Spec) fixes: removed dead legacy shell/login CSS, mapped `--highlight`, single theme storage read, removed cross-tab sync, added valid page-context group semantics, restored the moved-to-chat heading, required translated close labels on dialog/sheet primitives, and reused the theme mode guard.
