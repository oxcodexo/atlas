# 03: Use icon-only actions for Source and Trash cards

**What to build:** Convert **Open**, **Edit metadata**, **Reingest**, and **Move
to Trash** on **Imported documents** Source cards into icon-only lucide buttons
with tooltips on hover and keyboard focus and accessible names from the existing
translated labels in English and French. Preserve existing test IDs,
destructive styling, progress, and busy/disabled semantics. Apply the same
icon-only tooltip pattern to **Restore** and **Delete permanently** on **Trash**
cards.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Active Source cards expose four icon-only actions (Open, Edit metadata,
      Reingest, Move to Trash) with accessible names and hover/focus tooltips
      in English and French.
- [ ] Existing action test IDs, workflows, destructive styling, and
      busy/disabled states remain intact.
- [ ] Trash cards expose icon-only Restore and Delete permanently actions with
      the same accessible-name and tooltip behavior.
- [ ] Playwright e2e asserts the accessible names/tooltips and action behavior;
      existing source specs stay green.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
