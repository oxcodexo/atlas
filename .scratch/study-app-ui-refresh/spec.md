# Study-app UI fixes, full UI audit, and visual refresh

Status: ready-for-agent
Feature: study-app-ui-refresh
Date: 2026-12-26

## Problem Statement

The Study app works, but several UI problems make daily library work awkward
and the interface still feels dated:

- In the **Add sources** dialog, after files are dropped, the **Review files
  before import** area is wider than the dialog. The filename, title, document
  type, course, sensitivity, and remove controls cannot all be seen at once, so
  the student must scroll the table sideways to reach the metadata controls on
  the right.
- In **Imported documents**, the **Open**, **Edit metadata**, **Reingest**, and
  **Move to Trash** actions are text-and-icon buttons that consume most of a
  Source card's horizontal space, making the card header noisy and cramped,
  especially on smaller viewports. The Trash cards' Restore and Delete
  permanently actions have the same issue.
- On a **Wiki page**, wide Markdown content — especially tables in generated
  Wiki source pages — stretches the page beyond the viewport. The document
  grows horizontally (reproduced: about 2889px wide on a 1280px viewport because
  of a 2550px-wide table), text runs out of view, and the page shows
  horizontal scrolling instead of keeping the reading column inside the
  viewport.
- A broader pass shows rough edges in layout, spacing, accessibility, keyboard
  focus, responsive behavior, and visual hierarchy across the Study app. The
  current green-and-neutral look is serviceable but not distinctive; the
  student wants a bolder, more intentional visual identity while keeping the
  app local-first, theme-aware, fast, and consistent in English and French.

## Solution

Fix the three concrete usability problems, then run a full UI audit of the
Study app and refresh its visual identity in one coherent change set:

- The **Add sources** dialog becomes wide enough and its staged-file table
  compact enough that all columns and metadata controls are visible at once on
  desktop without horizontal scrolling. Long filenames truncate with a tooltip,
  the remove action becomes an icon-only button, and narrow screens switch to a
  compact stacked card per staged file so nothing requires horizontal scrolling.
- **Imported documents** Source card actions — **Open**, **Edit metadata**,
  **Reingest**, and **Move to Trash** — become icon-only buttons with lucide
  icons, accessible names, and hover/focus tooltips. Trash card actions
  (**Restore**, **Delete permanently**) follow the same pattern for consistency.
- On **Wiki pages**, the reading column and cards stay within the viewport.
  Regular text, long words, and URLs wrap inside the card; wide Markdown tables
  and code blocks scroll horizontally inside their own bounded container in the
  card, never at the page level.
- The full Study app — Login, shell/navigation, Wiki home and search, Wiki page,
  Sources, Source viewer, Add sources, metadata and purge dialogs, System,
  Approvals, Settings, moved notices, and shared loading/empty/error states — is
  audited using installed UI skills and fixed in the same pass for layout,
  accessibility, keyboard/focus, responsive, and theme issues.
- The Study app adopts a bold new visual identity guided by `frontend-design`:
  a new accent palette and stronger typographic hierarchy using the system font
  stack only (no bundled webfonts and no CDN), refined surfaces, spacing, and
  elevation in both light and dark themes. The existing CSS-variable token
  architecture, local Radix-based primitives, sidebar shell, routes, four
  navigation destinations, behaviors, translated labels, and stable test IDs
  remain intact.

## User Stories

**Add sources staged review**

1. As the student, I want every staged-file column (file, title, document type,
   course, sensitivity, remove) visible at once in the Add sources dialog on
   desktop, so that I never scroll sideways to edit metadata before importing.
2. As the student, I want long filenames truncated with a tooltip showing the
   full name, so that one long filename does not push other columns off screen.
3. As the student, I want the title input to take the flexible space and the
   selects and remove button to stay compact, so that all metadata controls fit
   in one row.
4. As the student, I want the per-file remove action as an icon-only button with
   an accessible label and tooltip, so that it takes minimal width while
   remaining clear.
5. As the student, I want staged files to render as compact stacked cards on
   narrow screens, so that every field is still reachable without horizontal
   scrolling on mobile.
6. As the student, I want existing batch import defaults, per-file overrides,
   duplicate decisions, progress, and retry flows preserved, so that the layout
   change does not alter batch behavior.

