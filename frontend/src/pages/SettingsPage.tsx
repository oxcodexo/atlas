import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Languages,
  RotateCcw,
  Save,
  SlidersHorizontal,
} from "lucide-react";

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
import {
  eyebrowClass,
  hintClass,
  mutedClass,
  sectionTitleClass,
} from "../lib/styles";
import { cn } from "../lib/utils";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Notice } from "../components/ui/notice";
import { ErrorState, LoadingState } from "../components/ui/state";
import { Switch } from "../components/ui/switch";

const LANGUAGE_LABEL_KEYS: Record<Language, string> = {
  en: "settings.english",
  fr: "settings.french",
};

const radioClass =
  "size-4 shrink-0 cursor-pointer rounded-full border-0 bg-transparent p-0 accent-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed";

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
    <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 rounded-lg border border-border bg-muted/30 p-3 text-xs sm:grid-cols-4">
      <div className="grid min-w-0 gap-0.5">
        <dt className="break-words text-muted-foreground">
          {t("settings.ingestion.effective")}
        </dt>
        <dd
          className="m-0 break-words font-semibold text-foreground"
          data-testid={`ingestion-effective-${name}`}
        >
          {display(setting.effective)}
        </dd>
      </div>
      <div className="grid min-w-0 gap-0.5">
        <dt className="break-words text-muted-foreground">
          {t("settings.ingestion.default")}
        </dt>
        <dd
          className="m-0 break-words font-semibold text-foreground"
          data-testid={`ingestion-default-${name}`}
        >
          {display(setting.default)}
        </dd>
      </div>
      <div className="grid min-w-0 gap-0.5">
        <dt className="break-words text-muted-foreground">
          {t("settings.ingestion.resetValue")}
        </dt>
        <dd
          className="m-0 break-words font-semibold text-foreground"
          data-testid={`ingestion-reset-value-${name}`}
        >
          {display(setting.reset_value)}
        </dd>
      </div>
      <div className="grid min-w-0 gap-0.5">
        <dt className="break-words text-muted-foreground">
          {t("settings.ingestion.source")}
        </dt>
        <dd
          className="m-0 break-words font-semibold text-foreground"
          data-testid={`ingestion-source-${name}`}
        >
          {t(`settings.ingestion.source.${setting.source}`)}
        </dd>
      </div>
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
  const thresholdRef = useRef<HTMLInputElement>(null);
  const formulaRef = useRef<HTMLButtonElement>(null);
  const fallbackRef = useRef<HTMLButtonElement>(null);

  const dirty =
    snapshot !== null && draft !== null && isDirty(snapshot, draft);

  useEffect(() => {
    if (!dirty) {
      return;
    }
    function handleBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [dirty]);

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

  function focusField(name: string) {
    if (name === "quality_threshold") {
      thresholdRef.current?.focus();
    } else if (name === "formula_enrichment") {
      formulaRef.current?.focus();
    } else if (name === "llamaparse_fallback_enabled") {
      fallbackRef.current?.focus();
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
          message: t("settings.field.number", { minimum, maximum }),
          params: { minimum, maximum },
        },
      });
      focusField("quality_threshold");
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
          const nextFields = fields as FieldErrors;
          setFieldErrors(nextFields);
          const firstInvalid = Object.keys(nextFields).find(
            (name) => name in nextFields,
          );
          if (firstInvalid) {
            focusField(firstInvalid);
          }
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
      <ErrorState
        id={`ingestion-field-error-${name}`}
        testId={`ingestion-field-error-${name}`}
        message={translateCode(
          fieldError.code,
          fieldError.params,
          fieldError.message,
          t,
        )}
      />
    );
  }

  const bounds =
    snapshot === null ? { minimum: 0, maximum: 1 } : thresholdBounds(snapshot);
  const ingestion = snapshot?.ingestion;

  return (
    <section className="grid min-w-0 grid-cols-1 gap-6">
      <header className="min-w-0 max-w-3xl space-y-2">
        <p className={eyebrowClass}>{t("settings.eyebrow")}</p>
        <h1 className="m-0 break-words text-3xl font-extrabold tracking-[-0.03em] text-foreground sm:text-4xl">
          {t("settings.title")}
        </h1>
        <p className={mutedClass}>{t("settings.lead")}</p>
      </header>

      <div className="grid min-w-0 grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.4fr)]">
        <Card className="grid min-w-0 grid-cols-1 content-start gap-4 p-5">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15">
              <Languages className="size-4" aria-hidden="true" />
            </span>
            <div className="min-w-0 space-y-1">
              <h2 className={sectionTitleClass}>{t("settings.profile")}</h2>
              <p className={hintClass}>{t("settings.languageHint")}</p>
            </div>
          </div>

          <dl className="m-0 grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-3 border-t border-border pt-3 text-xs">
            <dt className="text-muted-foreground">{t("settings.account")}</dt>
            <dd className="m-0 break-all text-right font-semibold text-foreground">
              {user?.username}
            </dd>
          </dl>

          <fieldset className="m-0 grid min-w-0 grid-cols-1 gap-2 border-0 p-0">
            <legend className="mb-2 p-0 text-sm font-semibold text-foreground">
              {t("settings.language")}
            </legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {SUPPORTED_LANGUAGES.map((language) => {
                const checked = user?.language === language;
                return (
                  <label
                    key={language}
                    className={cn(
                      "flex min-w-0 cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2.5 text-sm font-semibold transition-[color,background-color,border-color] has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2 has-[:focus-visible]:ring-offset-background",
                      checked
                        ? "border-primary bg-accent text-accent-foreground"
                        : "border-border bg-card text-foreground hover:border-primary/50 hover:bg-accent/50",
                      saving && "cursor-not-allowed opacity-70",
                    )}
                  >
                    <input
                      type="radio"
                      name="language"
                      value={language}
                      checked={checked}
                      onChange={() => void handleLanguageChange(language)}
                      disabled={saving}
                      className={radioClass}
                    />
                    <span className="min-w-0 truncate">
                      {t(LANGUAGE_LABEL_KEYS[language])}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>

          {saving ? (
            <p
              role="status"
              className="m-0 text-xs text-muted-foreground"
            >
              {t("settings.saving")}
            </p>
          ) : null}
          {saved ? (
            <Notice role="status" testId="settings-saved">
              {t("settings.saved")}
            </Notice>
          ) : null}
          {error ? <ErrorState message={error} testId="settings-error" /> : null}
        </Card>

        <Card
          className="grid min-w-0 grid-cols-1 content-start gap-4 p-5"
          data-testid="settings-ingestion"
        >
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15">
              <SlidersHorizontal className="size-4" aria-hidden="true" />
            </span>
            <div className="min-w-0 space-y-1">
              <h2 className={sectionTitleClass}>
                {t("settings.ingestion.title")}
              </h2>
              <p className={hintClass}>{t("settings.ingestion.lead")}</p>
            </div>
          </div>

          {loading ? (
            <LoadingState
              label={t("settings.ingestion.loading")}
              testId="settings-ingestion-loading"
            />
          ) : null}
          {ingestionError ? (
            <ErrorState
              message={ingestionError}
              testId="settings-ingestion-error"
            />
          ) : null}

          {ingestion && draft ? (
            <form
              className="grid min-w-0 grid-cols-1 gap-4"
              noValidate
              onSubmit={(event) => void handleIngestionSave(event)}
            >
              <div className="grid min-w-0 grid-cols-1 gap-3 rounded-lg border border-border bg-muted/20 p-4">
                <div className="flex items-start justify-between gap-4">
                  <div className="grid min-w-0 gap-1">
                    <Label
                      htmlFor="ingestion-formula-enrichment"
                      className="text-sm font-semibold"
                    >
                      {t("settings.ingestion.formulaEnrichment")}
                    </Label>
                    <p
                      id="ingestion-formula-enrichment-hint"
                      className={hintClass}
                    >
                      {t("settings.ingestion.formulaEnrichmentHint")}
                    </p>
                  </div>
                  <Switch
                    ref={formulaRef}
                    id="ingestion-formula-enrichment"
                    name="formula_enrichment"
                    data-testid="ingestion-formula-enrichment"
                    checked={draft.formula_enrichment}
                    onCheckedChange={(checked) =>
                      updateDraft({ formula_enrichment: checked })
                    }
                    aria-invalid={
                      fieldErrors.formula_enrichment ? true : undefined
                    }
                    aria-describedby={`ingestion-formula-enrichment-hint${
                      fieldErrors.formula_enrichment
                        ? " ingestion-field-error-formula_enrichment"
                        : ""
                    }`}
                  />
                </div>
                {renderFieldError("formula_enrichment")}
                <SettingMeta
                  name="formula_enrichment"
                  setting={ingestion.formula_enrichment}
                />
              </div>

              <div className="grid min-w-0 grid-cols-1 gap-3 rounded-lg border border-border bg-muted/20 p-4">
                <div className="flex items-start justify-between gap-4">
                  <div className="grid min-w-0 gap-1">
                    <Label
                      htmlFor="ingestion-llamaparse-fallback-enabled"
                      className="text-sm font-semibold"
                    >
                      {t("settings.ingestion.llamaparseFallback")}
                    </Label>
                    <p
                      id="ingestion-llamaparse-fallback-enabled-hint"
                      className={hintClass}
                    >
                      {t("settings.ingestion.llamaparseFallbackHint")}
                    </p>
                  </div>
                  <Switch
                    ref={fallbackRef}
                    id="ingestion-llamaparse-fallback-enabled"
                    name="llamaparse_fallback_enabled"
                    data-testid="ingestion-llamaparse-fallback-enabled"
                    checked={draft.llamaparse_fallback_enabled}
                    onCheckedChange={(checked) =>
                      updateDraft({ llamaparse_fallback_enabled: checked })
                    }
                    aria-invalid={
                      fieldErrors.llamaparse_fallback_enabled ? true : undefined
                    }
                    aria-describedby={`ingestion-llamaparse-fallback-enabled-hint${
                      fieldErrors.llamaparse_fallback_enabled
                        ? " ingestion-field-error-llamaparse_fallback_enabled"
                        : ""
                    }`}
                  />
                </div>
                {renderFieldError("llamaparse_fallback_enabled")}
                <SettingMeta
                  name="llamaparse_fallback_enabled"
                  setting={ingestion.llamaparse_fallback_enabled}
                />
              </div>

              <div className="grid min-w-0 grid-cols-1 gap-3 rounded-lg border border-border bg-muted/20 p-4">
                <div className="grid min-w-0 gap-1">
                  <Label
                    htmlFor="ingestion-quality-threshold"
                    className="text-sm font-semibold"
                  >
                    {t("settings.ingestion.qualityThreshold")}
                  </Label>
                  <p
                    id="ingestion-quality-threshold-hint"
                    className={hintClass}
                  >
                    {t("settings.ingestion.qualityThresholdHint")}
                  </p>
                </div>
                <Input
                  ref={thresholdRef}
                  id="ingestion-quality-threshold"
                  name="quality_threshold"
                  type="number"
                  inputMode="decimal"
                  min={bounds.minimum}
                  max={bounds.maximum}
                  step={0.01}
                  data-testid="ingestion-quality-threshold"
                  value={draft.quality_threshold}
                  aria-invalid={
                    fieldErrors.quality_threshold ? true : undefined
                  }
                  aria-describedby={`ingestion-quality-threshold-hint${
                    fieldErrors.quality_threshold
                      ? " ingestion-field-error-quality_threshold"
                      : ""
                  }`}
                  onChange={(event) =>
                    updateDraft({ quality_threshold: event.target.value })
                  }
                  className="max-w-xs"
                />
                {renderFieldError("quality_threshold")}
                <SettingMeta
                  name="quality_threshold"
                  setting={ingestion.quality_threshold}
                />
              </div>

              <p className={hintClass}>
                {t("settings.ingestion.explanation")}
              </p>
              {dirty ? (
                <Notice
                  variant="warning"
                  role="status"
                  testId="ingestion-dirty"
                >
                  {t("settings.ingestion.unsaved")}
                </Notice>
              ) : null}
              {notice === "saved" ? (
                <Notice role="status" testId="ingestion-saved">
                  {t("settings.ingestion.saved")}
                </Notice>
              ) : null}
              {notice === "reset" ? (
                <Notice role="status" testId="ingestion-reset-done">
                  {t("settings.ingestion.resetDone")}
                </Notice>
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="submit"
                  data-testid="ingestion-save"
                  className="h-auto min-h-10 max-w-full whitespace-normal py-2 text-left"
                  disabled={!dirty || savingIngestion || resettingIngestion}
                  aria-busy={savingIngestion}
                >
                  <Save aria-hidden="true" />
                  {savingIngestion
                    ? t("settings.ingestion.saving")
                    : t("settings.ingestion.save")}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  data-testid="ingestion-reset"
                  className="h-auto min-h-10 max-w-full whitespace-normal py-2 text-left"
                  onClick={() => void handleIngestionReset()}
                  // Invalid stored overrides are ignored by the resolver and are
                  // not visible as a database source, so Reset stays available to
                  // let the student remove rows they cannot otherwise see.
                  disabled={savingIngestion || resettingIngestion}
                  aria-busy={resettingIngestion}
                >
                  <RotateCcw aria-hidden="true" />
                  {resettingIngestion
                    ? t("settings.ingestion.resetting")
                    : t("settings.ingestion.reset")}
                </Button>
              </div>
              <p className="m-0 text-[11px] leading-relaxed text-muted-foreground">
                {t("settings.ingestion.resetHint")}
              </p>
            </form>
          ) : null}
        </Card>
      </div>
    </section>
  );
}
