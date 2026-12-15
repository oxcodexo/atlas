# 10: Final study-app cleanup and legacy-route notices

**What to build:** Once chat parity is verified, the study app shows only the four permanent destinations: Sources, Wiki, System, and Settings. The old Dashboard, Quizzes, Progress, and Search pages are removed, old URLs explain where the work moved or redirect to the surviving destination, and dead components, styles, translations, and tests are gone.

**Blocked by:** 02 (merged Wiki search), 03 (study-app shell, merged System, and Approvals page), 06 (prose and code quiz modes in ATLAS chat), 07 (progress mastery widget in ATLAS chat).

**Status:** ready-for-agent

- [ ] The study-app navigation shows exactly Sources, Wiki, System, and Settings.
- [ ] The Dashboard, Quizzes, Progress, and Search pages, components, styles, and translation keys are removed rather than left unused.
- [ ] Login lands on Wiki and the prominent Open ATLAS link remains available from the shell.
- [ ] `/`, `/quizzes/*`, and `/progress/*` show a clear "This lives in ATLAS chat" notice with a deep link to the stable Study session.
- [ ] `/search` redirects to Wiki while preserving the query and filters.
- [ ] `/review` redirects to Approvals.
- [ ] Existing quiz and attempt data remains stored and reachable through chat history tools; no read-only quiz or progress archive page is added.
- [ ] API endpoints still consumed by ATLAS chat remain available even though their study-app pages are gone.
- [ ] Settings, source viewing, citations, wiki workflows, audit, backups, and usage remain intact.
- [ ] Playwright coverage is updated for the four-item navigation, Wiki landing, moved-route notices, redirects, and the Open ATLAS link; obsolete quiz, progress, search, and dashboard specs are removed or rewritten.
- [ ] No dead links, orphaned routes, or unused page components remain.
