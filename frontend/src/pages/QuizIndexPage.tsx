import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";

import {
  ApiError,
  generateQuiz,
  listQuizzes,
  type QuizDifficulty,
  type QuizMode,
  type QuizStatus,
  type QuizSummary,
  type SourceCourse,
} from "../api";
import { translateApiError, translateCode } from "../errors";
import { formatDate, formatNumber } from "../format";
import { COURSE_CODES, courseDescription } from "../sources";
import {
  QUIZ_DIFFICULTIES,
  QUIZ_DIFFICULTY_CLASS,
  QUIZ_MODES,
  QUIZ_STATUSES,
  QUIZ_STATUS_CLASS,
  quizDifficultyLabel,
  quizModeLabel,
  quizStatusLabel,
} from "../quizzes";
import { originLabel, splitList } from "../wiki";

type Filter<T extends string> = T | "all";

export function QuizIndexPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();

  const [course, setCourse] = useState<SourceCourse>("ada");
  const [concepts, setConcepts] = useState("");
  const [mode, setMode] = useState<QuizMode>("multiple_choice");
  const [count, setCount] = useState(5);
  const [difficulty, setDifficulty] = useState<QuizDifficulty | "mixed">(
    "mixed",
  );
  const [language, setLanguage] = useState<"auto" | "en" | "fr">("auto");
  const [examCritical, setExamCritical] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [savedDraftId, setSavedDraftId] = useState<string | null>(null);

  const [filterCourse, setFilterCourse] =
    useState<Filter<SourceCourse>>("all");
  const [filterStatus, setFilterStatus] = useState<Filter<QuizStatus>>("all");
  const [quizzes, setQuizzes] = useState<QuizSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await listQuizzes({
        course: filterCourse,
        status: filterStatus,
      });
      setQuizzes(body.items);
      setListError(null);
    } catch (caught) {
      setListError(translateApiError(caught, t, "quizzes.list.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [filterCourse, filterStatus, t]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleGenerate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const conceptIds = splitList(concepts);
    if (conceptIds.length === 0) {
      setFormError(t("quizzes.generate.conceptsRequired"));
      return;
    }
    setGenerating(true);
    setFormError(null);
    setSavedDraftId(null);
    try {
      const body = await generateQuiz({
        course,
        concept_ids: conceptIds,
        mode,
        count,
        difficulty: difficulty === "mixed" ? undefined : difficulty,
        language: language === "auto" ? undefined : language,
        exam_critical: examCritical,
      });
      navigate(`/quizzes/${encodeURIComponent(body.quiz.id)}`);
    } catch (caught) {
      setFormError(translateApiError(caught, t, "quizzes.generate.failed"));
      if (
        caught instanceof ApiError &&
        typeof caught.details.quiz_id === "string"
      ) {
        setSavedDraftId(caught.details.quiz_id);
      }
    } finally {
      setGenerating(false);
    }
  }

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("quizzes.eyebrow")}</p>
          <h1>{t("quizzes.title")}</h1>
          <p className="muted">{t("quizzes.lead")}</p>
        </div>
      </header>

      <article className="panel" data-testid="quiz-generate">
        <h2>{t("quizzes.generate.title")}</h2>
        <p className="muted">{t("quizzes.generate.lead")}</p>
        <form
          className="quiz-form"
          onSubmit={(event) => void handleGenerate(event)}
        >
          <label>
            {t("quizzes.generate.course")}
            <select
              value={course}
              onChange={(event) =>
                setCourse(event.target.value as SourceCourse)
              }
            >
              {COURSE_CODES.map((item) => (
                <option key={item} value={item}>
                  {courseDescription(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("quizzes.generate.concepts")}
            <input
              data-testid="quiz-generate-concepts"
              type="text"
              value={concepts}
              placeholder={t("quizzes.generate.conceptsPlaceholder")}
              onChange={(event) => setConcepts(event.target.value)}
            />
            <span className="muted quiz-field-hint">
              {t("quizzes.generate.conceptsHint")}
            </span>
          </label>
          <div className="quiz-form-row">
            <label>
              {t("quizzes.generate.mode")}
              <select
                value={mode}
                onChange={(event) => setMode(event.target.value as QuizMode)}
              >
                {QUIZ_MODES.map((item) => (
                  <option key={item} value={item}>
                    {quizModeLabel(t, item)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("quizzes.generate.count")}
              <input
                type="number"
                min={1}
                max={20}
                value={count}
                onChange={(event) =>
                  setCount(Number.parseInt(event.target.value, 10) || 1)
                }
              />
            </label>
            <label>
              {t("quizzes.generate.difficulty")}
              <select
                value={difficulty}
                onChange={(event) =>
                  setDifficulty(
                    event.target.value as QuizDifficulty | "mixed",
                  )
                }
              >
                <option value="mixed">
                  {quizDifficultyLabel(t, "mixed")}
                </option>
                {QUIZ_DIFFICULTIES.map((item) => (
                  <option key={item} value={item}>
                    {quizDifficultyLabel(t, item)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("quizzes.generate.language")}
              <select
                value={language}
                onChange={(event) =>
                  setLanguage(event.target.value as "auto" | "en" | "fr")
                }
              >
                <option value="auto">
                  {t("quizzes.generate.languageAuto")}
                </option>
                <option value="en">{t("quizzes.generate.languageEn")}</option>
                <option value="fr">{t("quizzes.generate.languageFr")}</option>
              </select>
            </label>
          </div>
          <label className="quiz-checkbox">
            <input
              type="checkbox"
              checked={examCritical}
              onChange={(event) => setExamCritical(event.target.checked)}
            />
            <span>
              {t("quizzes.generate.examCritical")}
              <span className="muted quiz-field-hint">
                {t("quizzes.generate.examCriticalHint")}
              </span>
            </span>
          </label>
          {formError ? <p className="form-error">{formError}</p> : null}
          {savedDraftId ? (
            <p className="muted" data-testid="quiz-generate-saved">
              {t("quizzes.generate.savedDraft")}{" "}
              <Link to={`/quizzes/${encodeURIComponent(savedDraftId)}`}>
                {t("quizzes.generate.openSavedDraft")}
              </Link>
            </p>
          ) : null}
          <button
            type="submit"
            className="primary"
            data-testid="quiz-generate-submit"
            disabled={generating}
          >
            {generating
              ? t("quizzes.generate.submitting")
              : t("quizzes.generate.submit")}
          </button>
        </form>
      </article>

      <article className="panel">
        <div className="panel-heading">
          <h2>{t("quizzes.list.title")}</h2>
          <button
            type="button"
            className="ghost"
            onClick={() => void load()}
          >
            {t("quizzes.list.refresh")}
          </button>
        </div>
        <form className="quiz-search" onSubmit={(event) => event.preventDefault()}>
          <label>
            {t("quizzes.filters.course")}
            <select
              value={filterCourse}
              onChange={(event) =>
                setFilterCourse(event.target.value as Filter<SourceCourse>)
              }
            >
              <option value="all">{t("quizzes.filters.allCourses")}</option>
              {COURSE_CODES.map((item) => (
                <option key={item} value={item}>
                  {courseDescription(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("quizzes.filters.status")}
            <select
              value={filterStatus}
              onChange={(event) =>
                setFilterStatus(event.target.value as Filter<QuizStatus>)
              }
            >
              <option value="all">{t("quizzes.filters.allStatuses")}</option>
              {QUIZ_STATUSES.map((item) => (
                <option key={item} value={item}>
                  {quizStatusLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
        </form>

        {listError ? <p className="form-error">{listError}</p> : null}
        {loading ? (
          <p className="muted">{t("quizzes.list.loading")}</p>
        ) : quizzes.length === 0 ? (
          <p className="muted">{t("quizzes.list.empty")}</p>
        ) : (
          <ul className="wiki-results" data-testid="quiz-results">
            {quizzes.map((quiz) => (
              <li key={quiz.id} data-testid={`quiz-result-${quiz.id}`}>
                <div className="wiki-result-heading">
                  <Link to={`/quizzes/${encodeURIComponent(quiz.id)}`}>
                    <strong>{quiz.title || t("quizzes.detail.untitled")}</strong>
                  </Link>
                  <div className="badges">
                    <span
                      className={`badge ${QUIZ_STATUS_CLASS[quiz.status]}`}
                    >
                      {quizStatusLabel(t, quiz.status)}
                    </span>
                    {quiz.tier === "exam-critical" ? (
                      <span className="badge pending">
                        {t("quizzes.badge.examCritical")}
                      </span>
                    ) : null}
                    <span
                      className={`badge ${
                        QUIZ_DIFFICULTY_CLASS[quiz.difficulty]
                      }`}
                    >
                      {quizDifficultyLabel(t, quiz.difficulty)}
                    </span>
                    <span className="badge neutral">
                      {quizModeLabel(t, quiz.mode)}
                    </span>
                    {quiz.ai_generated ? (
                      <span className="badge pending">
                        {t("quizzes.badge.ai")}
                      </span>
                    ) : null}
                  </div>
                </div>
                <p className="muted wiki-result-meta">
                  {quiz.course.toUpperCase()} ·{" "}
                  {t("quizzes.itemCount", {
                    count: quiz.item_count,
                    formatted: formatNumber(quiz.item_count, i18n.language),
                  })}
                  {quiz.created_at
                    ? ` · ${formatDate(quiz.created_at, i18n.language)}`
                    : ""}
                  {" · "}
                  {originLabel(t, quiz.origin)}
                </p>
                {quiz.provenance.model ? (
                  <p className="muted quiz-result-provenance">
                    {t("quizzes.list.provenance", {
                      model: quiz.provenance.model,
                    })}
                    {" · "}
                    {t("quizzes.list.evidenceCount", {
                      count: quiz.provenance.evidence_count ?? 0,
                      formatted: formatNumber(
                        quiz.provenance.evidence_count ?? 0,
                        i18n.language,
                      ),
                    })}
                  </p>
                ) : null}
                {quiz.error?.code ? (
                  <p className="form-error">
                    {translateCode(
                      quiz.error.code,
                      { attempts: quiz.error.attempts },
                      quiz.error.message ?? t("quizzes.list.loadFailed"),
                      t,
                    )}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </article>
    </section>
  );
}
