# 06: Refresh and audit shell, login, settings, and moved notices

**What to build:** Apply the refreshed visual identity to the Study app shell
(sidebar, mobile drawer, top bar, page context, Open ATLAS link, theme and
account menus), login, loading screen, settings, and moved notices. Audit these
screens with the UI/accessibility guidelines and fix all actionable layout,
keyboard/focus, labels/ARIA, contrast, responsive, and English/French issues.
Preserve existing routes, login landing on Wiki, four navigation destinations,
theme persistence, Open ATLAS origin behavior, copy, and stable test IDs.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] Shell, login, loading, settings, and moved-notice screens use the
      refreshed tokens/primitives consistently and have no actionable audit
      findings in light/dark, English/French, desktop/mobile.
- [ ] Existing behavior, routes, login landing, navigation destinations,
      theme persistence, Open ATLAS origin logic, copy, and test IDs are
      preserved; relevant Playwright specs pass.
- [ ] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
