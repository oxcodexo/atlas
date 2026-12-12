import type { TFunction } from "i18next";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";

import {
  getProgress,
  type ConceptEstimateWithPrerequisites,
  type MasteryBand,
  type ProgressOverview,
  type SourceCourse,
  type SuggestedConcept,
} from "../api";
import { translateApiError } from "../errors";
import {
  formatDate,
  formatDuration,
  formatNumber,
  formatPercent,
} from "../format";
import {
  MASTERY_BAND_CLASS,
  masteryBandLabel,
  suggestedReasonLabel,
} from "../progress";
import { COURSE_CODES, courseDescription } from "../sources";

type Filter<T extends string> = T | "all";

function bandBadge(t: TFunction, band: MasteryBand) {
  return (
    <span className={`badge ${MASTERY_BAND_CLASS[band]}`}>
      {masteryBandLabel(t, band)}
    </span>
  );
}

function SuggestedPanel({ suggested }: { suggested: SuggestedConcept | null }) {
  const { t, i18n } = useTranslation();
  if (suggested === null) {
    return (
      <article className="panel note" data-testid="progress-suggested">
        <h2>{t("progress.suggested.title")}</h2>
        <p className="muted">{t("progress.suggested.empty")}</p>
      </article>
    );
  }
  return (
    <article className="panel note" data-testid="progress-suggested">
      <p className="eyebrow">{t("progress.suggested.title")}</p>
      <div className="progress-suggested">
        <div>
          <h2>
            <Link
              to={`/progress/concepts/${encodeURIComponent(
                suggested.concept_id,
              )}`}
            >
              {suggested.label}
            </Link>
          </h2>
          <p className="muted">
            {courseDescription(t, suggested.course)}
            {" · "}
            {t("progress.suggested.reason", {
              reason: suggestedReasonLabel(t, suggested.reason),
            })}
          </p>
        </div>
        <div className="progress-suggested-actions">
          {bandBadge(t, suggested.band)}
          <strong>
            {formatPercent(suggested.mastery, i18n.language)}
          </strong>
          <Link
            className="button-link"
            to={`/quizzes?course=${
              suggested.course
            }&concepts=${encodeURIComponent(suggested.concept_id)}`}
          >
            {t("progress.suggested.practice")}
          </Link>
        </div>
      </div>
    </article>
  );
}

