import type { TFunction } from "i18next";

import { ApiError } from "./api";
import { hasTranslation } from "./i18n";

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

export function translateCode(
  code: string | null | undefined,
  params: Record<string, unknown>,
  fallback: string,
  t: TFunction,
): string {
  if (!code || !hasTranslation(code)) {
    return fallback;
  }
  const translated = t(code, params);
  return typeof translated === "string" ? translated : fallback;
}

export function translateApiError(
  error: unknown,
  t: TFunction,
  fallbackKey = "errors.unknown",
): string {
  if (!(error instanceof ApiError)) {
    return t(fallbackKey);
  }
  if (hasTranslation(error.code)) {
    const translated = t(error.code, interpolationParams(error.details));
    if (typeof translated === "string") {
      return translated;
    }
  }
  return error.message || t("errors.requestFailed");
}
