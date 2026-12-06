# 27: Replicate to EULER

**What to build:** The ADA pipeline is reused for a second course. EULER's Mathématiques Appliquées à l'IA gets its own sources, tutor prompt, MCP scope, quizzes, and starter golden set without schema changes, proving the architecture is genuinely multi-course.

**Blocked by:** 17 (ATLAS delegation and six-agent topology), 21 (Quiz/progress MCP and exam-critical review), 24 (Golden set evaluation harness).

**Status:** ready-for-agent

- [ ] EULER is configured with the display name `Mathématiques Appliquées à l'IA`, scope token, tutor prompt and tool policy, and model assignment.
- [ ] At least one EULER source is ingested, one cited source or concept page is approved, and one cited tutor answer works.
- [ ] One EULER quiz is generated, taken, scored, and reflected in mastery.
- [ ] EULER's token cannot read or write ADA's private data, and ADA's token cannot read or write EULER's.
- [ ] A starter EULER golden set exists.
- [ ] The replication checklist records every course-specific setting and confirms no schema change was needed.
