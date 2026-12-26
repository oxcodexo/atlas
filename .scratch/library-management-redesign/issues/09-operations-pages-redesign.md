# 09: Operations pages redesign

**What to build:** Migrate System, Approvals, and Settings onto the new design system and sidebar shell without changing their behavior. System preserves health, model doctor, backups, audit log, and usage; Approvals preserves the pending badge, review list, and actions; Settings preserves language and runtime settings. Loading, empty, and error states are restyled and the pages work in light and dark themes and at desktop and mobile widths.

**Blocked by:** 01 — Design-system foundation, sidebar shell, and theme

**Status:** done

- [x] System, Approvals, and Settings use the new shell and shared components; health, doctor, backups, audit log, usage, pending approval actions, language, and runtime setting flows keep working.
- [x] New management/audit entries from the lifecycle and wiki-deletion tickets remain readable in the System audit/usage surface.
- [x] All three pages are responsive, keyboard accessible, and styled consistently in both themes with loading, empty, and error states.
- [x] Existing System/Approvals/Settings Playwright specs are updated to the new DOM selectors without reducing coverage, and new copy keeps English/French parity.

## Comments

- Implemented in `7a3fd0b` (`Redesign System, Approvals, and Settings pages`) with code-review follow-ups in `14fb1c2` (`Address operations pages redesign review findings`).
- System renders structured audit details for source metadata updates (before → after values), Trash/Restore version statuses and requeue counts, permanent-delete version/page/chunk/embedding/stored-file counts plus the deleted wiki page path/commit, and wiki page deletion path/course/type/previous status/commit/aliases/incoming links/withdrawn reviews. Audit action/field labels and structured details resolve through locale keys with raw-code fallback, and backup/audit/usage cards each have independent loading, empty, and error states.
- Settings preserves language selection and ingestion save/persist/reset validation while using Radix `Switch` controls for the boolean runtime settings; `runtime-settings.spec.ts` exercises the switches through `aria-checked` and click activation without reducing persisted save/reset coverage. Shared notice, typography, and link styles live in `components/ui/notice.tsx` and `lib/styles.ts`.
- Verification:
  - `npm --prefix frontend run build` — locale parity (856 keys), `tsc --noEmit`, and Vite production build pass
  - `npx tsc --noEmit --noUnusedLocals --noUnusedParameters` (in `frontend/`) — pass
  - `npm --prefix frontend run e2e` — 40 passed, including new System audit-detail, empty-state, and per-card error-state coverage plus extended wiki-deletion audit assertions
