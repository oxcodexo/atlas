import type { TFunction } from "i18next";

import type { BadgeProps } from "./components/ui/badge";
import type { WikiOrigin, WikiPageType, WikiStatus } from "./api";

export const WIKI_SEARCH_URL_KEYS = ["q", "course", "kind", "format"] as const;
export const WIKI_SEARCH_ONLY_KEYS = ["kind", "format"] as const;
export const WIKI_BROWSE_ONLY_KEYS = ["type", "status"] as const;

export type WikiFilterKey =
  | "course"
  | "kind"
  | "format"
  | "type"
  | "status";

export const WIKI_TYPES: WikiPageType[] = [
  "concept",
  "source",
  "synthesis",
  "report",
  "note",
];

export const WIKI_DELETABLE_TYPES: WikiPageType[] = [
  "note",
  "concept",
  "synthesis",
  "report",
];

export function isDeletableWikiPageType(type: WikiPageType): boolean {
  return WIKI_DELETABLE_TYPES.includes(type);
}

export const WIKI_ORIGINS: WikiOrigin[] = [
  "official",
  "external",
  "student",
  "ai",
  "mixed",
];

export const WIKI_STATUSES: WikiStatus[] = [
  "draft",
  "approved",
  "deprecated",
  "withdrawn",
];

export function splitList(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export const WIKI_STATUS_CLASS: Record<WikiStatus, string> = {
  draft: "pending",
  approved: "ok",
  deprecated: "neutral",
  withdrawn: "down",
};

export const WIKI_ORIGIN_CLASS: Record<WikiOrigin, string> = {
  official: "ok",
  external: "pending",
  student: "neutral",
  ai: "pending",
  mixed: "neutral",
};

export function typeLabel(t: TFunction, type: WikiPageType): string {
  return t(`wiki.type.${type}`);
}

export function originLabel(t: TFunction, origin: WikiOrigin): string {
  return t(`wiki.origin.${origin}`);
}

export function statusLabel(t: TFunction, status: WikiStatus): string {
  return t(`wiki.status.${status}`);
}

type WikiBadgeVariant = NonNullable<BadgeProps["variant"]>;

export function statusBadgeVariant(status: WikiStatus): WikiBadgeVariant {
  switch (status) {
    case "approved":
      return "success";
    case "draft":
      return "warning";
    case "deprecated":
      return "muted";
    case "withdrawn":
      return "destructive";
  }
}

export function originBadgeVariant(origin: WikiOrigin): WikiBadgeVariant {
  switch (origin) {
    case "official":
      return "success";
    case "external":
      return "warning";
    case "student":
      return "secondary";
    case "ai":
      return "warning";
    case "mixed":
      return "muted";
  }
}

export function translateLintCode(t: TFunction, code: string): string {
  const key = `wiki.lint.code.${code.replace(/^wiki\.lint\./, "")}`;
  const translated = t(key);
  return translated === key ? code : translated;
}
