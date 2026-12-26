# 09: Refresh and audit Sources library and dialogs

**What to build:** Apply the refreshed visual identity to the Sources library
page: toolbar and filters, tutor sections, active Source cards, Trash cards,
**Add sources** dialog, **Edit metadata** dialog, and purge consequences dialog.
Audit with the UI/accessibility guidelines and fix all actionable layout,
keyboard/focus, labels/ARIA, contrast, responsive, and English/French issues.
Preserve the staged-table layout fix, icon-only actions, icon tooltips, batch
flows, source lifecycle flows, copy, and stable test IDs.

**Blocked by:** 02, 03, 05

**Status:** ready-for-agent

- [ ] Sources library, cards, Trash view, and all Sources dialogs use the
      refreshed tokens/primitives consistently and have no actionable audit
      findings in light/dark, English/French, desktop/mobile.
- [ ] The staged-table desktop fit and mobile stacked layout remain intact;
      all staged columns stay visible without horizontal scroll.
- [ ] Source and Trash actions remain icon-only with accessible names and
      tooltips; existing test IDs, batch flows, metadata editing, trash/restore,
      and purge flows are preserved; relevant Playwright specs pass.
- [ ] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
