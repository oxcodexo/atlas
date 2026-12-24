import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ShieldAlert } from "lucide-react";

import {
  updateSourceMetadata,
  type Source,
  type SourceCourse,
  type SourceKind,
  type SourceSensitivity,
  type UpdateSourceMetadataInput,
} from "../api";
import { translateApiError } from "../errors";
import {
  COURSE_CODES,
  KINDS,
  SENSITIVITIES,
  courseDescription,
  kindLabel,
  sensitivityLabel,
} from "../sources";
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

type SensitivityTransition = "tighten" | "stay-local" | "loosen";

const SENSITIVITY_CONSEQUENCE_KEYS: Record<SensitivityTransition, string> = {
  tighten: "sources.metadataSensitivityTighten",
  "stay-local": "sources.metadataSensitivityStayLocal",
  loosen: "sources.metadataSensitivityLoosen",
};

function sensitivityTransition(
  from: SourceSensitivity,
  to: SourceSensitivity,
): SensitivityTransition | null {
  if (from === to) {
    return null;
  }
  if (from === "course") {
    return "tighten";
  }
  if (to === "course") {
    return "loosen";
  }
  return "stay-local";
}

export function EditSourceMetadataDialog({
  source,
  open,
  onOpenChange,
  onUpdated,
}: {
  source: Source;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onUpdated: () => void | Promise<void>;
}) {
  const { t } = useTranslation();
  const [title, setTitle] = useState(source.title);
  const [course, setCourse] = useState<SourceCourse>(source.course);
  const [kind, setKind] = useState<SourceKind>(source.kind);
  const [sensitivity, setSensitivity] = useState<SourceSensitivity>(
    source.sensitivity,
  );
  const [acknowledged, setAcknowledged] = useState(false);
  const [pending, setPending] = useState(false);
  const pendingRef = useRef(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    setTitle(source.title);
    setCourse(source.course);
    setKind(source.kind);
    setSensitivity(source.sensitivity);
    setAcknowledged(false);
    setError(null);
  }, [
    open,
    source.id,
    source.course,
    source.kind,
    source.sensitivity,
    source.title,
  ]);

  const transition = sensitivityTransition(source.sensitivity, sensitivity);
  const sensitivityChanged = transition !== null;
  const courseChanged = course !== source.course;

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingRef.current) {
      return;
    }
    const cleaned = title.trim();
    if (!cleaned || cleaned.length > 300) {
      setError(t("source.invalid_title"));
      return;
    }
    if (sensitivityChanged && !acknowledged) {
      setError(t("source.sensitivity_ack_required"));
      return;
    }
    pendingRef.current = true;
    setPending(true);
    setError(null);
    try {
      const input: UpdateSourceMetadataInput = {
        title: cleaned,
        course,
        kind,
        sensitivity,
      };
      if (sensitivityChanged) {
        input.sensitivity_acknowledged = true;
      }
      await updateSourceMetadata(source.id, input);
      await onUpdated();
      onOpenChange(false);
    } catch (caught) {
      setError(translateApiError(caught, t, "sources.metadataUpdateFailed"));
    } finally {
      pendingRef.current = false;
      setPending(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!pending) {
          onOpenChange(next);
        }
      }}
    >
      <DialogContent
        closeLabel={t("common.close")}
        data-testid="edit-metadata-dialog"
      >
        <DialogHeader className="pr-8">
          <DialogTitle>{t("sources.metadataTitle")}</DialogTitle>
          <DialogDescription>{t("sources.metadataLead")}</DialogDescription>
        </DialogHeader>

        <form className="grid gap-4" onSubmit={(event) => void handleSubmit(event)}>
          <div className="grid gap-1.5">
            <Label htmlFor="metadata-title">{t("sources.titleLabel")}</Label>
            <Input
              id="metadata-title"
              data-testid="metadata-title"
              value={title}
              maxLength={300}
              required
              autoFocus
              onChange={(event) => {
                setTitle(event.target.value);
                setError(null);
              }}
            />
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="metadata-course">{t("sources.course")}</Label>
            <NativeSelect
              id="metadata-course"
              data-testid="metadata-course"
              value={course}
              onChange={(event) => {
                setCourse(event.target.value as SourceCourse);
                setError(null);
              }}
            >
              {COURSE_CODES.map((option) => (
                <option key={option} value={option}>
                  {courseDescription(t, option)}
                </option>
              ))}
            </NativeSelect>
            {courseChanged ? (
              <p
                className="m-0 text-xs leading-relaxed text-muted-foreground"
                data-testid="metadata-course-note"
              >
                {t("sources.metadataCourseNote")}
              </p>
            ) : null}
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="metadata-kind">{t("sources.kind")}</Label>
            <NativeSelect
              id="metadata-kind"
              data-testid="metadata-kind"
              value={kind}
              onChange={(event) => {
                setKind(event.target.value as SourceKind);
                setError(null);
              }}
            >
              {KINDS.map((option) => (
                <option key={option} value={option}>
                  {kindLabel(t, option)}
                </option>
              ))}
            </NativeSelect>
          </div>

          <div className="grid gap-1.5">
            <Label htmlFor="metadata-sensitivity">
              {t("sources.sensitivity")}
            </Label>
            <NativeSelect
              id="metadata-sensitivity"
              data-testid="metadata-sensitivity"
              value={sensitivity}
              onChange={(event) => {
                const next = event.target.value as SourceSensitivity;
                setSensitivity(next);
                if (next === source.sensitivity) {
                  setAcknowledged(false);
                }
                setError(null);
              }}
            >
              {SENSITIVITIES.map((option) => (
                <option key={option} value={option}>
                  {sensitivityLabel(t, option)}
                </option>
              ))}
            </NativeSelect>
          </div>

          {sensitivityChanged ? (
            <div
              className="grid gap-2 rounded-lg border border-warning/50 bg-warning-soft/60 p-3 text-sm text-foreground"
              data-testid="metadata-sensitivity-warning"
            >
              <p className="m-0 flex items-center gap-2 font-semibold">
                <ShieldAlert
                  className="size-4 shrink-0 text-warning"
                  aria-hidden="true"
                />
                {t("sources.metadataSensitivityTitle")}
              </p>
              <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                {t("sources.metadataSensitivityBoundary")}
              </p>
              <p className="m-0 text-xs leading-relaxed text-muted-foreground">
                {transition ? t(SENSITIVITY_CONSEQUENCE_KEYS[transition]) : null}
              </p>
              <label className="flex items-start gap-2 text-xs font-medium text-foreground">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-primary"
                  data-testid="metadata-sensitivity-confirm"
                  checked={acknowledged}
                  onChange={(event) => {
                    setAcknowledged(event.target.checked);
                    setError(null);
                  }}
                />
                <span>{t("sources.metadataSensitivityAck")}</span>
              </label>
            </div>
          ) : null}

          {error ? (
            <p
              className="m-0 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive"
              role="alert"
              data-testid="metadata-dialog-error"
            >
              {error}
            </p>
          ) : null}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              data-testid="metadata-cancel"
              onClick={() => onOpenChange(false)}
              disabled={pending}
            >
              {t("sources.metadataCancel")}
            </Button>
            <Button
              type="submit"
              data-testid="metadata-save"
              disabled={pending}
              aria-busy={pending}
            >
              {pending ? t("sources.metadataSaving") : t("sources.metadataSave")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
