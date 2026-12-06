# ADR-0010: Language policy for UI, generated content, and agents

- Status: Accepted
- Date: 2026-12-06

## Context

Course material mixes French prose with English technical terms, and the student
reads the interface in English by default while wanting French available per
account. The earlier French-first assumption in ADR-0008 no longer holds. At the
same time, citations must preserve the exact source wording, so machine
translating source text or quotes would make evidence untrustworthy.

The study app, generated wiki and quiz content, agent replies, and backend
diagnostics each need an explicit language rule. The OpenClaw Control UI is a
separate surface and is not reimplemented by the study app.

## Decision

Use a per-user language setting and language-specific rules per surface:

- **UI language.** The study app starts in English. Each account stores
  `users.language` (`en` default, `fr` optional) and switches it from
  `/settings`. The active language controls chrome, navigation, dates, file
  sizes, course display titles, status and stage labels, provenance badges, API
  errors, health details, and doctor summaries.
- **Source fidelity.** Source text, Markdown, quotes, filenames, user-entered
  source titles, and citation snippets are never machine-translated. French
  quotes stay French in the English UI, and English technical terms stay English
  in the French UI.
- **Generated content.** Concept pages, syntheses, quiz items, and rubric
  feedback are written in the request language when one is discernible,
  otherwise in the user's UI language. Quoted evidence and technical terms keep
  their original language.
- **Agents.** ATLAS and every tutor mirror the language of the latest user
  message on each reply. When the request is linguistically ambiguous, the agent
  reads the account UI language through the `user_profile` MCP tool. Agents never
  translate quoted evidence.
- **Diagnostics.** User-facing backend text is a stable code plus parameters and
  an English fallback message. The frontend translates the code from its catalogs
  and falls back to the message. Job stages are stored as stable codes; raw
  exception text such as `job.last_error` remains technical and is disclosed
  separately.
- **Course titles.** The English UI uses the English presentation titles; the
  French UI uses the official French titles. The course code remains the stable
  key for scopes, namespaces, and citations.
- **Scope.** The OpenClaw Control UI remains its own surface and is not localized
  or reimplemented as part of this policy.

English course presentation titles:

| Code | English title |
|---|---|
| `ada` | Python Programming & Data Structures |
| `euler` | Applied Mathematics for AI |
| `turing` | Foundations of AI and Machine Learning |
| `codd` | SQL & NoSQL Databases |
| `shannon` | Digital Literacy & AI Culture |
| `berners` | Web Development & Hybrid REST APIs |

## Consequences

- The study app ships English and French JSON catalogs. A key-parity check fails
  the build when the catalogs diverge, and missing codes fall back to English.
- UI copy, dates, and course titles are language-dependent; stored source content
  and citations are not, so citation links remain stable across a language
  switch.
- Backend diagnostics become codes plus parameters. The frontend owns
  presentation, and raw technical errors remain available for debugging.
- The `user_profile` MCP tool gives agents a fallback without coupling them to the
  study app's React state.
- The OpenClaw Control UI may still show its own language setting; that is
  outside this decision.

## Alternatives considered

- **Keep the UI French-first:** rejected; the student reads English by default
  and asked for a per-user choice.
- **Detect the browser language:** rejected; the choice must follow the account
  across devices and sessions, not the browser.
- **Translate source text and quotes:** rejected; citations must preserve exact
  evidence, and automatic translation would introduce errors.
- **Return fully localized backend messages:** rejected; stable codes plus
  parameters keep the API language-neutral and let the frontend own translation.
- **Localize the OpenClaw Control UI:** rejected for v1; it is a separate surface
  with its own configuration, and the study app is the scope of this decision.
