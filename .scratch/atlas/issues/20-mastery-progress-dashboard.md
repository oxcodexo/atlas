# 20: Mastery and progress dashboard

**What to build:** Quiz evidence becomes a per-concept mastery estimate with confidence and a weak/developing/strong band. The student sees a heatmap, weak concepts, recent attempts, and a suggested next step, with stale knowledge fading over time.

**Blocked by:** 19 (Quiz runner and deterministic grading).

**Status:** done

- [x] Each concept starts at `Beta(2, 2)` and updates from weighted item scores.
- [x] Mastery decays toward the prior with a 30-day half-life when a concept has not been practiced.
- [x] Confidence comes from the posterior and bands are weak `< 0.4`, developing `0.4–0.7`, strong `> 0.7`.
- [x] The dashboard shows a concept heatmap, weak concepts, recent attempts, and suggested next, filterable by course.
- [x] Prerequisites are displayed but mastery is not propagated along edges.
- [x] The progress API returns estimates, confidence, bands, and supporting attempts.
- [x] Tests cover updates, decay, confidence, bands, and dashboard queries.

## Comments

Implemented in `d1260f3` with code-review fixes in `c7c0357`.

Verification:
- `uv run pytest -q` — 309 passed against the real PostgreSQL testcontainer.
- `npm --prefix frontend run typecheck` and `npm --prefix frontend run build` — pass; locale catalogs match (791 keys).
- `npm --prefix frontend run e2e` — 11 Playwright tests pass, including the progress heatmap, course filter, prerequisites, and supporting-attempt detail.
- `uv run ruff check src tests migrations`, `uv run ruff format --check src tests migrations`, and `uv run mypy src/atlas` — pass.

Review fixes: localized `progress.concept_not_found`, documented the progress endpoints and removed the completed mastery note from the README, extracted a shared mastery badge, removed the redundant `concept_edges.concept_id`, rejected self-referential and non-concept prerequisites, and typed the mastery evidence passed from quiz grading.
