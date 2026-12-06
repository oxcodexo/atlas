import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  ApiError,
  getSettings,
  resetIngestionSettings,
  saveIngestionSettings,
  type IngestionSettingsUpdate,
  type RuntimeSetting,
  type SettingsSnapshot,
} from "../api";
import { useAuth } from "../auth";
import { translateApiError, translateCode } from "../errors";
import { formatNumber } from "../format";
import { SUPPORTED_LANGUAGES, type Language } from "../i18n";

const LANGUAGE_LABEL_KEYS: Record<Language, string> = {
  en: "settings.english",
  fr: "settings.french",
};

interface IngestionDraft {
  formula_enrichment: boolean;
  llamaparse_fallback_enabled: boolean;
  quality_threshold: string;
}

interface FieldError {
  code: string;
  message: string;
  params?: Record<string, unknown>;
}

type FieldErrors = Record<string, FieldError>;

function draftFromSnapshot(snapshot: SettingsSnapshot): IngestionDraft {
  return {
    formula_enrichment: snapshot.ingestion.formula_enrichment.effective,
    llamaparse_fallback_enabled:
      snapshot.ingestion.llamaparse_fallback_enabled.effective,
    quality_threshold: String(
      snapshot.ingestion.quality_threshold.effective,
    ),
  };
}

function thresholdBounds(snapshot: SettingsSnapshot): {
  minimum: number;
  maximum: number;
} {
  const constraints = snapshot.ingestion.quality_threshold.constraints;
  return constraints.type === "number"
    ? { minimum: constraints.minimum, maximum: constraints.maximum }
    : { minimum: 0, maximum: 1 };
}

function parseDraft(
  snapshot: SettingsSnapshot,
  draft: IngestionDraft,
): IngestionSettingsUpdate | null {
  const raw = draft.quality_threshold.trim();
  if (raw === "") {
    return null;
  }
  const threshold = Number(raw);
  const { minimum, maximum } = thresholdBounds(snapshot);
  if (!Number.isFinite(threshold) || threshold < minimum || threshold > maximum) {
    return null;
  }
  return {
    formula_enrichment: draft.formula_enrichment,
    llamaparse_fallback_enabled: draft.llamaparse_fallback_enabled,
    quality_threshold: threshold,
  };
}

function isDirty(snapshot: SettingsSnapshot, draft: IngestionDraft): boolean {
  const parsed = parseDraft(snapshot, draft);
  if (parsed === null) {
    return true;
  }
  return (
    parsed.formula_enrichment !==
      snapshot.ingestion.formula_enrichment.effective ||
    parsed.llamaparse_fallback_enabled !==
      snapshot.ingestion.llamaparse_fallback_enabled.effective ||
    parsed.quality_threshold !== snapshot.ingestion.quality_threshold.effective
  );
}

