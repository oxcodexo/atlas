import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "../auth";
import { translateApiError } from "../errors";
import { SUPPORTED_LANGUAGES, type Language } from "../i18n";

const LANGUAGE_LABEL_KEYS: Record<Language, string> = {
  en: "settings.english",
  fr: "settings.french",
};

export function SettingsPage() {
  const { t } = useTranslation();
  const { user, updateLanguage } = useAuth();
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleLanguageChange(language: Language) {
    if (user?.language === language) {
      return;
    }
    setSaving(true);
    setSaved(false);
    setError(null);
    try {
      await updateLanguage(language);
      setSaved(true);
    } catch (caught) {
      setError(translateApiError(caught, t, "settings.saveFailed"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("settings.eyebrow")}</p>
          <h1>{t("settings.title")}</h1>
          <p className="muted">{t("settings.lead")}</p>
        </div>
      </header>

      <article className="panel">
        <h2>{t("settings.profile")}</h2>
        <dl className="service-meta">
          <dt>{t("settings.account")}</dt>
          <dd>{user?.username}</dd>
        </dl>

        <h3>{t("settings.language")}</h3>
        <p className="muted">{t("settings.languageHint")}</p>
        <div className="language-options" role="group" aria-label={t("settings.language")}>
          {SUPPORTED_LANGUAGES.map((language) => (
            <label key={language} className="inline-check">
              <input
                type="radio"
                name="language"
                value={language}
                checked={user?.language === language}
                onChange={() => void handleLanguageChange(language)}
                disabled={saving}
              />
              {t(LANGUAGE_LABEL_KEYS[language])}
            </label>
          ))}
        </div>
        {saving ? <p className="muted">{t("settings.saving")}</p> : null}
        {saved ? (
          <p className="muted" role="status" data-testid="settings-saved">
            {t("settings.saved")}
          </p>
        ) : null}
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
      </article>
    </section>
  );
}
