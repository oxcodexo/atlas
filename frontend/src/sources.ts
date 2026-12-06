import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { hasTranslation } from "./i18n";
import type {
  SourceCourse,
  SourceKind,
  SourceSensitivity,
  SourceStatus,
} from "./api";

export const COURSE_CODES: SourceCourse[] = [
  "ada",
  "euler",
  "turing",
  "codd",
  "shannon",
  "berners",
];

export const KINDS: SourceKind[] = ["slides", "td", "exam", "external", "notes"];

export const SENSITIVITIES: SourceSensitivity[] = [
  "course",
  "personal",
  "restricted",
];

export const SOURCE_STATUS_CLASS: Record<SourceStatus, string> = {
  queued: "pending",
  processing: "pending",
  ready: "ok",
  failed: "down",
  superseded: "neutral",
  archived: "neutral",
};

export function isSourceInFlight(status: SourceStatus): boolean {
  return status === "queued" || status === "processing";
}

export function courseLabel(course: SourceCourse): string {
  return course.toUpperCase();
}

export function courseTitle(t: TFunction, course: SourceCourse): string {
  return t(`courses.${course}.title`);
}

export function courseDescription(t: TFunction, course: SourceCourse): string {
  return `${courseLabel(course)} — ${courseTitle(t, course)}`;
}

export function kindLabel(t: TFunction, kind: SourceKind): string {
  return t(`source.kind.${kind}`);
}

export function sensitivityLabel(
  t: TFunction,
  sensitivity: SourceSensitivity,
): string {
  return t(`source.sensitivity.${sensitivity}`);
}

export function sensitivityDescription(
  t: TFunction,
  sensitivity: SourceSensitivity,
): string {
  return t(`source.sensitivity.description.${sensitivity}`);
}

export function statusLabel(t: TFunction, status: SourceStatus): string {
  return t(`source.status.${status}`);
}

export function jobStatusLabel(t: TFunction, status: string): string {
  const key = `job.status.${status}`;
  return hasTranslation(key) ? t(key) : status;
}

export function stageLabel(t: TFunction, stage: string | null): string {
  if (!stage) {
    return "";
  }
  const key = `source.stage.${stage}`;
  return hasTranslation(key) ? t(key) : stage;
}

export function engineLabel(t: TFunction, engine: string): string {
  const key = `source.engine.${engine}`;
  return hasTranslation(key) ? t(key) : engine;
}

export function blockKindLabel(t: TFunction, kind: string): string {
  const key = `viewer.blockKind.${kind}`;
  return hasTranslation(key) ? t(key) : kind;
}

export function useSourceLabels() {
  const { t } = useTranslation();
  return {
    courseLabel,
    courseTitle: (course: SourceCourse) => courseTitle(t, course),
    courseDescription: (course: SourceCourse) => courseDescription(t, course),
    kindLabel: (kind: SourceKind) => kindLabel(t, kind),
    sensitivityLabel: (sensitivity: SourceSensitivity) =>
      sensitivityLabel(t, sensitivity),
    sensitivityDescription: (sensitivity: SourceSensitivity) =>
      sensitivityDescription(t, sensitivity),
    statusLabel: (status: SourceStatus) => statusLabel(t, status),
    jobStatusLabel: (status: string) => jobStatusLabel(t, status),
    stageLabel: (stage: string | null) => stageLabel(t, stage),
    engineLabel: (engine: string) => engineLabel(t, engine),
    blockKindLabel: (kind: string) => blockKindLabel(t, kind),
  };
}
