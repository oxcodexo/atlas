import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";

import {
  ApiError,
  createWikiNote,
  draftConceptPage,
  getWikiLint,
  listWikiPages,
  type SourceCourse,
  type WikiLintReport,
  type WikiPageSummary,
  type WikiPageType,
  type WikiStatus,
} from "../api";
import { translateApiError } from "../errors";
import { formatDate } from "../format";
import { COURSE_CODES, courseDescription } from "../sources";
import { useAuth } from "../auth";
import {
  WIKI_STATUSES,
  WIKI_STATUS_CLASS,
  WIKI_ORIGIN_CLASS,
  WIKI_TYPES,
  originLabel,
  splitList,
  statusLabel,
  translateLintCode,
  typeLabel,
} from "../wiki";

type Filter<T extends string> = T | "all";

export function WikiIndexPage() {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();

  const [query, setQuery] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [course, setCourse] = useState<Filter<SourceCourse>>("all");
  const [type, setType] = useState<Filter<WikiPageType>>("all");
  const [status, setStatus] = useState<Filter<WikiStatus>>("all");
  const [pages, setPages] = useState<WikiPageSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [lint, setLint] = useState<WikiLintReport | null>(null);
  const [lintError, setLintError] = useState<string | null>(null);

  const [noteTitle, setNoteTitle] = useState("");
  const [noteBody, setNoteBody] = useState("");
  const [noteCourse, setNoteCourse] = useState<SourceCourse>("ada");
  const [noteTags, setNoteTags] = useState("");
  const [noteConcepts, setNoteConcepts] = useState("");
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [draftTopic, setDraftTopic] = useState("");
  const [draftCourse, setDraftCourse] = useState<SourceCourse>("ada");
  const [draftLanguage, setDraftLanguage] = useState<"auto" | "en" | "fr">(
    "auto",
  );
  const [draftExamCritical, setDraftExamCritical] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);
  const [savedDraftId, setSavedDraftId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const body = await listWikiPages({
        q: submittedQuery,
        course,
        type,
        status,
      });
      setPages(body.items);
      setError(null);
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [course, status, submittedQuery, t, type]);

  const loadLint = useCallback(async () => {
    try {
      setLint(await getWikiLint());
      setLintError(null);
    } catch (caught) {
      setLintError(translateApiError(caught, t, "wiki.lint.loadFailed"));
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    void loadLint();
  }, [loadLint]);

  async function handleCreate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!noteTitle.trim()) {
      setFormError(t("wiki.create.titleRequired"));
      return;
    }
    setCreating(true);
    setFormError(null);
    try {
      const body = await createWikiNote({
        course: noteCourse,
        title: noteTitle.trim(),
        body: noteBody,
        tags: splitList(noteTags),
        concepts: splitList(noteConcepts),
      });
      navigate(`/wiki/${encodeURIComponent(body.page.id)}`);
    } catch (caught) {
      setFormError(translateApiError(caught, t, "wiki.create.failed"));
    } finally {
      setCreating(false);
    }
  }

  async function handleDraftConcept(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draftTopic.trim()) {
      setDraftError(t("wiki.draft.topicRequired"));
      return;
    }
    setDrafting(true);
    setDraftError(null);
    setSavedDraftId(null);
    try {
      const body = await draftConceptPage({
        course: draftCourse,
        topic: draftTopic.trim(),
        language: draftLanguage === "auto" ? undefined : draftLanguage,
        exam_critical: draftExamCritical,
      });
      navigate(`/wiki/${encodeURIComponent(body.page.id)}`);
    } catch (caught) {
      setDraftError(translateApiError(caught, t, "wiki.draft.failed"));
      if (caught instanceof ApiError && typeof caught.details.page_id === "string") {
        setSavedDraftId(caught.details.page_id);
      }
    } finally {
      setDrafting(false);
    }
  }

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("wiki.eyebrow")}</p>
          <h1>{t("wiki.title")}</h1>
          <p className="muted">{t("wiki.lead")}</p>
        </div>
      </header>

      <div className="wiki-layout">
        <article className="panel" data-testid="wiki-create">
          <h2>{t("wiki.create.title")}</h2>
          <form className="wiki-form" onSubmit={(event) => void handleCreate(event)}>
            <label>
              {t("wiki.create.course")}
              <select
                value={noteCourse}
                onChange={(event) =>
                  setNoteCourse(event.target.value as SourceCourse)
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
              {t("wiki.create.noteTitle")}
              <input
                data-testid="wiki-title"
                type="text"
                maxLength={300}
                value={noteTitle}
                placeholder={t("wiki.create.titlePlaceholder")}
                onChange={(event) => setNoteTitle(event.target.value)}
              />
            </label>
            <label>
              {t("wiki.create.body")}
              <textarea
                data-testid="wiki-body"
                rows={6}
                value={noteBody}
                placeholder={t("wiki.create.bodyPlaceholder")}
                onChange={(event) => setNoteBody(event.target.value)}
              />
            </label>
            <label>
              {t("wiki.create.tags")}
              <input
                type="text"
                value={noteTags}
                placeholder="python, recursion"
                onChange={(event) => setNoteTags(event.target.value)}
              />
            </label>
            <label>
              {t("wiki.create.concepts")}
              <input
                type="text"
                value={noteConcepts}
                placeholder="ada.concept.recursion"
                onChange={(event) => setNoteConcepts(event.target.value)}
              />
            </label>
            {formError ? <p className="form-error">{formError}</p> : null}
            <button
              type="submit"
              data-testid="wiki-create-submit"
              disabled={creating}
            >
              {creating ? t("wiki.create.submitting") : t("wiki.create.submit")}
            </button>
          </form>
        </article>

        <article className="panel" data-testid="wiki-ai-draft">
          <h2>{t("wiki.draft.title")}</h2>
          <p className="muted">{t("wiki.draft.lead")}</p>
          <form
            className="wiki-form"
            onSubmit={(event) => void handleDraftConcept(event)}
          >
            <label>
              {t("wiki.draft.course")}
              <select
                value={draftCourse}
                onChange={(event) =>
                  setDraftCourse(event.target.value as SourceCourse)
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
              {t("wiki.draft.topic")}
              <input
                data-testid="wiki-draft-topic"
                type="text"
                maxLength={300}
                value={draftTopic}
                placeholder={t("wiki.draft.topicPlaceholder")}
                onChange={(event) => setDraftTopic(event.target.value)}
              />
            </label>
            <label>
              {t("wiki.draft.language")}
              <select
                value={draftLanguage}
                onChange={(event) =>
                  setDraftLanguage(
                    event.target.value as "auto" | "en" | "fr",
                  )
                }
              >
                <option value="auto">{t("wiki.draft.languageAuto")}</option>
                <option value="en">{t("wiki.draft.languageEn")}</option>
                <option value="fr">{t("wiki.draft.languageFr")}</option>
              </select>
            </label>
            <label className="checkbox">
              <input
                type="checkbox"
                checked={draftExamCritical}
                onChange={(event) => setDraftExamCritical(event.target.checked)}
              />
              {t("wiki.draft.examCritical")}
            </label>
            {draftError ? <p className="form-error">{draftError}</p> : null}
            {savedDraftId ? (
              <p className="muted" data-testid="wiki-draft-saved">
                {t("wiki.draft.savedDraft")}{" "}
                <Link to={`/wiki/${encodeURIComponent(savedDraftId)}`}>
                  {t("wiki.draft.openSavedDraft")}
                </Link>
              </p>
            ) : null}
            <button
              type="submit"
              data-testid="wiki-draft-submit"
              disabled={drafting}
            >
              {drafting ? t("wiki.draft.submitting") : t("wiki.draft.submit")}
            </button>
          </form>
        </article>

        <article className="panel wiki-lint" data-testid="wiki-lint">
          <div className="panel-heading">
            <h2>{t("wiki.lint.title")}</h2>
            <button type="button" className="ghost" onClick={() => void loadLint()}>
              {t("wiki.lint.run")}
            </button>
          </div>
          {lintError ? <p className="form-error">{lintError}</p> : null}
          {lint ? (
            <>
              <p className="muted" data-testid="wiki-lint-summary">
                {t("wiki.lint.summary", {
                  errors: lint.counts.error,
                  warnings: lint.counts.warning,
                })}
                {" · "}
                {formatDate(lint.checked_at, i18n.language)}
              </p>
              {lint.findings.length === 0 ? (
                <p className="muted">{t("wiki.lint.clean")}</p>
              ) : (
                <ul className="wiki-findings">
                  {lint.findings.slice(0, 12).map((finding, index) => (
                    <li
                      key={`${finding.code}-${finding.path}-${index}`}
                      className={`finding ${finding.severity}`}
                    >
                      <strong>{translateLintCode(t, finding.code)}</strong>
                      {finding.page_id ? (
                        <span>
                          {" · "}
                          <Link to={`/wiki/${encodeURIComponent(finding.page_id)}`}>
                            {finding.page_id}
                          </Link>
                        </span>
                      ) : finding.path ? (
                        <span> · {finding.path}</span>
                      ) : null}
                      <span className="muted"> — {finding.message}</span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          ) : (
            <p className="muted">{t("wiki.lint.loading")}</p>
          )}
        </article>
      </div>

      <article className="panel wiki-browser">
        <div className="panel-heading">
          <h2>{t("wiki.browse.title")}</h2>
          <span className="muted">
            {t("wiki.browse.signedInAs", { username: user?.username ?? "" })}
          </span>
        </div>
        <form
          className="wiki-search"
          onSubmit={(event) => {
            event.preventDefault();
            setSubmittedQuery(query.trim());
          }}
        >
          <label>
            {t("wiki.browse.searchLabel")}
            <input
              type="search"
              data-testid="wiki-search"
              value={query}
              placeholder={t("wiki.browse.searchPlaceholder")}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <label>
            {t("wiki.browse.course")}
            <select
              value={course}
              onChange={(event) =>
                setCourse(event.target.value as Filter<SourceCourse>)
              }
            >
              <option value="all">{t("wiki.browse.allCourses")}</option>
              {COURSE_CODES.map((item) => (
                <option key={item} value={item}>
                  {courseDescription(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("wiki.browse.type")}
            <select
              value={type}
              onChange={(event) =>
                setType(event.target.value as Filter<WikiPageType>)
              }
            >
              <option value="all">{t("wiki.browse.allTypes")}</option>
              {WIKI_TYPES.map((item) => (
                <option key={item} value={item}>
                  {typeLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("wiki.browse.status")}
            <select
              value={status}
              onChange={(event) =>
                setStatus(event.target.value as Filter<WikiStatus>)
              }
            >
              <option value="all">{t("wiki.browse.allStatuses")}</option>
              {WIKI_STATUSES.map((item) => (
                <option key={item} value={item}>
                  {statusLabel(t, item)}
                </option>
              ))}
            </select>
          </label>
          <button type="submit">{t("wiki.browse.search")}</button>
        </form>

        {error ? <p className="form-error">{error}</p> : null}
        {loading ? (
          <p className="muted">{t("wiki.browse.loading")}</p>
        ) : pages.length === 0 ? (
          <p className="muted">{t("wiki.browse.empty")}</p>
        ) : (
          <ul className="wiki-results" data-testid="wiki-results">
            {pages.map((page) => (
              <li key={page.id} data-testid={`wiki-result-${page.id}`}>
                <div className="wiki-result-heading">
                  <Link to={`/wiki/${encodeURIComponent(page.id)}`}>
                    <strong>{page.title}</strong>
                  </Link>
                  <div className="badges">
                    <span className="badge neutral">{typeLabel(t, page.type)}</span>
                    <span className={`badge ${WIKI_ORIGIN_CLASS[page.origin]}`}>
                      {originLabel(t, page.origin)}
                    </span>
                    <span className={`badge ${WIKI_STATUS_CLASS[page.status]}`}>
                      {statusLabel(t, page.status)}
                    </span>
                    {page.ai_generated ? (
                      <span className="badge pending">{t("wiki.badge.ai")}</span>
                    ) : null}
                  </div>
                </div>
                <p className="muted wiki-result-meta">
                  {page.course.toUpperCase()} · {page.path}
                </p>
                {page.snippet ? <p>{page.snippet}</p> : null}
              </li>
            ))}
          </ul>
        )}
      </article>
    </section>
  );
}
