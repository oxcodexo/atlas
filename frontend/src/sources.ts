import type { TFunction } from "i18next";

import { hasTranslation } from "./i18n";
import type {
  SourceCourse,
  SourceFormat,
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

export const FORMATS: SourceFormat[] = ["pdf", "docx", "pptx", "image", "other"];

export const SENSITIVITIES: SourceSensitivity[] = [
  "course",
  "personal",
  "restricted",
];

export const SOURCE_STATUSES: SourceStatus[] = [
  "queued",
  "processing",
  "ready",
  "failed",
  "superseded",
  "archived",
];

export const SOURCE_STATUS_CLASS: Record<SourceStatus, string> = {
  queued: "pending",
  processing: "pending",
  ready: "ok",
  failed: "down",
  superseded: "neutral",
  archived: "neutral",
};

export const SENSITIVITY_CLASS: Record<SourceSensitivity, string> = {
  course: "neutral",
  personal: "pending",
  restricted: "down",
};

export function isSourceInFlight(status: SourceStatus): boolean {
  return status === "queued" || status === "processing";
}

function courseLabel(course: SourceCourse): string {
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

export function formatLabel(t: TFunction, format: SourceFormat): string {
  return t(`source.format.${format}`);
}

export function sensitivityLabel(
  t: TFunction,
  sensitivity: SourceSensitivity,
): string {
  return t(`source.sensitivity.${sensitivity}`);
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

export type SourceBadgeVariant =
  | "default"
  | "secondary"
  | "outline"
  | "muted"
  | "destructive"
  | "success"
  | "warning";

export function sourceStatusBadgeVariant(
  status: SourceStatus,
): SourceBadgeVariant {
  switch (status) {
    case "ready":
      return "success";
    case "failed":
      return "destructive";
    case "queued":
    case "processing":
      return "warning";
    case "archived":
    case "superseded":
      return "muted";
  }
}

export function sensitivityBadgeVariant(
  sensitivity: SourceSensitivity,
): SourceBadgeVariant {
  switch (sensitivity) {
    case "course":
      return "secondary";
    case "personal":
      return "warning";
    case "restricted":
      return "destructive";
  }
}
