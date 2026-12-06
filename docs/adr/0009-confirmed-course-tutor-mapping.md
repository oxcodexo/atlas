# ADR-0009: Confirmed course and tutor mapping

- Status: Accepted; amended 2026-12-06 by ADR-0010 (localized display titles)
- Date: 2026-12-05

## Context

The six courses, their stable codes, display titles, and tutor personas are
referenced by scopes, wiki namespaces, citations, prompts, quiz ownership, and
progress views. If a display title were used as the key, renaming a course would
rename stored data and break citations. The student has confirmed the mapping.

## Decision

Use the course code as the stable identifier everywhere:

| Code | French title | English title | Tutor |
|---|---|---|---|
| `ada` | Programmation Python & Structures de Données | Python Programming & Data Structures | ADA |
| `euler` | Mathématiques Appliquées à l'IA | Applied Mathematics for AI | EULER |
| `turing` | Fondements de l'IA et du Machine Learning | Foundations of AI and Machine Learning | TURING |
| `codd` | Bases de Données SQL & NoSQL | SQL & NoSQL Databases | CODD |
| `shannon` | Compétence Numérique & Culture IA | Digital Literacy & AI Culture | SHANNON |
| `berners` | Développement Web & API REST Hybride | Web Development & Hybrid REST APIs | BERNERS |

ATLAS is the Study Manager across all courses, not a seventh tutor. The tutor
name is the agent persona; the course code is the data key.

The mapping is fixed for v1. Display titles are localized presentation only and
may be corrected in the UI and documentation without a migration, because they
are not keys. Adding a course is a schema-and-configuration decision, not a
rename.

## Consequences

- Scopes (`/mcp/ada`), wiki namespaces (`wiki/ada/`), citations, and quiz
  ownership all use the code.
- Prompts and UI show the title for the active language while stored data stays
  stable.
- A title change is a presentation change only.
- The confirmed mapping is recorded once, and `GLOSSARY.md` mirrors it; tests
  and seed data can rely on it.

## Alternatives considered

- **Display title as the key:** rejected; accents, spaces, and wording changes
  would leak into URLs and storage.
- **Tutor name as the key:** rejected; it couples persona naming to data and
  makes a persona change a migration.
- **Numeric course IDs only:** rejected; codes are readable in URLs, logs, and
  citations while still stable.
