# 03: Use icon-only actions for Source and Trash cards

**What to build:** Convert **Open**, **Edit metadata**, **Reingest**, and **Move
to Trash** on **Imported documents** Source cards into icon-only lucide buttons
with tooltips on hover and keyboard focus and accessible names from the existing
translated labels in English and French. Preserve existing test IDs,
destructive styling, progress, and busy/disabled semantics. Apply the same
icon-only tooltip pattern to **Restore** and **Delete permanently** on **Trash**
cards.

**Blocked by:** 01

**Status:** done

- [x] Active Source cards expose four icon-only actions (Open, Edit metadata,
      Reingest, Move to Trash) with accessible names and hover/focus tooltips
      in English and French.
- [x] Existing action test IDs, workflows, destructive styling, and
      busy/disabled states remain intact.
- [x] Trash cards expose icon-only Restore and Delete permanently actions with
      the same accessible-name and tooltip behavior.
- [x] Playwright e2e asserts the accessible names/tooltips and action behavior;
      existing source specs stay green.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

- Implementation: `f531fce` — replaces Source card Open/Edit metadata/Reingest/
  Move to Trash and Trash card Open/Restore/Delete permanently controls with
  icon-only lucide buttons/links wrapped in the shared Radix tooltip primitive.
  Accessible names and tooltip text reuse the existing `sources.*` translations;
  existing test IDs and destructive/busy/disabled behavior are preserved, and
  `source-open-{id}` was added for the Open action.
- Added `frontend/e2e/source-actions.spec.ts` covering icon-only semantics,
  accessible names, hover and keyboard-focus tooltips in English and French,
  Open/Edit/Reingest/Trash/Restore/Purge workflows, destructive styling, and
  busy/disabled states.
- Verification:
  - `npm --prefix frontend run build` passed (locale parity 856 keys,
    `tsc --noEmit`, Vite production build).
  - `npx playwright test e2e/source-actions.spec.ts` — 3 passed.
  - `npx playwright test e2e/source-actions.spec.ts e2e/source-batch.spec.ts
    e2e/source-citation.spec.ts e2e/source-format.spec.ts
    e2e/source-metadata.spec.ts e2e/sensitivity.spec.ts
    e2e/sources-organization.spec.ts` — 15 passed.
