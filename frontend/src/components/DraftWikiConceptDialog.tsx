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
  const [savedDraftId, setSavedDraftId] = useState<string | null>(null);
  const pendingRef = useRef(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    setCourse("ada");
    setTopic("");
    setLanguage("auto");
    setExamCritical(false);
    setError(null);
    setSavedDraftId(null);
  }, [open]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingRef.current) {
      return;
    }
    const cleanedTopic = topic.trim();
    if (!cleanedTopic) {
      setError(t("wiki.draft.topicRequired"));
      return;
    }
    pendingRef.current = true;
    setDrafting(true);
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
        className="max-h-[calc(100vh-2rem)] max-w-xl overflow-y-auto"
      >
        <DialogHeader className="pr-8">
          <DialogTitle>{t("wiki.draft.title")}</DialogTitle>
          <DialogDescription>{t("wiki.draft.lead")}</DialogDescription>
        </DialogHeader>

        <form className="grid gap-4" onSubmit={(event) => void handleSubmit(event)}>
          <div className="grid gap-1.5">
            <Label htmlFor="wiki-draft-course">{t("wiki.draft.course")}</Label>
            <NativeSelect
              id="wiki-draft-course"
              data-testid="wiki-draft-course"
              value={course}
              onChange={(event) => {
                setCourse(event.target.value as SourceCourse);
                setError(null);
              }}
            >
              {COURSE_CODES.map((item) => (
                <option key={item} value={item}>
                  {courseDescription(t, item)}
                </option>
              ))}
            </NativeSelect>
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="wiki-draft-topic">{t("wiki.draft.topic")}</Label>
            <Input
              id="wiki-draft-topic"
              data-testid="wiki-draft-topic"
              type="text"
              maxLength={300}
              value={topic}
              placeholder={t("wiki.draft.topicPlaceholder")}
              autoFocus
              onChange={(event) => {
                setTopic(event.target.value);
                setError(null);
              }}
            />
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="wiki-draft-language">
              {t("wiki.draft.language")}
            </Label>
            <NativeSelect
              id="wiki-draft-language"
              data-testid="wiki-draft-language"
              value={language}
              onChange={(event) => {
                setLanguage(event.target.value as "auto" | "en" | "fr");
                setError(null);
              }}
            >
              <option value="auto">{t("wiki.draft.languageAuto")}</option>
              <option value="en">{t("wiki.draft.languageEn")}</option>
              <option value="fr">{t("wiki.draft.languageFr")}</option>
            </NativeSelect>
          </div>

          <label className="flex items-start gap-2 text-sm font-medium text-foreground">
            <input
              id="wiki-draft-exam-critical"
              type="checkbox"
              className="mt-0.5 size-4 shrink-0 accent-primary"
              data-testid="wiki-draft-exam-critical"
              checked={examCritical}
              onChange={(event) => setExamCritical(event.target.checked)}
            />
            <span>{t("wiki.draft.examCritical")}</span>
          </label>

          {error ? <ErrorState message={error} testId="wiki-draft-error" /> : null}
          {savedDraftId ? (
            <p
              className="m-0 rounded-md border border-warning/40 bg-warning-soft/60 px-3 py-2 text-sm text-foreground"
              data-testid="wiki-draft-saved"
            >
              {t("wiki.draft.savedDraft")}{" "}
              <Link
                to={`/wiki/${encodeURIComponent(savedDraftId)}`}
                className="font-semibold underline-offset-4 hover:underline"
                onClick={() => onOpenChange(false)}
              >
                {t("wiki.draft.openSavedDraft")}
              </Link>
            </p>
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
