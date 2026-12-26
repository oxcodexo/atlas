# ADR-0017: Tailwind v4 design system, sidebar shell, and theme strategy

- Status: Accepted; amended 2026-12-26 (legacy hand-written stylesheet removed after all study-app pages migrated; bold visual identity refresh)
- Date: 2026-12-19
- Relation: Builds on ADR-0008 (two-surface UI) and ADR-0015 (chat-first study loop); keeps the four study-app destinations, Wiki landing, separate logins, and Open ATLAS origin logic unchanged

## Context

The study app is the library and operations surface, but its hand-written CSS,
single light palette, and horizontal navigation bar resist the organized,
responsive, dark-mode-capable interface the redesign needs. New pages also need
one shared component vocabulary with accessible dialogs, menus, tabs, selects,
switches, and state treatments instead of one-off markup and styles. Styling
must remain local-first: no CSS or component runtime is fetched from a CDN.

## Decision

### Frontend stack and components

- Use **Tailwind CSS v4** through `@tailwindcss/vite` and import it from the
  single application stylesheet. Tokens are CSS variables exposed to Tailwind
  with `@theme inline`.
- Use **shadcn/ui-style local components** committed under
  `frontend/src/components/ui/` and built on Radix primitives for dialog, alert
  dialog, tabs, dropdown menu, tooltip, switch, and select, plus a Radix
  Dialog-based sheet for the mobile drawer. Icons come from **lucide-react**.
  Utility composition uses `clsx` and `tailwind-merge`.
- Shared primitives cover buttons, cards, badges, inputs/labels, dialogs,
  sheets, dropdowns, tabs, switches, selects, tooltips, and loading/error/empty
  states so later page tickets compose the same vocabulary.
- Keep the existing React, Vite, React Router, and react-i18next stack. Do not
  add a backend framework or change the API stack.
- The legacy hand-written page stylesheet was removed once every page
  migrated. Pages and shared states (including the loading screen and source
  viewer controls) compose Tailwind utilities and the local primitives only.

### Design tokens

- Light and dark themes are defined with CSS variable tokens on `:root` and
  `.dark`: background/foreground, card/popover, primary/secondary, muted,
  accent, destructive, warning/success, border/input/ring, and sidebar
  surfaces. The 2026-12-26 refresh moves the identity from ATLAS green to a
  bold blueprint-library palette: electric ultramarine primary
  (`#2f3ac2` light, `#98a2ff` dark), saffron highlighter accents, cool paper
  light surfaces (`#f1f3f9`) and deep ink-indigo dark surfaces (`#0c0f1f`),
  crisp indigo-tinted borders, sharper `0.5rem` base radius, and compact
  layered elevation. The sidebar is a deep ink spine in both themes
  (`#141936` light, `#090b18` dark) with high-contrast text and active
  navigation tokens. Success remains a distinct semantic green, separate from
  the ultramarine primary.
- Typography uses a system-only stack (`ui-sans-serif`, `system-ui`, platform
  UI faces, `Segoe UI`, `Roboto`, `Helvetica Neue`, `Arial`, `Noto Sans`,
  sans-serif) declared once as `--font-system` and mapped to Tailwind's
  `--font-sans`; no bundled webfonts, `@font-face` rules, or CDN requests are
  allowed. Hierarchy is carried by weight, tight negative tracking on headings,
  balanced wrapping, and larger, bolder card/dialog/section titles rather than
  by extra font families.
- Both themes keep readable token contrast (normal text at least 4.5:1,
  focus rings clearly visible against background, card, and sidebar surfaces),
  and shared base rules add visible `:focus-visible` outlines, highlighter
  selection color, and `prefers-reduced-motion` handling.
- Semantic tokens drive every component and page; no legacy page classes or
  variables remain. Shared primitives under `frontend/src/components/ui/` and
  shared feedback components (`notice`, `state`, `LoadingScreen`) plus
  `lib/styles.ts` carry the refreshed button, card, badge, form, dialog,
  sheet, menu, tab, tooltip, notice, and loading/empty/error treatments through
  tokens and utilities; the refresh adds no page-specific CSS.

### Shell and navigation

- The study app uses a left sidebar for exactly **Sources**, **Wiki**,
  **System**, and **Settings**, with an ATLAS brand mark and a compact footer.
- On narrow viewports the sidebar is hidden and a menu button opens an
  accessible Radix Dialog sheet drawer. The drawer traps focus, closes on
  Escape or navigation, and returns focus to its trigger.
- A compact top bar shows the current page context, the theme menu, the
  account menu (username and sign out), and a prominent **Open ATLAS** link.
  The link continues to derive the Control UI origin from `window.location`
  through `studySessionUrl`; it never embeds a gateway token.

### Theme strategy

- The first-visit default is **System**, following
  `prefers-color-scheme: dark`.
- A **Light / Dark / System** menu persists the choice per browser in
  `localStorage` under `atlas-theme`. The choice drives a root `.dark` class
  and `color-scheme`; the provider also listens to operating-system scheme
  changes and cross-tab storage changes.
- A small inline script in `index.html` reads the stored preference and system
  media query before the application bundle loads, applying the root class and
  `color-scheme` before first paint to avoid a theme flash.
- Both themes use visible `:focus-visible` outlines/rings and token colors
  chosen for readable contrast.

## Consequences

- New pages share one accessible, theme-aware component vocabulary and can be
  built without hand-written page CSS.
- Browser tests can exercise the shell and theme through stable `data-testid`
  hooks while existing login, Wiki landing, moved-route, and Open ATLAS
  behavior stays intact.
- The inline pre-paint theme script and the React theme provider must agree on
  the storage key, mode names, and root attributes; changes to one require
  updating the other.
- Radix primitives and lucide icons increase the frontend bundle, which is
  acceptable for a local-only SPA but worth revisiting if startup becomes slow.
- The legacy stylesheet and its `@layer components` wrapper were removed in
  the final redesign ticket. The single application stylesheet now contains
  only Tailwind, theme tokens, base focus/theme rules, and the pre-paint theme
  contract; new UI extends tokens and shared primitives rather than adding
  page-specific CSS.

## Alternatives considered

- **Keep hand-written CSS and add dark variables:** rejected; it perpetuates
  one-off classes and provides no accessible primitive vocabulary.
- **Use a full component library such as MUI or Chakra:** rejected; it brings a
  heavier runtime and styling model that diverges from the existing React/Vite
  app and shadcn-style local ownership.
- **Classic Tailwind config with PostCSS:** rejected; Tailwind v4's Vite plugin
  and CSS-first token configuration remove extra configuration files and keep
  theme tokens in one stylesheet.
- **Theme-only via `prefers-color-scheme`:** rejected; the student needs an
  explicit persisted Light/Dark/System choice.
- **Apply the theme in a React effect:** rejected; it flashes the wrong theme
  on reload, so the pre-paint inline script is required.
