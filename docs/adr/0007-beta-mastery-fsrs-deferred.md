# ADR-0007: Beta mastery with FSRS deferred

- Status: Accepted
- Date: 2026-12-05

## Context

The student needs a progress estimate per concept that reflects evidence,
expresses uncertainty, and decays when knowledge is not practiced. The first
assessment loop uses multiple-choice and numeric items with deterministic
grading. Spaced-repetition scheduling is desirable later but is not needed to
ship that loop.

## Decision

Model mastery as a Beta posterior per user and concept:

- Prior `Beta(2, 2)`.
- Item score `s` in `[0, 1]`, weighted by difficulty.
- Update `alpha += w * s`, `beta += w * (1 - s)`.
- Decay toward the prior with a 30-day half-life when a concept is not
  practiced.
- Confidence from the posterior variance.
- Bands: `weak` < 0.4, `developing` 0.4–0.7, `strong` > 0.7.
- Prerequisites are displayed but mastery is not propagated along edges in v1.

Every attempt stores answer, score, feedback, duration, item, and concept IDs,
so progress is evidence-based and recomputable.

FSRS scheduling is deferred behind a feature flag. The schema keeps the hooks
needed for cards and scheduling, but v1 has no scheduling UI, no daily plan, and
no reminders.

## Consequences

- Mastery has a clear probabilistic meaning and a visible confidence, rather
  than a single opaque percentage.
- The decay rule prevents stale knowledge from looking current.
- Deterministic grading for multiple-choice and numeric items makes the update
  reproducible and testable.
- Short-answer and code items can feed the same posterior once their grading is
  trusted.
- Adding FSRS later does not require reshaping attempts or concept mastery.
- Prerequisite propagation is explicitly out of scope; displaying edges is not
  the same as inferring mastery from them.

## Alternatives considered

- **Simple percentage of correct answers:** rejected; ignores uncertainty,
  difficulty, and time.
- **Elo-style rating:** rejected; harder to explain and less natural for a
  single learner.
- **Full FSRS in v1:** rejected; it adds scheduling UI and review burden before
  the quiz loop is proven.
