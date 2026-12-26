# 11: Refresh and audit System and Approvals

**What to build:** Apply the refreshed visual identity to the System page
(health, audit, usage, backups, and related panels) and the Approvals page
(queue, diffs, decisions, citations, short-answer and rubric feedback). Audit
with the UI/accessibility guidelines and fix all actionable layout,
keyboard/focus, labels/ARIA, contrast, responsive, and English/French issues.
Preserve existing System and Approvals behavior, copy, and stable test IDs.

**Blocked by:** 05

**Status:** ready-for-agent

- [ ] System and Approvals pages, including review/diff/citation/feedback
      states, use the refreshed tokens/primitives consistently and have no
      actionable audit findings in light/dark, English/French, desktop/mobile.
- [ ] Existing health, audit, usage, backups, approvals decision, citation,
      rubric, copy, and test-ID behavior is preserved; relevant Playwright specs
      pass.
- [ ] Browser verification via Playwright CLI shows no overflow, clipping, or
      console errors at desktop and mobile widths.
- [ ] Frontend locale parity, TypeScript, and Vite production build pass.
