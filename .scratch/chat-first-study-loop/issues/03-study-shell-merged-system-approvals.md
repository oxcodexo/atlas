# 03: Study-app shell, merged System, and Approvals page

**What to build:** The study app becomes a library and operations surface. Login lands on Wiki, a prominent origin-aware **Open ATLAS** link opens the stable Study session, Dashboard and System merge into one System page, and the human review queue becomes **Approvals** under System with a pending-count badge.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] Login lands on Wiki.
- [x] A prominent **Open ATLAS** link opens the stable `/chat/atlas` Study session.
- [x] The Open ATLAS link follows the browser origin: loopback uses the local Control UI origin, while an HTTPS tailnet origin uses the pinned remote port.
- [x] The Open ATLAS link never embeds the gateway token, and the study app and Control UI keep separate logins.
- [x] Dashboard and System merge into one System page containing health, model doctor, backups, audit, usage, the loopback-only 9Router link, and the Open ATLAS quick link.
- [x] The merged System page no longer repeats the old static walking-skeleton copy.
- [x] **Approvals** lives at `/system/approvals` and keeps the tiered queue, evidence, full diff, decision actions, and audit trail.
- [x] The old review URL redirects to Approvals.
- [x] System shows a pending-approval count badge linked to Approvals; the count comes from the server rather than a capped page of items.
- [x] The old dashboard URL shows a "This lives in ATLAS chat" notice with a deep link instead of a dead end.
- [x] Legacy Quizzes and Progress links remain only until the final cleanup ticket verifies chat parity.
- [x] Browser coverage verifies the Wiki landing, loopback and Tailscale-style Open ATLAS origins, merged System content, pending badge, redirects, and the Approvals fallback.

## Comments

Implemented in `f07dba4` (`feat(shell): land on Wiki and merge approvals into System`) with review fixes in `c7ef5fc` (`fix(shell): land on Wiki from the old dashboard URL`).

Verification:

- `npm --prefix frontend run build` — locale parity (en/fr), `tsc --noEmit`, Vite production build.
- `make lint` — ruff check/format and frontend typecheck.
- `make typecheck` — mypy (57 source files) and frontend typecheck.
- `uv run pytest -q` — 454 passed, including a new contract test that proves `/api/review/pending-count` counts all pending items independently of a `limit=1` list page and drops after a decision.
- `cd frontend && npx playwright test` — 21 passed. New `system.spec.ts` covers the Wiki landing, nav removal of Dashboard/Review, loopback and Tailscale-style Open ATLAS origin rendering, merged System content and pending badge, `/review` → `/system/approvals`, and the `/` moved-to-chat notice. Existing specs now land on `/wiki` after login and reach Approvals by URL.

The origin logic lives in `frontend/src/controlUi.ts` so the topbar, System quick link, and moved-route notice share one implementation. The pending count is a SQL `count(*)` endpoint rather than a capped item list; the badge refreshes on the existing 15-second System polling cycle. The API stays at `/api/review/*` and existing `review.*` translation keys and testing IDs stay stable.

Code review fixes: an anonymous visit to `/` now lands on Wiki after sign-in instead of bouncing back to the notice; the speculative `/dashboard` alias was dropped; the three Open ATLAS anchors share one `OpenAtlasLink`; French approval vocabulary was aligned; and the Tailscale browser test now also covers the System quick link and hides the loopback-only 9Router link. Quizzes and Progress stay in the nav intentionally until ticket 10, which owns the final ADR-0015 nav cleanup.
