import type { TFunction } from "i18next";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";

import {
  getConceptProgress,
  type ConceptEstimate,
  type ConceptProgress,
} from "../api";
import { translateApiError } from "../errors";
import { formatDate, formatNumber, formatPercent } from "../format";
import {
  MASTERY_BAND_CLASS,
  masteryBandLabel,
} from "../progress";
import { quizDifficultyLabel } from "../quizzes";
import { courseDescription } from "../sources";

function EstimateLink({
  concept,
  t,
}: {
  concept: ConceptEstimate;
  t: TFunction;
}) {
  return (
    <li>
      <div className="progress-list-heading">
        <Link
          to={`/progress/concepts/${encodeURIComponent(concept.concept_id)}`}
        >
          {concept.label}
        </Link>
        <span className={`badge ${MASTERY_BAND_CLASS[concept.band]}`}>
          {masteryBandLabel(t, concept.band)}
        </span>
      </div>
      <p className="muted progress-meta">
        <code>{concept.concept_id}</code>
      </p>
    </li>
  );
}

export function ProgressConceptPage() {
  const { t, i18n } = useTranslation();
  const { conceptId = "" } = useParams();
  const [concept, setConcept] = useState<ConceptProgress | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await getConceptProgress(conceptId);
      setConcept(body.concept);
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "progress.detail.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [conceptId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">
            <Link to="/progress">{t("progress.detail.back")}</Link>
          </p>
          <h1>{concept?.label ?? t("progress.detail.title")}</h1>
          <p className="muted">
            {concept
              ? `${courseDescription(t, concept.course)} · ${concept.concept_id}`
              : t("progress.detail.lead")}
          </p>
        </div>
        {concept ? (
          <span
            className={`badge ${MASTERY_BAND_CLASS[concept.band]}`}
            data-testid="progress-detail-band"
          >
            {masteryBandLabel(t, concept.band)}
          </span>
        ) : null}
      </header>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {loading ? <p className="muted">{t("progress.loading")}</p> : null}

      {!loading && concept ? (
        <>
          <div className="progress-stats" data-testid="progress-detail-stats">
            <article className="panel">
              <p className="eyebrow">{t("progress.detail.mastery")}</p>
              <strong>
                {formatPercent(concept.mastery, i18n.language)}
              </strong>
            </article>
            <article className="panel">
              <p className="eyebrow">{t("progress.detail.confidence")}</p>
              <strong>
                {formatPercent(concept.confidence, i18n.language)}
              </strong>
            </article>
            <article className="panel">
              <p className="eyebrow">{t("progress.detail.attempts")}</p>
              <strong>{formatNumber(concept.attempt_count, i18n.language)}</strong>
            </article>
            <article className="panel">
              <p className="eyebrow">{t("progress.detail.lastEvidence")}</p>
              <strong className="progress-stat-text">
                {concept.last_evidence_at
                  ? formatDate(concept.last_evidence_at, i18n.language)
                  : t("progress.detail.never")}
              </strong>
            </article>
          </div>

          <div className="grid two">
            <article className="panel" data-testid="progress-prerequisites">
              <h2>{t("progress.detail.prerequisites")}</h2>
              <p className="muted">{t("progress.detail.prerequisitesNote")}</p>
              {concept.prerequisites.length === 0 ? (
                <p className="muted">{t("progress.detail.noPrerequisites")}</p>
              ) : (
                <ul className="progress-list">
                  {concept.prerequisites.map((prerequisite) => (
                    <EstimateLink
                      key={prerequisite.concept_id}
                      concept={prerequisite}
                      t={t}
                    />
                  ))}
                </ul>
              )}
            </article>

            <article className="panel">
              <h2>{t("progress.detail.prerequisiteOf")}</h2>
              <p className="muted">{t("progress.detail.prerequisiteOfNote")}</p>
              {concept.prerequisite_of.length === 0 ? (
                <p className="muted">
                  {t("progress.detail.noDependants")}
                </p>
              ) : (
                <ul className="progress-list">
                  {concept.prerequisite_of.map((dependent) => (
                    <EstimateLink
                      key={dependent.concept_id}
                      concept={dependent}
                      t={t}
                    />
                  ))}
                </ul>
              )}
            </article>
          </div>

          <article className="panel" data-testid="progress-supporting">
            <h2>{t("progress.detail.supporting")}</h2>
            <p className="muted">{t("progress.detail.supportingLead")}</p>
            {concept.supporting_attempts.length === 0 ? (
              <p className="muted">{t("progress.detail.noAttempts")}</p>
            ) : (
              <ul className="progress-attempts">
                {concept.supporting_attempts.map((attempt) => (
                  <li key={attempt.id}>
                    <div className="progress-list-heading">
                      <Link
                        to={`/quizzes/${encodeURIComponent(attempt.quiz_id)}`}
                      >
                        {attempt.quiz_title ||
                          t("progress.recent.untitled")}
                      </Link>
                      <span className="muted progress-meta">
                        {formatDate(attempt.submitted_at, i18n.language)}
                        {" · "}
                        {t("progress.recent.score", {
                          value: formatPercent(
                            attempt.score,
                            i18n.language,
                          ),
                        })}
                      </span>
                    </div>
                    <ul className="progress-items">
                      {attempt.items.map((item) => (
                        <li key={item.item_id}>
                          <div className="progress-item-heading">
                            <span>{item.prompt}</span>
                            <span
                              className={`badge ${
                                item.is_correct ? "pass" : "fail"
                              }`}
                            >
                              {item.is_correct
                                ? t("progress.detail.correct")
                                : t("progress.detail.incorrect")}
                            </span>
                          </div>
                          <p className="muted progress-meta">
                            {t("progress.detail.itemMeta", {
                              difficulty: quizDifficultyLabel(
                                t,
                                item.difficulty,
                              ),
                              score: formatPercent(
                                item.score,
                                i18n.language,
                              ),
                            })}
                          </p>
                        </li>
                      ))}
                    </ul>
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
