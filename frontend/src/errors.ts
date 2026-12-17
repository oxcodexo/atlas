import type { TFunction } from "i18next";

import { ApiError } from "./api";
import { formatNumber } from "./format";
import i18n, { hasTranslation } from "./i18n";

const UNRESOLVED_INTERPOLATION = /\{\{\s*[\w.-]+\s*\}\}/;

function interpolationParams(details: Record<string, unknown>): Record<string, unknown> {
  const params = { ...details };
  if (typeof params.retry_after_seconds === "number") {
    params.seconds = params.retry_after_seconds;
  }
  if (typeof params.max_bytes === "number") {
    params.megabytes = Math.floor(params.max_bytes / (1024 * 1024));
  }
  return params;
}

function localeParams(params: Record<string, unknown>): Record<string, unknown> {
  const localized: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(params)) {
    localized[key] =
      typeof value === "number" ? formatNumber(value, i18n.language) : value;
  }
  return localized;
}

function renderCode(
  code: string,
  params: Record<string, unknown>,
  t: TFunction,
): string | null {
  if (!hasTranslation(code)) {
    return null;
  }
  const translated = t(code, localeParams(params));
  if (typeof translated !== "string" || UNRESOLVED_INTERPOLATION.test(translated)) {
    return null;
  }
  return translated;
}

export function translateCode(
  code: string | null | undefined,
  params: Record<string, unknown> | null | undefined,
  fallback: string,
  t: TFunction,
): string {
  if (!code) {
    return fallback;
  }
  return renderCode(code, interpolationParams(params ?? {}), t) ?? fallback;
}

export function translateApiError(
  error: unknown,
  t: TFunction,
  fallbackKey = "errors.unknown",
): string {
  if (!(error instanceof ApiError)) {
    return t(fallbackKey);
  }
  const translated = renderCode(
    error.code,
    interpolationParams(error.details),
    t,
  );
  if (translated !== null) {
    return translated;
  }
  return error.message || t("errors.requestFailed");
}