**Icon-only source and trash actions**

7. As the student, I want Open, Edit metadata, Reingest, and Move to Trash on
   Imported documents cards to be icon-only buttons, so that cards are compact
   and metadata stays readable.
8. As the student, I want each icon-only action to show a tooltip on hover and
   keyboard focus, so that I can learn what an icon does without guessing.
9. As the student, I want each icon-only action to have an accessible name from
   the existing translated labels, so that screen-reader and voice users can
   operate them in English and French.
10. As the student, I want destructive Move to Trash styling and busy/disabled
    states preserved, so that dangerous or in-flight actions remain clear.
11. As the student, I want Restore and Delete permanently on Trash cards to use
    the same icon-only tooltip pattern, so that the library actions feel
    consistent everywhere.

**Wiki page layout and overflow**

12. As the student, I want Wiki pages to never widen the document beyond the
    viewport, so that the page never shows horizontal scrolling and all text
    stays in view.
13. As the student, I want long words, URLs, and unbroken code spans to wrap
    inside the reading card, so that ordinary text never overflows.
14. As the student, I want wide Markdown tables to scroll horizontally inside
    their own bounded container in the card, so that dense generated source
    tables stay readable without stretching the page.
15. As the student, I want fenced code blocks to scroll horizontally inside
    their own block, so that code stays formatted without widening the page.
16. As the student, I want the page header, notices, evidence, history, and lint
    cards to stay within the viewport width, so that no section causes page
    overflow.

**Full Study app UI audit**

17. As the student, I want the UI audit to cover Login and the entire application
    shell, so that the refreshed experience starts consistently from sign-in.
18. As the student, I want Wiki home, search, and page views audited, so that
    browsing, drafting, editing, review, evidence, and history states are
    coherent and accessible.
19. As the student, I want Sources, Source viewer, Add sources, Edit metadata,
    and Trash/purge dialogs audited, so that all library workflows are included.
20. As the student, I want System, Approvals, Settings, and moved notices
    audited, so that operations pages match the refreshed visual language.
21. As the student, I want actionable layout, accessibility, keyboard, focus,
    contrast, responsive, and i18n issues found by the audit fixed in the same
    change set, so that I do not need a follow-up pass for known rough edges.
22. As the student, I want both light and dark themes checked and polished, so
    that the new visual identity is readable and intentional in either theme.
23. As the student, I want English and French UI states checked, so that longer
    French labels do not break layouts and locale parity remains complete.
24. As the student, I want desktop, tablet, and mobile viewports checked, so
    that dialogs, tables, cards, toolbars, and navigation remain usable at any
    width.

**Bold visual refresh**

25. As the student, I want a bold new visual identity with a new accent palette
    and stronger typography hierarchy, so that the Study app feels intentional
    and distinctive rather than generic.
26. As the student, I want the refresh to keep the CSS-variable token
    architecture and semantic token names, so that Tailwind utilities, local
    primitives, and the light/dark theme contract continue to work.
27. As the student, I want the system font stack used everywhere with no
    bundled webfont files and no external font/CDN requests, so that the app
    stays fully local-first and fast.
28. As the student, I want shared primitives and tokens extended instead of
    page-specific CSS, so that the design system stays coherent and
    maintainable per ADR-0017.
29. As the student, I want the sidebar shell, four destinations, compact top bar,
    theme control, account menu, and Open ATLAS link preserved, so that the
    two-surface navigation contract stays intact.
30. As the student, I want existing routes, login landing on Wiki, dialogs,
    source and wiki workflows, and translated labels preserved, so that the
    refresh does not regress daily tasks.
31. As the student, I want existing stable test IDs kept and new ones added
    where needed, so that browser automation stays reliable.
32. As the student, I want readable contrast and visible keyboard focus in both
    themes, so that the refreshed UI remains usable without a mouse.

**Tooling, docs, and verification**

33. As the student, I want the lean UI skill set (`frontend-design`,
    `web-design-guidelines`, `playwright-cli`) installed in the project skills
    setup and used for the audit and implementation, so that future UI work
    follows current guidance.
34. As the student, I want the agent to see and inspect the running app in a real
    browser through Playwright CLI with the installed Chromium, so that layout
    and visual acceptance are verified rather than assumed.