function SettingMeta<T extends boolean | number>({
  name,
  setting,
}: {
  name: string;
  setting: RuntimeSetting<T>;
}) {
  const { t, i18n } = useTranslation();

  function display(value: T): string {
    return setting.constraints.type === "boolean"
      ? t(value ? "settings.ingestion.enabled" : "settings.ingestion.disabled")
      : formatNumber(value as number, i18n.language);
  }

  return (
    <dl className="service-meta settings-meta">
      <dt>{t("settings.ingestion.effective")}</dt>
      <dd data-testid={`ingestion-effective-${name}`}>{display(setting.effective)}</dd>
      <dt>{t("settings.ingestion.default")}</dt>
      <dd data-testid={`ingestion-default-${name}`}>{display(setting.default)}</dd>
      <dt>{t("settings.ingestion.resetValue")}</dt>
      <dd data-testid={`ingestion-reset-value-${name}`}>
        {display(setting.reset_value)}
      </dd>
      <dt>{t("settings.ingestion.source")}</dt>
      <dd data-testid={`ingestion-source-${name}`}>
        {t(`settings.ingestion.source.${setting.source}`)}
      </dd>
    </dl>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  const { user, updateLanguage } = useAuth();
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [snapshot, setSnapshot] = useState<SettingsSnapshot | null>(null);
  const [draft, setDraft] = useState<IngestionDraft | null>(null);
  const [loading, setLoading] = useState(true);
  const [savingIngestion, setSavingIngestion] = useState(false);
  const [resettingIngestion, setResettingIngestion] = useState(false);
  const [ingestionError, setIngestionError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [notice, setNotice] = useState<"saved" | "reset" | null>(null);

  useEffect(() => {
    let cancelled = false;
    getSettings()
      .then((body) => {
        if (!cancelled) {
          setSnapshot(body);
          setDraft(draftFromSnapshot(body));
        }
      })
      .catch((caught) => {
        if (!cancelled) {
          setIngestionError(
            translateApiError(caught, t, "settings.ingestion.loadFailed"),
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
    // Load once for the page; switching language keeps the current draft.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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

  function updateDraft(patch: Partial<IngestionDraft>) {
    setDraft((current) => (current === null ? current : { ...current, ...patch }));
    setNotice(null);
    setIngestionError(null);
    setFieldErrors({});
  }

  async function handleIngestionSave(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (draft === null || snapshot === null) {
      return;
    }
    const values = parseDraft(snapshot, draft);
    if (values === null) {
      const { minimum, maximum } = thresholdBounds(snapshot);
      setFieldErrors({
        quality_threshold: {
          code: "settings.field.number",
          message: "Expected a number between 0 and 1.",
          params: { minimum, maximum },
        },
      });
      return;
    }

    setSavingIngestion(true);
    setIngestionError(null);
    setFieldErrors({});
    setNotice(null);
    try {
      const body = await saveIngestionSettings(values);
      setSnapshot(body);
      setDraft(draftFromSnapshot(body));
      setNotice("saved");
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === "settings.invalid") {
        const fields = caught.details.fields;
        if (fields && typeof fields === "object") {
          setFieldErrors(fields as FieldErrors);
        }
      }
      setIngestionError(
        translateApiError(caught, t, "settings.ingestion.saveFailed"),
      );
    } finally {
      setSavingIngestion(false);
    }
  }

  async function handleIngestionReset() {
    setResettingIngestion(true);
    setIngestionError(null);
    setFieldErrors({});
    setNotice(null);
    try {
      const body = await resetIngestionSettings();
      setSnapshot(body);
      setDraft(draftFromSnapshot(body));
      setNotice("reset");
    } catch (caught) {
      setIngestionError(
        translateApiError(caught, t, "settings.ingestion.resetFailed"),
      );
    } finally {
      setResettingIngestion(false);
    }
  }

  function renderFieldError(name: string) {
    const fieldError = fieldErrors[name];
    if (!fieldError) {
      return null;
    }
    return (
      <p className="form-error" role="alert">
        {translateCode(
          fieldError.code,
          fieldError.params,
          fieldError.message,
          t,
        )}
      </p>
    );
  }

  const dirty =
    snapshot !== null && draft !== null && isDirty(snapshot, draft);
  const bounds =
    snapshot === null ? { minimum: 0, maximum: 1 } : thresholdBounds(snapshot);
  const ingestion = snapshot?.ingestion;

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

      <article className="panel" data-testid="settings-ingestion">
        <h2>{t("settings.ingestion.title")}</h2>
        <p className="muted">{t("settings.ingestion.lead")}</p>

        {loading ? (
          <p className="muted">{t("settings.ingestion.loading")}</p>
        ) : null}
        {ingestionError ? (
          <p className="form-error" role="alert">
            {ingestionError}
          </p>
        ) : null}

        {ingestion && draft ? (
          <form className="ingestion-form" onSubmit={(event) => void handleIngestionSave(event)}>
            <div className="setting-row">
              <label className="inline-check">
                <input
                  type="checkbox"
                  data-testid="ingestion-formula-enrichment"
                  checked={draft.formula_enrichment}
                  onChange={(event) =>
                    updateDraft({ formula_enrichment: event.target.checked })
                  }
                />
                {t("settings.ingestion.formulaEnrichment")}
              </label>
              <p className="muted">{t("settings.ingestion.formulaEnrichmentHint")}</p>
              {renderFieldError("formula_enrichment")}
              <SettingMeta
                name="formula_enrichment"
                setting={ingestion.formula_enrichment}
              />
            </div>

            <div className="setting-row">
              <label className="inline-check">
                <input
                  type="checkbox"
                  data-testid="ingestion-llamaparse-fallback-enabled"
                  checked={draft.llamaparse_fallback_enabled}
                  onChange={(event) =>
                    updateDraft({
                      llamaparse_fallback_enabled: event.target.checked,
                    })
                  }
                />
                {t("settings.ingestion.llamaparseFallback")}
              </label>
              <p className="muted">{t("settings.ingestion.llamaparseFallbackHint")}</p>
              {renderFieldError("llamaparse_fallback_enabled")}
              <SettingMeta
                name="llamaparse_fallback_enabled"
                setting={ingestion.llamaparse_fallback_enabled}
              />
            </div>

            <div className="setting-row">
              <label htmlFor="ingestion-quality-threshold">
                {t("settings.ingestion.qualityThreshold")}
              </label>
              <p className="muted">{t("settings.ingestion.qualityThresholdHint")}</p>
              <input
                id="ingestion-quality-threshold"
                type="number"
                min={bounds.minimum}
                max={bounds.maximum}
                step={0.01}
                data-testid="ingestion-quality-threshold"
                value={draft.quality_threshold}
                onChange={(event) =>
                  updateDraft({ quality_threshold: event.target.value })
                }
              />
              {renderFieldError("quality_threshold")}
              <SettingMeta
                name="quality_threshold"
                setting={ingestion.quality_threshold}
              />
            </div>

            <p className="muted">{t("settings.ingestion.explanation")}</p>
            {dirty ? (
              <p className="muted" data-testid="ingestion-dirty">
                {t("settings.ingestion.unsaved")}
              </p>
            ) : null}
            {notice === "saved" ? (
              <p className="muted" role="status" data-testid="ingestion-saved">
                {t("settings.ingestion.saved")}
              </p>
            ) : null}
            {notice === "reset" ? (
              <p className="muted" role="status" data-testid="ingestion-reset-done">
                {t("settings.ingestion.resetDone")}
              </p>
            ) : null}

            <div className="form-actions">
              <button
                type="submit"
                className="primary"
                data-testid="ingestion-save"
                disabled={!dirty || savingIngestion || resettingIngestion}
              >
                {savingIngestion
                  ? t("settings.ingestion.saving")
                  : t("settings.ingestion.save")}
              </button>
              <button
                type="button"
                className="ghost"
                data-testid="ingestion-reset"
                onClick={() => void handleIngestionReset()}
                // Invalid stored overrides are ignored by the resolver and are
                // not visible as a database source, so Reset stays available to
                // let the student remove rows they cannot otherwise see.
                disabled={savingIngestion || resettingIngestion}
              >
                {resettingIngestion
                  ? t("settings.ingestion.resetting")
                  : t("settings.ingestion.reset")}
              </button>
            </div>
            <p className="muted">{t("settings.ingestion.resetHint")}</p>
          </form>
        ) : null}
      </article>
    </section>
  );
}
