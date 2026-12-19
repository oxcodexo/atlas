# 09: Operations pages redesign

**What to build:** Migrate System, Approvals, and Settings onto the new design system and sidebar shell without changing their behavior. System preserves health, model doctor, backups, audit log, and usage; Approvals preserves the pending badge, review list, and actions; Settings preserves language and runtime settings. Loading, empty, and error states are restyled and the pages work in light and dark themes and at desktop and mobile widths.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme

**Status:** ready-for-agent

- [ ] System, Approvals, and Settings use the new shell and shared components; health, doctor, backups, audit log, usage, pending approval actions, language, and runtime setting flows keep working.
- [ ] New management/audit entries from the lifecycle and wiki-deletion tickets remain readable in the System audit/usage surface.
- [ ] All three pages are responsive, keyboard accessible, and styled consistently in both themes with loading, empty, and error states.
- [ ] Existing System/Approvals/Settings Playwright specs are updated to the new DOM selectors without reducing coverage, and new copy keeps English/French parity.
