import type { TFunction } from "i18next";

export function intlLocale(language: string): string {
  return language.startsWith("fr") ? "fr-FR" : "en-US";
}

export function formatDate(value: string | Date, language: string): string {
  return new Intl.DateTimeFormat(intlLocale(language), {
    dateStyle: "long",
    timeStyle: "medium",
  }).format(new Date(value));
}

export function formatNumber(value: number, language: string): string {
  return new Intl.NumberFormat(intlLocale(language)).format(value);
}

export function formatPercent(value: number, language: string): string {
  return new Intl.NumberFormat(intlLocale(language), {
    style: "percent",
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatDuration(totalSeconds: number): string {
  const seconds = Math.max(0, Math.round(totalSeconds));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = seconds % 60;
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(
      remainder,
    ).padStart(2, "0")}`;
  }
  return `${minutes}:${String(remainder).padStart(2, "0")}`;
}

function formatDecimal(value: number, language: string): string {
  return new Intl.NumberFormat(intlLocale(language), {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(value);
}

export function formatBytes(
  size: number,
  language: string,
  t: TFunction,
): string {
  if (size < 1024) {
    return t("units.bytes", { value: formatNumber(size, language) });
  }
  if (size < 1024 * 1024) {
    return t("units.kilobytes", {
      value: formatDecimal(size / 1024, language),
    });
  }
  if (size < 1024 * 1024 * 1024) {
    return t("units.megabytes", {
      value: formatDecimal(size / (1024 * 1024), language),
    });
  }
  return t("units.gigabytes", {
    value: formatDecimal(size / (1024 * 1024 * 1024), language),
  });
}
