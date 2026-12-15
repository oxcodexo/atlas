# 09: Batch duplicate-hash resolution

**What to build:** When a file in a batch has the same content hash as an existing source, the student decides per file whether to skip it or add it as a new version. One duplicate decision never blocks or changes the rest of the batch.

**Blocked by:** 08 (Sources batch import).

**Status:** ready-for-agent

- [ ] Batch upload detects content-hash duplicates per file and shows the existing source's title, course, and version.
- [ ] Each duplicate file offers exactly two choices: **Skip** and **Add as new version**.
- [ ] Skip leaves the existing source untouched and lets the rest of the batch continue.
- [ ] Add as new version links the new file to the existing document, increments the version, and supersedes the prior version only after the new source is ready.
- [ ] Duplicate choices are per file and persist across retry or reload; there is no batch-wide duplicate decision.
- [ ] A duplicate decision does not bypass course, kind, title, or sensitivity validation.
- [ ] The existing single-file duplicate behavior remains unchanged outside batch import.
- [ ] API, worker, and browser coverage verify duplicate detection, both choices, the version chain, per-file persistence, and isolation from the rest of the batch.
