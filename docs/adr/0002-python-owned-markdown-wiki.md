# ADR-0002: Python-owned Markdown wiki as the source of truth

- Status: Accepted
- Date: 2026-12-05

## Context

The knowledge base must be readable and portable, survive the application, and
support citations, review, and agent writes without turning into an opaque
database blob. At the same time, retrieval needs relational indexes and fast
search. Letting agents write files directly would bypass scope checks, lint, and
review.

## Decision

The wiki is a directory of Markdown files with YAML frontmatter conforming to
`atlas/wiki/v1`. The study service owns every read and write. PostgreSQL holds a
rebuildable index of frontmatter, links, evidence, and search vectors; it is not
the authority for page content.

Layout is course-namespaced:

```text
wiki/
  index.md
  schema.md
  write-log.md
  ada/
    index.md
    concepts/
    sources/
    syntheses/
  euler/ ...
```

Every page records `schema`, `id`, `course`, `type`, `title`, `origin`,
`ai_generated`, `status`, `reviewed_by`, `reviewed_at`, `sources`, `concepts`,
and `tags`. `id` is the stable key; file paths may change.

Writes follow one path in the study service:

1. Validate frontmatter and scope.
2. Apply provenance and review rules.
3. Run `wiki_lint` (broken links, missing evidence, orphans, invalid
   frontmatter, stale drafts).
4. Write the page atomically.
5. Update root and course indexes, the write log, and the schema document.
6. Commit all changed files to Git with actor, page, and status.
7. Update the database index.

Agents use `wiki_apply` for drafts and `wiki_propose` for approved pages. They
never receive filesystem access to the wiki. A proposal creates a diff and a
review item; it does not overwrite an approved page.

## Consequences

- The wiki can be read, diffed, backed up, and migrated with ordinary Git tools.
- Git history is the audit trail for page content; the database audit log adds
  actor and action context.
- A rebuild command must be able to reconstruct the index from Markdown. Index
  drift is a bug, not a second source of truth.
- The study service is on the critical path for every write, including agent
  writes. That is the point: policy cannot be bypassed.
- Large pages and binary sources stay outside Git; sources are content-addressed
  files, and only extracted page text/evidence enters the wiki.

## Alternatives considered

- **Database-only wiki:** rejected for portability, reviewability, and lock-in.
- **Files written directly by agents:** rejected; it bypasses scope, lint, and
  review.
- **One file per course:** rejected; citations need stable page-level IDs and
  review needs small diffs.
