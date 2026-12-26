# 06: Refresh and audit shell, login, settings, and moved notices

**What to build:** Apply the refreshed visual identity to the Study app shell
(sidebar, mobile drawer, top bar, page context, Open ATLAS link, theme and
account menus), login, loading screen, settings, and moved notices. Audit these
screens with the UI/accessibility guidelines and fix all actionable layout,
keyboard/focus, labels/ARIA, contrast, responsive, and English/French issues.
Preserve existing routes, login landing on Wiki, four navigation destinations,
theme persistence, Open ATLAS origin behavior, copy, and stable test IDs.

**Blocked by:** 05

**Status:** done

- [x] Shell, login, loading, settings, and moved-notice screens use the
      refreshed tokens/primitives consistently and have no actionable audit
      findings in light/dark, English/French, desktop/mobile.
- [x] Existing behavior, routes, login landing, navigation destinations,
      theme persistence, Open ATLAS origin logic, copy, and test IDs are
      preserved; relevant Playwright specs pass.
- [x] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

Implemented in df8b406 (`Refresh shell, login, settings, and moved notices`).

- Refreshed the shell and menus with the ultramarine identity: stronger brand
  and active-nav treatment, skip link to `#main-content`, keyboard-focusable
  main target, compact 320px top bar with non-clipping page context (including
  French labels), refined theme/account triggers, and the Open ATLAS link with
  its arrow copy preserved and redundant icon removed. Added an inline SVG
  favicon and synchronized `theme-color` metadata in `index.html` and
  `theme.tsx`.
- Reworked the login screen with a split blueprint-panel identity, styled theme
  switcher, reusable error state, input capitalization/spellcheck hints, and
  `aria-invalid`/`aria-describedby` error wiring. Refreshed `LoadingScreen`,
  moved notices, and shared state/notice wrapping.
- Refined settings layout with tokenized typography and surfaces, `min-w-0`
  containment at 320px, localized validation errors, hint/error
  `aria-describedby` wiring, `noValidate` custom validation, focus management to
  the first invalid control, and an unsaved-changes `beforeunload` guard.
- Added English/French shell skip-link copy and regression coverage in
  `shell.spec.ts`, `login.spec.ts`, and `runtime-settings.spec.ts` for skip-link
  focus, 320px top-bar/context fit in English and French, and localized
  ingestion validation focus/ARIA.
- Verification: `npm --prefix frontend run build` passed (locale parity at 857
  keys, `tsc --noEmit`, Vite production build). Serialized Playwright run of
  `design-system.spec.ts`, `login.spec.ts`, `runtime-settings.spec.ts`,
  `shell.spec.ts`, and `system.spec.ts` passed 21/21 tests.
- Browser-checked through the worktree Vite server with Playwright CLI at
  1280x900, 390x844, and 320x720 in light/dark and English/French across shell
  routes, settings, moved notices, login, mobile drawer, and validation/error
  states: no horizontal overflow (`scrollWidth <= clientWidth`), no clipped
  content, no runtime/page/console errors (only expected auth/not-found API
  responses from intentional probes), dialog focus restoration verified, and
  temporary dev config/dev server removed afterward.
