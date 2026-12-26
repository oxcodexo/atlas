# 10: Refresh and audit Source viewer

**What to build:** Apply the refreshed visual identity to the Source viewer:
header and source actions, page navigation, extracted page/Markdown rendering,
citation anchors and bounding-box highlights, technical details, read-only
In Trash state, and edit/reingest/trash controls. Audit with the
UI/accessibility guidelines and fix all actionable layout, keyboard/focus,
labels/ARIA, contrast, responsive, and English/French issues. Preserve existing
viewer behavior, citation deep links, copy, and stable test IDs.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] Source viewer and its controls/states use the refreshed tokens/primitives
      consistently and have no actionable audit findings in light/dark,
      English/French, desktop/mobile.
- [ ] Existing page navigation, citation anchors/highlights, reingest, edit,
      trash, and read-only In Trash behavior, copy, and test IDs are preserved;
      relevant Playwright specs pass.
- [ ] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