35. As the student, I want regression browser tests added for the three
    requested fixes and for the refreshed layout invariants, so that horizontal
    overflow and missing accessible names do not return.
36. As the student, I want the frontend locale check, TypeScript check, and Vite
    production build to pass, so that the change is shippable.
37. As the student, I want ADR-0017 amended with the refreshed visual direction,
    so that the design-system decision record stays accurate.
38. As the student, I want no backend API, database schema, MCP, or gateway
    behavior changed, so that the work stays a frontend-only UI improvement.

## Implementation Decisions

- **Skills and browser tooling:** Install `frontend-design` (anthropics/skills),
  `web-design-guidelines` (vercel-labs/agent-skills), and `playwright-cli`
  (microsoft/playwright-cli) into the project skill directory via the skills
  CLI with the opencode agent target, updating the skills lock file. Use the
  skills as guidance for the audit and implementation. Use the already-installed
  Playwright Chromium through the Playwright CLI against the running Study app
  on `127.0.0.1:8000` with the local `student` account credentials; rebuild the
  frontend bundle to update the served app. Ignore Playwright CLI artifact
  directories in the repository ignore rules. Do not add browser MCP
  configuration.
- **Add sources dialog staged table:** Widen the dialog on desktop and compact
  the staged-file table so all six columns fit without horizontal scrolling at
  desktop widths: remove fixed minimum widths, let the title input flex, keep
  selects compact, truncate filenames with a title/tooltip showing the full
  name, make remove icon-only with an accessible label and tooltip, and tighten
  cell padding. Below the desktop breakpoint, render each staged file as a
  compact stacked card with the same fields instead of a horizontal-scrolling
  table. Preserve existing batch API usage, staged row test IDs, defaults, and
  per-file override semantics.
- **Icon-only source and trash actions:** Replace the labeled Open, Edit
  metadata, Reingest, and Move to Trash buttons on active Source cards with
  icon-only buttons (lucide icons, including an Eye-style Open action) using the
  existing shared tooltip primitive on hover and focus. Accessible names come
  from the existing translated labels; existing test IDs are preserved; busy and
  disabled behavior, progress display, and destructive styling stay unchanged.
  Apply the same icon-only plus tooltip pattern to Restore and Delete
  permanently on Trash cards.
- **Wiki page overflow containment:** Constrain the page grid tracks and cards
  so children cannot force the section wider than the main column (zero minimum
  width tracks/cards, overflow containment where appropriate). Markdown prose
  wraps long words and URLs; wide Markdown tables are wrapped in their own
  horizontally scrollable bounded container inside the card; fenced code blocks
  keep internal horizontal scrolling. No content is clipped or hidden; only
  wide tables/code scroll inside their own container, and the document itself
  never gets a horizontal scrollbar.
- **Full UI audit and fixes:** Run the UI/accessibility audit skills across all
  Study app pages and shared components in light and dark themes, English and
  French, and desktop/mobile viewports. Fix all actionable findings in the same
  change set, prioritizing viewport overflow, clipped content, keyboard/focus
  problems, missing labels/ARIA, contrast failures, inconsistent icon actions,
  spacing/hierarchy issues, and responsive breakage. Preserve workflows,
  translated copy, routes, and stable test IDs.
- **Visual identity refresh:** Follow the `frontend-design` skill for a bold new
  visual direction with a new accent palette and stronger type hierarchy,
  evolving the Study app's current look rather than merely tweaking colors.
  Keep the CSS-variable token architecture and semantic token names so all
  Tailwind utilities and local primitives continue to work, and support both
  light and dark themes with accessible contrast and visible focus states. Use
  the system font stack only: no bundled webfont files, no external font
  services, and no CDN requests. Extend tokens and shared primitives rather than
  adding page-specific CSS.
- **Shell and behavior preservation:** Keep the sidebar shell, four navigation
  destinations (Sources, Wiki, System, Settings), mobile drawer, compact top bar,
  Open ATLAS origin behavior, theme persistence and pre-paint theme contract,
  account menu, login landing on Wiki, all existing routes/redirects, and all
  source/wiki/review/settings workflows. Keep en/fr locale parity and reuse or
  extend existing translation keys as needed.
