# 11: Refresh and audit System and Approvals

**What to build:** Apply the refreshed visual identity to the System page
(health, audit, usage, backups, and related panels) and the Approvals page
(queue, diffs, decisions, citations, short-answer and rubric feedback). Audit
with the UI/accessibility guidelines and fix all actionable layout,
keyboard/focus, labels/ARIA, contrast, responsive, and English/French issues.
Preserve existing System and Approvals behavior, copy, and stable test IDs.

**Blocked by:** 05

**Status:** done

- [x] System and Approvals pages, including review/diff/citation/feedback
      states, use the refreshed tokens/primitives consistently and have no
      actionable audit findings in light/dark, English/French, desktop/mobile.
- [x] Existing health, audit, usage, backups, approvals decision, citation,
      rubric, copy, and test-ID behavior is preserved; relevant Playwright specs
      pass.
- [x] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [x] Frontend locale parity, TypeScript, and Vite production build pass.

## Comments

- Implemented in `2472c5c` (`Refresh System and Approvals pages`).
- Refreshed the System header, quick links, status/service cards, model doctor,
  backup/usage cards, and audit list with the shared ultramarine/saffron tokens,
  typography utilities, and icon tiles. Refreshed the Approvals header, filters,
  queue, detail metadata, diff, evidence, audit, and decision panel plus the
  short-answer/rubric/citation components.
- Fixed mobile overflow from the fixed-width diff lines by using a fluid
  two-track diff grid with wrapping, and hardened long unbroken content across
  audit entries, approvals metadata/evidence, citations, rubric criteria,
  short-answer fields, and technical details using `min-w-0` and
  `[overflow-wrap:anywhere]`.
- Added approval-reason validation focus management and ARIA wiring
  (`aria-invalid`, `aria-describedby`, `role="alert"`), cleared on input/item
  changes; preserved existing copy, behavior, and stable test IDs. Added
  Playwright regressions for mobile diff fit, reason validation focus/ARIA,
  long citation/rubric/feedback content, long System audit entries at mobile and
  desktop widths, and French System/Approvals parity.
- Verification:
  - `npm --prefix frontend run build` — locale parity (857 keys), `tsc --noEmit`,
    and Vite production build pass.
  - Serialized Playwright run of `design-system`, `login`, `review`, `shell`,
    `source-citation`, `system`, and `wiki-overflow` specs — 28 passed.
  - Playwright CLI browser sweep at 1280x900 and 390x844, light/dark, English/
    French across `/system` and `/system/approvals`: no horizontal overflow or
    clipping, no console errors, visible keyboard focus rings, working mobile
    navigation dialog focus trap/Escape restoration, and approval reason
    validation focus/ARIA behavior.
  - Temporary Vite config, screenshots, browser artifacts, and dev server
    removed before commit.
- Merged `feat/study-app-ui-refresh` in `0d76523` (`Merge branch
  'feat/study-app-ui-refresh' into
  ticket/11-refresh-system-and-approvals`), keeping both the new
  `panelTitleClass` and the wrapped `sectionTitleClass` plus the refreshed
  `TechnicalDetails`. Post-merge `npm --prefix frontend run build` passed and the
  serialized Playwright run added `source-viewer` coverage (8 specs, 32 passed).