function Heatmap({
  concepts,
}: {
  concepts: ConceptEstimateWithPrerequisites[];
}) {
  const { t, i18n } = useTranslation();
  const groups = useMemo(() => {
    const grouped = new Map<string, ConceptEstimateWithPrerequisites[]>();
    for (const concept of concepts) {
      const list = grouped.get(concept.course) ?? [];
      list.push(concept);
      grouped.set(concept.course, list);
    }
    const ordered = [...COURSE_CODES, ...grouped.keys()].filter(
      (course, index, all) =>
        grouped.has(course) && all.indexOf(course) === index,
    );
    return ordered.map((course) => ({
      course,
      concepts: grouped.get(course) ?? [],
    }));
  }, [concepts]);

  if (concepts.length === 0) {
    return <p className="muted">{t("progress.heatmap.empty")}</p>;
  }

  return (
    <div className="heatmap" data-testid="progress-heatmap">
      <div className="heatmap-legend">
        {(["strong", "developing", "weak"] as const).map((band) => (
          <span key={band} className={`heatmap-legend-item ${band}`}>
            {masteryBandLabel(t, band)}
          </span>
        ))}
      </div>
      {groups.map((group) => (
        <section key={group.course} className="heatmap-group">
          <h3>{courseDescription(t, group.course as SourceCourse)}</h3>
          <div className="heatmap-grid">
            {group.concepts.map((concept) => (
              <Link
                key={concept.concept_id}
                to={`/progress/concepts/${encodeURIComponent(
                  concept.concept_id,
                )}`}
                className={`heatmap-cell ${concept.band}`}
                data-testid={`progress-concept-${concept.concept_id}`}
                title={`${concept.label} · ${formatPercent(
                  concept.mastery,
                  i18n.language,
                )}`}
              >
                <span className="heatmap-cell-label">{concept.label}</span>
                <span className="heatmap-cell-value">
                  {formatPercent(concept.mastery, i18n.language)}
                </span>
                <span className="heatmap-cell-meta">
                  {concept.attempt_count > 0
                    ? t("progress.heatmap.attempts", {
                        count: concept.attempt_count,
                        formatted: formatNumber(
                          concept.attempt_count,
                          i18n.language,
                        ),
                      })
                    : t("progress.heatmap.unpracticed")}
                </span>
              </Link>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

export function ProgressPage() {
  const { t, i18n } = useTranslation();
  const [course, setCourse] = useState<Filter<SourceCourse>>("all");
  const [overview, setOverview] = useState<ProgressOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setOverview(await getProgress(course));
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "progress.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [course, t]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("progress.eyebrow")}</p>
          <h1>{t("progress.title")}</h1>
          <p className="muted">{t("progress.lead")}</p>
        </div>
        <label className="inline-check progress-filter">
          {t("progress.courseFilter")}
          <select
            data-testid="progress-course-filter"
            value={course}
            onChange={(event) =>
              setCourse(event.target.value as Filter<SourceCourse>)
            }
          >
            <option value="all">{t("progress.allCourses")}</option>
            {COURSE_CODES.map((item) => (
              <option key={item} value={item}>
                {courseDescription(t, item)}
              </option>
            ))}
          </select>
        </label>
      </header>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {loading ? <p className="muted">{t("progress.loading")}</p> : null}

      {!loading && overview ? (
        <>
          <SuggestedPanel suggested={overview.suggested_next} />

          <div className="grid two progress-grid">
            <article className="panel">
              <div className="panel-heading">
                <h2>{t("progress.heatmap.title")}</h2>
                <button
                  type="button"
                  className="ghost"
                  onClick={() => void load()}
                >
                  {t("progress.refresh")}
                </button>
              </div>
              <p className="muted">{t("progress.heatmap.lead")}</p>
              <Heatmap concepts={overview.concepts} />
            </article>

            <article className="panel" data-testid="progress-weak">
              <h2>{t("progress.weak.title")}</h2>
              <p className="muted">{t("progress.weak.lead")}</p>
              {overview.weak_concepts.length === 0 ? (
                <p className="muted">{t("progress.weak.empty")}</p>
              ) : (
                <ul className="progress-list">
                  {overview.weak_concepts.map((concept) => (
                    <li key={concept.concept_id}>
                      <div className="progress-list-heading">
                        <Link
                          to={`/progress/concepts/${encodeURIComponent(
                            concept.concept_id,
                          )}`}
                        >
                          {concept.label}
                        </Link>
                        {bandBadge(t, concept.band)}
                      </div>
                      <p className="muted progress-meta">
                        {courseDescription(t, concept.course)}
                        {" · "}
                        {t("progress.mastery", {
                          value: formatPercent(
                            concept.mastery,
                            i18n.language,
                          ),
                        })}
                        {" · "}
                        {t("progress.confidence", {
                          value: formatPercent(
                            concept.confidence,
                            i18n.language,
                          ),
                        })}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </article>
          </div>

          <article className="panel" data-testid="progress-recent">
            <h2>{t("progress.recent.title")}</h2>
            <p className="muted">{t("progress.recent.lead")}</p>
            {overview.recent_attempts.length === 0 ? (
              <p className="muted">{t("progress.recent.empty")}</p>
            ) : (
              <ul className="progress-list">
                {overview.recent_attempts.map((attempt) => (
                  <li key={attempt.id}>
                    <div className="progress-list-heading">
                      <Link
                        to={`/quizzes/${encodeURIComponent(attempt.quiz_id)}`}
                      >
                        {attempt.quiz_title || t("progress.recent.untitled")}
                      </Link>
                      {attempt.band ? bandBadge(t, attempt.band) : null}
                    </div>
                    <p className="muted progress-meta">
                      {courseDescription(t, attempt.course)}
                      {" · "}
                      {t("progress.recent.score", {
                        value: formatPercent(
                          attempt.score,
                          i18n.language,
                        ),
                      })}
                      {" · "}
                      {t("progress.recent.correct", {
                        correct: formatNumber(
                          attempt.correct_count,
                          i18n.language,
                        ),
                        total: formatNumber(
                          attempt.item_count,
                          i18n.language,
                        ),
                      })}
                      {" · "}
                      {t("progress.recent.duration", {
                        duration: formatDuration(attempt.duration_seconds),
                      })}
                      {" · "}
                      {formatDate(attempt.submitted_at, i18n.language)}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </article>
        </>
      ) : null}
    </section>
  );
}