- **Docs:** Amend ADR-0017 with an amended note describing the refreshed visual
  direction, palette/type decisions, and preserved design-system constraints. Do
  not create a new ADR; leave the glossary unchanged because no new domain terms
  are introduced.
- **No backend changes:** No API contracts, database schema, migrations, MCP
  tools, gateway policy, or Python services change. The work is frontend-only
  plus project skills, ignore rules, ADR documentation, and e2e tests.

## Testing Decisions

A good test asserts externally observable behavior at the highest useful seam.
Do not lock down private helpers, CSS implementation details, or exact pixel
values; browser tests use stable test IDs where copy is language-sensitive.

- **Playwright browser E2E seam (existing, primary):** Extend the existing
  Playwright suite against the built SPA and disposable e2e server. Add
  regression assertions that:
  - at a desktop viewport, the Add sources dialog with staged files has no
    horizontal overflow and all staged table columns/controls are visible, and
    the remove action exposes its accessible name;
  - at a mobile viewport, staged files render the stacked card layout without
    horizontal overflow and metadata controls remain usable;
  - active Source card actions are icon-only buttons with accessible names and
    tooltips (Open, Edit metadata, Reingest, Move to Trash) while existing test
    IDs and workflows still work, and Trash card Restore/Delete permanently
    actions expose the same accessible icon-only pattern;
  - a Wiki page containing a wide Markdown table has no page-level horizontal
    overflow (`scrollWidth <= clientWidth`) while the table sits in its own
    bounded scroll container, and long text wraps in the card;
  - existing shell/theme/language, login, Sources, Source viewer, batch import,
    metadata editing, Trash, Wiki, review, System, and Settings flows stay
    green. Extend existing specs where the assertions belong; add a focused
    cross-cutting e2e spec in the same harness only if needed. No new frontend
    unit-test framework and no screenshot-baseline tests.
- **Build and static gate (existing):** The frontend build command must pass the
  locale parity check, TypeScript check, and Vite production build. No backend
  test suites need changes because no backend code changes.
- **Browser visual verification (Playwright CLI):** Inspect the running app with
  Playwright CLI and Chromium across all Study app pages in light/dark themes,
  English/French, and desktop/mobile viewports; capture before/after screenshots
  and check for console errors, horizontal overflow, clipped text, and focus
  visibility. Screenshots are verification evidence and are not committed as
  baselines.

## Out of Scope

- Backend API, database schema, migrations, ingestion, wiki repository format,
  MCP tools, gateway/scope-guard policy, or Python service changes.
- Redesigning the OpenClaw Control UI or changing the two-surface split,
  separate logins, chat-first study loop, or Open ATLAS origin logic.
- Adding new themes beyond light/dark, adding bundled webfonts, or fetching
  fonts/assets from a CDN.
- Adding new UI features beyond fixing the reported issues, audit findings, and
  visual refresh; source/wiki domain behavior and copy semantics stay the same
  except for fixing UI label/accessibility gaps.
- Adding a component-test framework, screenshot-baseline tests, or browser MCP
  configuration.
- Committing the changes unless explicitly requested.

## Further Notes

- **Amends ADR-0017:** The refresh keeps ADR-0017's Tailwind v4,
  CSS-variable-token, local Radix-primitive, lucide-icon, sidebar-shell, and
  light/dark theme architecture, but intentionally introduces a bolder visual
  identity and new palette/type treatment; record this as an amended note on
  ADR-0017 rather than a new ADR.
- **Reproduction detail:** On the running app at 1280px viewport, a generated
  Wiki source page with wide Markdown tables produced document scrollWidth
  ~2889px vs clientWidth 1280px, with the widest table ~2550px, confirming the
  overflow comes from unconstrained wide table content in the markdown grid
  item rather than from shell chrome.
- **Skill and tooling risk:** Installing project skills modifies the project
  skills directory and lock file; keep the install restricted to the three
  chosen skills. Playwright CLI artifacts must stay out of version control.
- **UI risk:** The bold refresh touches shared tokens and primitives and can
  regress every page at once. Keep existing test IDs, accessible names,
  workflows, locale parity, and dark/light contrast intact; verify every page
  visually in both themes and at desktop/mobile widths before finishing.
- **Triage:** Ready for agent breakdown into implementation tickets or direct
  single-spec implementation, to be decided by the user after this spec.
