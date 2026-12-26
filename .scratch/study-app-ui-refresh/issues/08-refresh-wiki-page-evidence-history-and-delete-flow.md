# 08: Refresh and audit Wiki page view, evidence, history, and delete flow

**What to build:** Apply the refreshed visual identity to the Wiki page view:
header and actions, notices, edit and propose-change forms, Markdown reading
card, evidence section, history and revert flow, write-lint panel, and the Wiki
delete-impact dialog. Audit with the UI/accessibility guidelines and fix all
actionable layout, keyboard/focus, labels/ARIA, contrast, responsive, and
English/French issues while preserving the overflow containment and all
existing Wiki page workflows, copy, and stable test IDs.

**Blocked by:** 04, 05

**Status:** ready-for-agent

- [ ] Wiki page view and its dialogs/forms/sections use the refreshed
      tokens/primitives consistently and have no actionable audit findings in
      light/dark, English/French, desktop/mobile.
- [ ] Overflow containment remains effective: no page-level horizontal scroll
      for wide Markdown tables or long content, and no clipped content.
- [ ] Existing edit, propose, approve, deprecate, revert, evidence, history,
      delete-impact, copy, and test-ID behavior is preserved; relevant
      Playwright specs pass.
- [ ] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
