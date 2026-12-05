# 17: Mastery and progress dashboard

**What to build:** Quiz evidence becomes a per-concept mastery estimate with confidence and a weak/developing/strong band. The student sees a heatmap, weak concepts, recent attempts, and a suggested next step, with stale knowledge fading over time.

**Blocked by:** 16 (Quiz runner and deterministic grading).

**Status:** ready-for-agent

- [ ] Each concept starts at `Beta(2, 2)` and updates from weighted item scores.
- [ ] Mastery decays toward the prior with a 30-day half-life when a concept has not been practiced.
- [ ] Confidence comes from the posterior and bands are weak `< 0.4`, developing `0.4–0.7`, strong `> 0.7`.
- [ ] The dashboard shows a concept heatmap, weak concepts, recent attempts, and suggested next, filterable by course.
- [ ] Prerequisites are displayed but mastery is not propagated along edges.
- [ ] The progress API returns estimates, confidence, bands, and supporting attempts.
- [ ] Tests cover updates, decay, confidence, bands, and dashboard queries.
