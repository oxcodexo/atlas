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
