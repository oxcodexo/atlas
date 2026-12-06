import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./locales/en.json";
import fr from "./locales/fr.json";

export const SUPPORTED_LANGUAGES = ["en", "fr"] as const;
export type Language = (typeof SUPPORTED_LANGUAGES)[number];

const LANGUAGE_STORAGE: Record<string, Language> = {
  en: "en",
  fr: "fr",
  "en-US": "en",
  "fr-FR": "fr",
};

export function isSupportedLanguage(value: string): value is Language {
  return value === "en" || value === "fr";
}

export function hasTranslation(key: string): boolean {
  return i18n.exists(key);
}

export function languageFor(value: string): Language {
  return LANGUAGE_STORAGE[value] ?? "en";
}

function applyDocumentLanguage(language: string): void {
  const active = languageFor(language);
  document.documentElement.lang = active;
  document.title = i18n.t("app.title");
}

i18n.on("languageChanged", applyDocumentLanguage);
i18n.on("initialized", () => applyDocumentLanguage(i18n.language));

void i18n
  .use(initReactI18next)
  .init({
    resources: {
      en: { translation: en },
      fr: { translation: fr },
    },
    lng: "en",
    fallbackLng: "en",
    supportedLngs: [...SUPPORTED_LANGUAGES],
    keySeparator: false,
    interpolation: { escapeValue: false },
    returnNull: false,
  })
  .then(() => applyDocumentLanguage(i18n.language));

export default i18n;
