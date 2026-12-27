import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";

import {
  ApiError,
  draftConceptPage,
  type SourceCourse,
} from "../api";
import { translateApiError } from "../errors";
import { COURSE_CODES, courseDescription } from "../sources";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { NativeSelect } from "./ui/native-select";
import { Notice } from "./ui/notice";
import { ErrorState } from "./ui/state";

export function DraftWikiConceptDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [course, setCourse] = useState<SourceCourse>("ada");
  const [topic, setTopic] = useState("");
  const [language, setLanguage] = useState<"auto" | "en" | "fr">("auto");
  const [examCritical, setExamCritical] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [missingTopic, setMissingTopic] = useState(false);
  const [savedDraftId, setSavedDraftId] = useState<string | null>(null);
  const pendingRef = useRef(false);
  const topicRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    setCourse("ada");
    setTopic("");
    setLanguage("auto");
    setExamCritical(false);
    setError(null);
    setMissingTopic(false);
    setSavedDraftId(null);
  }, [open]);

  function clearError() {
    setError(null);
    setMissingTopic(false);
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingRef.current) {
      return;
    }
    const cleanedTopic = topic.trim();
    if (!cleanedTopic) {
      setMissingTopic(true);
      setError(t("wiki.draft.topicRequired"));
      topicRef.current?.focus();
      return;
    }
    pendingRef.current = true;
    setDrafting(true);
    setMissingTopic(false);
    setError(null);
    setSavedDraftId(null);
    try {
      const response = await draftConceptPage({
        course,
        topic: cleanedTopic,
        language: language === "auto" ? undefined : language,
        exam_critical: examCritical,
      });
      onOpenChange(false);
      navigate(`/wiki/${encodeURIComponent(response.page.id)}`);
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.draft.failed"));
      if (caught instanceof ApiError && typeof caught.details.page_id === "string") {
        setSavedDraftId(caught.details.page_id);
      }
    } finally {
      pendingRef.current = false;
      setDrafting(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!drafting) {
          onOpenChange(next);
        }
      }}
    >
      <DialogContent
        closeLabel={t("common.close")}
        data-testid="wiki-ai-draft"
        className="max-h-[calc(100dvh-2rem)] max-w-xl grid-cols-1 overflow-y-auto"
      >
        <DialogHeader className="pr-8">
          <DialogTitle>{t("wiki.draft.title")}</DialogTitle>
          <DialogDescription>{t("wiki.draft.lead")}</DialogDescription>
        </DialogHeader>

        <form
          className="grid min-w-0 gap-4"
          noValidate
          onSubmit={(event) => void handleSubmit(event)}
        >
          <div className="grid min-w-0 gap-4 sm:grid-cols-2">
            <div className="grid min-w-0 gap-1.5">
              <Label htmlFor="wiki-draft-course">{t("wiki.draft.course")}</Label>
              <NativeSelect
                id="wiki-draft-course"
                name="course"
                data-testid="wiki-draft-course"
                className="min-w-0"
                value={course}
                onChange={(event) => {
                  setCourse(event.target.value as SourceCourse);
                  clearError();
                }}
              >
                {COURSE_CODES.map((item) => (
                  <option key={item} value={item}>
                    {courseDescription(t, item)}
                  </option>
                ))}
              </NativeSelect>
            </div>

            <div className="grid min-w-0 gap-1.5">
              <Label htmlFor="wiki-draft-language">
                {t("wiki.draft.language")}
              </Label>
              <NativeSelect
                id="wiki-draft-language"
                name="language"
                data-testid="wiki-draft-language"
                className="min-w-0"
                value={language}
                onChange={(event) => {
                  setLanguage(event.target.value as "auto" | "en" | "fr");
                  clearError();
                }}
              >
                <option value="auto">{t("wiki.draft.languageAuto")}</option>
                <option value="en">{t("wiki.draft.languageEn")}</option>
                <option value="fr">{t("wiki.draft.languageFr")}</option>
              </NativeSelect>
            </div>
          </div>

          <div className="grid min-w-0 gap-1.5">
            <Label htmlFor="wiki-draft-topic">{t("wiki.draft.topic")}</Label>
            <Input
              ref={topicRef}
              id="wiki-draft-topic"
              name="topic"
              data-testid="wiki-draft-topic"
              type="text"
              maxLength={300}
              value={topic}
              placeholder={t("wiki.draft.topicPlaceholder")}
              required
              autoComplete="off"
              autoFocus
              aria-invalid={missingTopic || undefined}
              aria-describedby={error ? "wiki-draft-error" : undefined}
              onChange={(event) => {
                setTopic(event.target.value);
                clearError();
              }}
            />
          </div>

          <label
            htmlFor="wiki-draft-exam-critical"
            className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-border bg-muted/30 px-3 py-2.5 text-sm font-medium text-foreground transition-colors hover:border-primary/40 has-[:focus-visible]:border-primary"
          >
            <input
              id="wiki-draft-exam-critical"
              name="exam_critical"
              type="checkbox"
              className="mt-0.5 size-4 shrink-0 cursor-pointer accent-primary"
              data-testid="wiki-draft-exam-critical"
              checked={examCritical}
              onChange={(event) => setExamCritical(event.target.checked)}
            />
            <span className="min-w-0 break-words">
              {t("wiki.draft.examCritical")}
            </span>
          </label>

          {error ? (
            <ErrorState
              id="wiki-draft-error"
              message={error}
              testId="wiki-draft-error"
            />
          ) : null}
          {savedDraftId ? (
            <Notice
              variant="warning"
              role="status"
              testId="wiki-draft-saved"
            >
              {t("wiki.draft.savedDraft")}{" "}
              <Link
                to={`/wiki/${encodeURIComponent(savedDraftId)}`}
                className="rounded-sm font-bold text-foreground underline underline-offset-4 hover:no-underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
                onClick={() => onOpenChange(false)}
              >
                {t("wiki.draft.openSavedDraft")}
              </Link>
            </Notice>
          ) : null}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              data-testid="wiki-draft-cancel"
              onClick={() => onOpenChange(false)}
              disabled={drafting}
            >
              {t("common.cancel")}
            </Button>
            <Button
              type="submit"
              data-testid="wiki-draft-submit"
              disabled={drafting}
              aria-busy={drafting}
            >
              {drafting ? t("wiki.draft.submitting") : t("wiki.draft.submit")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
