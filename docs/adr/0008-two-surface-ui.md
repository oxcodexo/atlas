# ADR-0008: Two-surface UI — study app plus OpenClaw Control UI

- Status: Accepted; amended 2026-12-06 by ADR-0010 (English default with a per-user French option) and 2026-12-15 by ADR-0015 (chat-first study loop; study app reduced to Sources, Wiki, System, Settings)
- Date: 2026-12-05

## Context

The product needs both structured domain work (ingestion, source viewing, wiki
review, quizzes, progress) and conversational tutoring with agent delegation.
OpenClaw already provides a capable chat surface, sessions, workspaces, and
delegation. Rebuilding chat in the study app would duplicate a fast-moving
component and create two sources of agent state. Building the domain UI as an
OpenClaw plugin would depend on experimental plugin APIs.

## Decision

Keep two surfaces with one boundary:

- **Study app** (React, served by the study service at `127.0.0.1:8000`) —
  primary surface for sources, source viewer, wiki, review, quizzes, progress,
  `/system`, and `/settings`. English by default with a per-user French option
  (ADR-0010), preserving source-language technical terms.
- **OpenClaw Control UI** (`127.0.0.1:18789`) — chat and delegation. ATLAS and
  the six tutors live here.

The study app deep-links to a course conversation in Control UI. Tutor answers
cite source, page, and bbox; the citation link opens the study app's source
viewer at that page with the bbox highlighted. The study service remains the
owner of domain state; OpenClaw owns agent sessions and delegation. No OpenClaw
plugin UI is built in v1, and chat is not reimplemented in React.

## Consequences

- Each surface does what it is best at; neither duplicates the other's state.
- Citation links are the contract between chat and study, so their URL format
  and resolution must be stable and tested.
- The study app can ship domain features without waiting on OpenClaw plugin
  APIs.
- The study app's language is a per-account preference; source content and
  citation evidence remain in their original language.
- The student uses two loopback URLs; the dashboard makes both discoverable.
- A future unified shell would be a new decision, not an assumption hidden in
  this one.

## Alternatives considered

- **Chat inside the study app:** rejected; duplicates sessions, streaming, tool
  approval, and agent state.
- **Domain UI as an OpenClaw plugin:** rejected; experimental APIs and a second
  frontend build.
- **Control UI only:** rejected; it is not designed for source review, quiz
  running, or mastery visualization.
