# 01: Install UI skills and Playwright CLI browser workflow

**What to build:** Install the lean UI skill set (`frontend-design`,
`web-design-guidelines`, `playwright-cli`) into the project's skill setup for
the opencode agent and update the skills lock file. Ignore Playwright CLI
artifact directories in repository ignore rules. Confirm the Playwright CLI can
drive the installed Chromium against the running Study app, sign in as the
student, capture a snapshot and screenshot, and inspect a page without errors.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] The three chosen skills are installed under project skill discovery, the
      lock file is updated, and no other skills are added or removed.
- [x] Playwright CLI artifact directories are ignored by version control.
- [x] Playwright CLI with Chromium opens the running Study app, signs in,
      captures a snapshot and screenshot, and reports no console/page errors.
- [x] No application source code is changed in this ticket.

## Comments

Implemented in e252d2d (`Install UI skills and Playwright CLI workflow`).

- Installed `frontend-design` (anthropics/skills), `web-design-guidelines`
  (vercel-labs/agent-skills), and `playwright-cli` (microsoft/playwright-cli)
  into `.agents/skills` with `npx skills add ... -p -a opencode -y`; only those
  three entries were added to `skills-lock.json`, and `npx skills list` shows
  all three alongside the existing project skills.
- Added `.playwright-cli/` and `.playwright/` to `.gitignore`; verified with
  `git check-ignore` for root and `frontend/` paths.
- Verified Playwright CLI 1.65.2 with Chromium against the live dev stack at
  `http://127.0.0.1:8000`: opened `/login`, signed in as `student`, landed on
  `/wiki`, captured a snapshot (`wiki-snapshot.yml`) and screenshot
  (`wiki.png`), and confirmed `console` reported `Total messages: 0 (Errors: 0,
  Warnings: 0)` on the signed-in page. The only console entry was the expected
  401 from the initial unauthenticated `/api/auth/session` check on `/login`.
  All Playwright CLI artifacts were removed before committing.
- No application source files changed; `git diff` is limited to `.gitignore`,
  `skills-lock.json`, and the three installed skill directories.
