# 03: Study-app shell, merged System, and Approvals page

**What to build:** The study app becomes a library and operations surface. Login lands on Wiki, a prominent origin-aware **Open ATLAS** link opens the stable Study session, Dashboard and System merge into one System page, and the human review queue becomes **Approvals** under System with a pending-count badge.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

- [ ] Login lands on Wiki.
- [ ] A prominent **Open ATLAS** link opens the stable `/chat/atlas` Study session.
- [ ] The Open ATLAS link follows the browser origin: loopback uses the local Control UI origin, while an HTTPS tailnet origin uses the pinned remote port.
- [ ] The Open ATLAS link never embeds the gateway token, and the study app and Control UI keep separate logins.
- [ ] Dashboard and System merge into one System page containing health, model doctor, backups, audit, usage, the loopback-only 9Router link, and the Open ATLAS quick link.
- [ ] The merged System page no longer repeats the old static walking-skeleton copy.
- [ ] **Approvals** lives at `/system/approvals` and keeps the tiered queue, evidence, full diff, decision actions, and audit trail.
- [ ] The old review URL redirects to Approvals.
- [ ] System shows a pending-approval count badge linked to Approvals; the count comes from the server rather than a capped page of items.
- [ ] The old dashboard URL shows a "This lives in ATLAS chat" notice with a deep link instead of a dead end.
- [ ] Legacy Quizzes and Progress links remain only until the final cleanup ticket verifies chat parity.
- [ ] Browser coverage verifies the Wiki landing, loopback and Tailscale-style Open ATLAS origins, merged System content, pending badge, redirects, and the Approvals fallback.
