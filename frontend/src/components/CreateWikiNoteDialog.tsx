import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";

import { createWikiNote, type SourceCourse } from "../api";
import { translateApiError } from "../errors";
import { COURSE_CODES, courseDescription } from "../sources";
import { splitList } from "../wiki";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input, Textarea } from "./ui/input";
import { Label } from "./ui/label";
import { NativeSelect } from "./ui/native-select";
import { ErrorState } from "./ui/state";

export function CreateWikiNoteDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [course, setCourse] = useState<SourceCourse>("ada");
  const [tags, setTags] = useState("");
  const [concepts, setConcepts] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pendingRef = useRef(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    setTitle("");
    setBody("");
    setCourse("ada");
    setTags("");
    setConcepts("");
    setError(null);
  }, [open]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingRef.current) {
      return;
    }
    const cleanedTitle = title.trim();
    if (!cleanedTitle) {
      setError(t("wiki.create.titleRequired"));
      return;
    }
    pendingRef.current = true;
    setCreating(true);
    setError(null);
    try {
      const response = await createWikiNote({
        course,
        title: cleanedTitle,
        body,
        tags: splitList(tags),
        concepts: splitList(concepts),
      });
      onOpenChange(false);
      navigate(`/wiki/${encodeURIComponent(response.page.id)}`);
    } catch (caught) {
      setError(translateApiError(caught, t, "wiki.create.failed"));
    } finally {
      pendingRef.current = false;
      setCreating(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!creating) {
          onOpenChange(next);
        }
      }}
    >
      <DialogContent
        closeLabel={t("common.close")}
        data-testid="wiki-create"
        className="max-h-[calc(100vh-2rem)] max-w-xl overflow-y-auto"
      >
        <DialogHeader className="pr-8">
          <DialogTitle>{t("wiki.create.title")}</DialogTitle>
          <DialogDescription>{t("wiki.create.lead")}</DialogDescription>
        </DialogHeader>

        <form className="grid gap-4" onSubmit={(event) => void handleSubmit(event)}>
          <div className="grid gap-1.5">
            <Label htmlFor="wiki-create-course">{t("wiki.create.course")}</Label>
            <NativeSelect
              id="wiki-create-course"
              data-testid="wiki-create-course"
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
            <Label htmlFor="wiki-create-title">{t("wiki.create.noteTitle")}</Label>
            <Input
              id="wiki-create-title"
              data-testid="wiki-title"
              type="text"
              maxLength={300}
              value={title}
              placeholder={t("wiki.create.titlePlaceholder")}
              autoFocus
              onChange={(event) => {
                setTitle(event.target.value);
                setError(null);
              }}
            />
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="wiki-create-body">{t("wiki.create.body")}</Label>
            <Textarea
              id="wiki-create-body"
              data-testid="wiki-body"
              rows={6}
              value={body}
              placeholder={t("wiki.create.bodyPlaceholder")}
              onChange={(event) => setBody(event.target.value)}
            />
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="wiki-create-tags">{t("wiki.create.tags")}</Label>
            <Input
              id="wiki-create-tags"
              data-testid="wiki-create-tags"
              type="text"
              value={tags}
              placeholder="python, recursion"
              onChange={(event) => setTags(event.target.value)}
            />
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="wiki-create-concepts">
              {t("wiki.create.concepts")}
            </Label>
            <Input
              id="wiki-create-concepts"
              data-testid="wiki-create-concepts"
              type="text"
              value={concepts}
              placeholder="ada.concept.recursion"
              onChange={(event) => setConcepts(event.target.value)}
            />
          </div>

          {error ? <ErrorState message={error} testId="wiki-create-error" /> : null}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              data-testid="wiki-create-cancel"
              onClick={() => onOpenChange(false)}
              disabled={creating}
            >
              {t("common.cancel")}
            </Button>
            <Button
              type="submit"
              data-testid="wiki-create-submit"
              disabled={creating}
              aria-busy={creating}
            >
              {creating ? t("wiki.create.submitting") : t("wiki.create.submit")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
