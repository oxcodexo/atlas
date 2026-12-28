import { useEffect, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import {
  Check,
  CheckCircle2,
  Copy,
  KeyRound,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";

import {
  createFriendKey,
  getConnectInfo,
  getFriendKeys,
  revokeFriendKey,
  updateFriendKey,
  type ConnectInfo,
  type FriendApiKey,
  type FriendApiKeyCreated,
  type FriendApiKeyStatus,
  type FriendApiKeyUpdateInput,
} from "../api";
import { FriendKeyConnections } from "./FriendKeyConnections";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "./ui/alert-dialog";
import { Badge, type BadgeProps } from "./ui/badge";
import { Button } from "./ui/button";
import { Card } from "./ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Notice } from "./ui/notice";
import { ErrorState, LoadingState } from "./ui/state";
import { translateApiError } from "../errors";
import { formatDate } from "../format";
import { hintClass, sectionTitleClass } from "../lib/styles";
import { copyText } from "../lib/clipboard";
import { cn } from "../lib/utils";
import { COURSE_CODES, courseTitle } from "../sources";

const STATUS_VARIANT: Record<
  FriendApiKeyStatus,
  NonNullable<BadgeProps["variant"]>
> = {
  active: "success",
  expired: "warning",
  revoked: "destructive",
};

const checkboxClass =
  "mt-0.5 size-4 shrink-0 cursor-pointer rounded border-input accent-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:cursor-not-allowed disabled:opacity-50";

interface KeyFormValues {
  label: string;
  note: string;
  courses: string[];
  expiry: string;
}

function metadataFromCreated(created: FriendApiKeyCreated): FriendApiKey {
  return {
    id: created.id,
    label: created.label,
    note: created.note,
    course_scopes: created.course_scopes,
    expires_at: created.expires_at,
    created_at: created.created_at,
    updated_at: created.updated_at,
    last_used_at: created.last_used_at,
    revoked_at: created.revoked_at,
    status: created.status,
    secret_masked: created.secret_masked,
  };
}

function emptyKeyForm(): KeyFormValues {
  return { label: "", note: "", courses: [], expiry: "" };
}

function formFromKey(item: FriendApiKey): KeyFormValues {
  return {
    label: item.label,
    note: item.note ?? "",
    courses: [...item.course_scopes],
    expiry: toLocalInputValue(item.expires_at),
  };
}

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

function toLocalInputValue(iso: string | null): string {
  if (!iso) {
    return "";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate(),
  )}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function parseExpiryInput(
  value: string,
): { ok: true; value: string | null } | { ok: false } {
  if (!value.trim()) {
    return { ok: true, value: null };
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return { ok: false };
  }
  return { ok: true, value: date.toISOString() };
}

function connectionBlock(
  created: FriendApiKeyCreated,
  mcpUrl: string,
): string {
  const courses = created.course_scopes.map((course) => course.toUpperCase());
  return [
    `MCP endpoint: ${mcpUrl}`,
    `Authorization header: Bearer ${created.secret}`,
    `Courses: ${courses.join(", ")}`,
  ].join("\n");
}

function CoursePicker({
  idPrefix,
  testIdPrefix,
  selected,
  onChange,
  disabled = false,
}: {
  idPrefix: string;
  testIdPrefix: string;
  selected: string[];
  onChange: (next: string[]) => void;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const allSelected =
    COURSE_CODES.length > 0 &&
    COURSE_CODES.every((course) => selected.includes(course));

  function toggleCourse(course: (typeof COURSE_CODES)[number]) {
    const next = selected.includes(course)
      ? selected.filter((value) => value !== course)
      : COURSE_CODES.filter(
          (value) => value === course || selected.includes(value),
        );
    onChange(next);
  }

  function toggleAll() {
    onChange(allSelected ? [] : [...COURSE_CODES]);
  }

  return (
    <fieldset className="m-0 grid min-w-0 grid-cols-1 gap-2 border-0 p-0">
      <legend className="mb-1 p-0 text-sm font-semibold text-foreground">
        {t("settings.friendKeys.courses")}
      </legend>
      <p className={hintClass}>{t("settings.friendKeys.coursesHint")}</p>
      <label
        className={cn(
          "flex min-w-0 cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2.5 text-sm transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2 has-[:focus-visible]:ring-offset-background",
          allSelected
            ? "border-primary bg-accent text-accent-foreground"
            : "border-border bg-card text-foreground hover:border-primary/50 hover:bg-accent/50",
          disabled && "cursor-not-allowed opacity-70",
        )}
      >
        <input
          ref={(node) => {
            if (node) {
              node.indeterminate =
                selected.length > 0 && selected.length < COURSE_CODES.length;
            }
          }}
          id={`${idPrefix}-all-courses`}
          type="checkbox"
          data-testid={`${testIdPrefix}-all-courses`}
          checked={allSelected}
          onChange={toggleAll}
          disabled={disabled}
          className={checkboxClass}
        />
        <span className="min-w-0">
          <span className="block font-semibold">
            {t("settings.friendKeys.allCourses")}
          </span>
          <span className="block text-xs leading-relaxed text-muted-foreground">
            {t("settings.friendKeys.allCoursesHint")}
          </span>
        </span>
      </label>
      <div className="grid min-w-0 gap-2 sm:grid-cols-2">
        {COURSE_CODES.map((course) => {
          const checked = selected.includes(course);
          return (
            <label
              key={course}
              className={cn(
                "flex min-w-0 cursor-pointer items-start gap-2.5 rounded-lg border px-3 py-2.5 text-sm transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring has-[:focus-visible]:ring-offset-2 has-[:focus-visible]:ring-offset-background",
                checked
                  ? "border-primary bg-accent text-accent-foreground"
                  : "border-border bg-card text-foreground hover:border-primary/50 hover:bg-accent/50",
                disabled && "cursor-not-allowed opacity-70",
              )}
            >
              <input
                id={`${idPrefix}-course-${course}`}
                type="checkbox"
                data-testid={`${testIdPrefix}-course-${course}`}
                checked={checked}
                onChange={() => toggleCourse(course)}
                disabled={disabled}
                className={checkboxClass}
              />
              <span className="min-w-0">
                <span className="block font-semibold">
                  {course.toUpperCase()}
                </span>
                <span className="block text-xs leading-relaxed text-muted-foreground">
                  {courseTitle(t, course)}
                </span>
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

function KeyFormFields({
  idPrefix,
  testIdPrefix,
  values,
  onChange,
  disabled = false,
}: {
  idPrefix: string;
  testIdPrefix: string;
  values: KeyFormValues;
  onChange: (patch: Partial<KeyFormValues>) => void;
  disabled?: boolean;
}) {
  const { t } = useTranslation();

  return (
    <div className="grid min-w-0 gap-4">
      <div className="grid min-w-0 gap-2">
        <Label htmlFor={`${idPrefix}-label`}>
          {t("settings.friendKeys.label")}
        </Label>
        <Input
          id={`${idPrefix}-label`}
          data-testid={`${testIdPrefix}-label`}
          value={values.label}
          onChange={(event) => onChange({ label: event.target.value })}
          placeholder={t("settings.friendKeys.labelPlaceholder")}
          maxLength={120}
          autoComplete="off"
          disabled={disabled}
        />
      </div>
      <div className="grid min-w-0 gap-2">
        <Label htmlFor={`${idPrefix}-note`}>
          {t("settings.friendKeys.note")}
        </Label>
        <Input
          id={`${idPrefix}-note`}
          data-testid={`${testIdPrefix}-note`}
          value={values.note}
          onChange={(event) => onChange({ note: event.target.value })}
          placeholder={t("settings.friendKeys.notePlaceholder")}
          maxLength={500}
          autoComplete="off"
          disabled={disabled}
        />
        <p className={hintClass}>{t("settings.friendKeys.noteHint")}</p>
      </div>
      <div className="grid min-w-0 gap-2">
        <Label htmlFor={`${idPrefix}-expiry`}>
          {t("settings.friendKeys.expiry")}
        </Label>
        <Input
          id={`${idPrefix}-expiry`}
          data-testid={`${testIdPrefix}-expiry`}
          type="datetime-local"
          value={values.expiry}
          onChange={(event) => onChange({ expiry: event.target.value })}
          disabled={disabled}
          className="max-w-xs"
        />
        <p className={hintClass}>{t("settings.friendKeys.expiryHint")}</p>
      </div>
      <CoursePicker
        idPrefix={idPrefix}
        testIdPrefix={testIdPrefix}
        selected={values.courses}
        onChange={(courses) => onChange({ courses })}
        disabled={disabled}
      />
    </div>
  );
}

function CreateKeyForm({
  onCreated,
}: {
  onCreated: (created: FriendApiKeyCreated) => void;
}) {
  const { t } = useTranslation();
  const [values, setValues] = useState<KeyFormValues>(emptyKeyForm);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const label = values.label.trim();
    if (!label) {
      setError(t("friend_key.invalid_label"));
      return;
    }
    if (values.courses.length === 0) {
      setError(t("friend_key.invalid_courses"));
      return;
    }
    const expiry = parseExpiryInput(values.expiry);
    if (!expiry.ok) {
      setError(t("friend_key.invalid_expiry"));
      return;
    }
    const note = values.note.trim();
    setPending(true);
    try {
      const created = await createFriendKey({
        label,
        note: note || null,
        course_scopes: COURSE_CODES.filter((course) =>
          values.courses.includes(course),
        ),
        expires_at: expiry.value,
      });
      onCreated(created);
      setValues(emptyKeyForm());
    } catch (caught) {
      setError(
        translateApiError(caught, t, "settings.friendKeys.createFailed"),
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <div
      className="grid min-w-0 gap-4 rounded-lg border border-border bg-muted/20 p-4"
      data-testid="friend-key-create-panel"
    >
      <div className="min-w-0 space-y-1">
        <h3 className="m-0 text-sm font-bold tracking-[-0.01em] text-foreground">
          {t("settings.friendKeys.createTitle")}
        </h3>
        <p className={hintClass}>{t("settings.friendKeys.createHint")}</p>
      </div>
      <form
        className="grid min-w-0 gap-4"
        noValidate
        onSubmit={(event) => void handleSubmit(event)}
      >
        <KeyFormFields
          idPrefix="friend-key-create"
          testIdPrefix="friend-key"
          values={values}
          onChange={(patch) =>
            setValues((current) => ({ ...current, ...patch }))
          }
          disabled={pending}
        />
        {error ? (
          <ErrorState message={error} testId="friend-key-create-error" />
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="submit"
            data-testid="friend-key-create-submit"
            disabled={pending}
            aria-busy={pending}
          >
            <Plus aria-hidden="true" />
            {pending
              ? t("settings.friendKeys.creating")
              : t("settings.friendKeys.create")}
          </Button>
        </div>
      </form>
    </div>
  );
}

function SecretPanel({
  created,
  onDismiss,
}: {
  created: FriendApiKeyCreated;
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState<"secret" | "block" | "prompt" | null>(
    null,
  );
  const [info, setInfo] = useState<ConnectInfo | null>(null);
  const [infoFailed, setInfoFailed] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);
  const block = info ? connectionBlock(created, info.mcp_url) : "";

  useEffect(() => {
    getConnectInfo()
      .then(setInfo)
      .catch(() => setInfoFailed(true));
  }, []);

  async function handleCopy(
    kind: "secret" | "block" | "prompt",
    value: string,
  ) {
    setCopyFailed(false);
    const ok = await copyText(value);
    if (ok) {
      setCopied(kind);
    } else {
      setCopyFailed(true);
    }
  }

  return (
    <div
      className="grid min-w-0 gap-4 rounded-xl border border-primary/30 bg-accent/60 p-4"
      data-testid="friend-key-secret-panel"
    >
      <div className="flex min-w-0 items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground">
          <CheckCircle2 className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 space-y-1">
          <h3 className="m-0 text-base font-bold tracking-[-0.015em] text-foreground">
            {t("settings.friendKeys.secretTitle", { label: created.label })}
          </h3>
          <p className={hintClass}>{t("settings.friendKeys.secretHint")}</p>
        </div>
      </div>
      <Notice variant="warning" role="status" testId="friend-key-secret-warning">
        {t("settings.friendKeys.secretWarning")}
      </Notice>
      <div className="grid min-w-0 gap-2">
        <Label htmlFor="friend-key-secret-value">
          {t("settings.friendKeys.secret")}
        </Label>
        <div className="flex min-w-0 flex-col gap-2 sm:flex-row">
          <Input
            id="friend-key-secret-value"
            data-testid="friend-key-secret-value"
            readOnly
            value={created.secret}
            className="min-w-0 font-mono text-xs"
            onFocus={(event) => event.currentTarget.select()}
          />
          <Button
            type="button"
            variant="outline"
            data-testid="friend-key-copy-secret"
            onClick={() => void handleCopy("secret", created.secret)}
            className="shrink-0"
          >
            {copied === "secret" ? (
              <Check aria-hidden="true" />
            ) : (
              <Copy aria-hidden="true" />
            )}
            {copied === "secret"
              ? t("settings.friendKeys.copied")
              : t("settings.friendKeys.copySecret")}
          </Button>
        </div>
      </div>
      <div className="grid min-w-0 gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Label htmlFor="friend-key-connection-block">
            {t("settings.friendKeys.connectionBlock")}
          </Label>
          <Button
            type="button"
            variant="outline"
            size="sm"
            data-testid="friend-key-copy-block"
            disabled={!info}
            onClick={() => void handleCopy("block", block)}
          >
            {copied === "block" ? (
              <Check aria-hidden="true" />
            ) : (
              <Copy aria-hidden="true" />
            )}
            {copied === "block"
              ? t("settings.friendKeys.copied")
              : t("settings.friendKeys.copyBlock")}
          </Button>
        </div>
        <pre
          id="friend-key-connection-block"
          data-testid="friend-key-connection-block"
          className="m-0 max-h-56 min-w-0 overflow-auto whitespace-pre-wrap break-all rounded-lg border border-border bg-card p-3 font-mono text-xs leading-relaxed text-foreground"
        >
          {block}
        </pre>
      </div>
      {infoFailed ? (
        <ErrorState
          message={t("settings.friendKeys.connectInfoFailed")}
          testId="friend-key-connect-error"
        />
      ) : null}
      {info ? (
        <div className="grid min-w-0 gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Label htmlFor="friend-key-prompt">
              {t("settings.friendKeys.prompt")}
            </Label>
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="friend-key-copy-prompt"
              onClick={() => void handleCopy("prompt", info.prompt)}
            >
              {copied === "prompt" ? (
                <Check aria-hidden="true" />
              ) : (
                <Copy aria-hidden="true" />
              )}
              {copied === "prompt"
                ? t("settings.friendKeys.copied")
                : t("settings.friendKeys.copyPrompt")}
            </Button>
          </div>
          <pre
            id="friend-key-prompt"
            data-testid="friend-key-prompt"
            className="m-0 max-h-56 min-w-0 overflow-auto whitespace-pre-wrap rounded-lg border border-border bg-card p-3 font-mono text-xs leading-relaxed text-foreground"
          >
            {info.prompt}
          </pre>
        </div>
      ) : null}
      <p className={hintClass} data-testid="friend-key-access-note">
        {t("connect.accessConsent")} {t("connect.accessWidening")}{" "}
        {t("connect.accessRevoke")}{" "}
        <a className="underline" href="/connect" target="_blank" rel="noreferrer">
          /connect
        </a>
      </p>
      {copyFailed ? (
        <ErrorState
          message={t("settings.friendKeys.copyFailed")}
          testId="friend-key-copy-error"
        />
      ) : null}
      <span className="sr-only" role="status" data-testid="friend-key-copy-status">
        {copied ? t("settings.friendKeys.copied") : ""}
      </span>
      <div>
        <Button
          type="button"
          variant="outline"
          data-testid="friend-key-secret-dismiss"
          onClick={onDismiss}
        >
          {t("settings.friendKeys.secretDismiss")}
        </Button>
      </div>
    </div>
  );
}

function EditKeyDialog({
  item,
  onClose,
  onSave,
}: {
  item: FriendApiKey;
  onClose: () => void;
  onSave: (
    keyId: string,
    values: FriendApiKeyUpdateInput,
  ) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [values, setValues] = useState<KeyFormValues>(() =>
    formFromKey(item),
  );
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const label = values.label.trim();
    if (!label) {
      setError(t("friend_key.invalid_label"));
      return;
    }
    if (values.courses.length === 0) {
      setError(t("friend_key.invalid_courses"));
      return;
    }
    const expiry = parseExpiryInput(values.expiry);
    if (!expiry.ok) {
      setError(t("friend_key.invalid_expiry"));
      return;
    }
    const note = values.note.trim();
    setPending(true);
    try {
      await onSave(item.id, {
        label,
        note: note || null,
        course_scopes: COURSE_CODES.filter((course) =>
          values.courses.includes(course),
        ),
        expires_at: expiry.value,
      });
      onClose();
    } catch (caught) {
      setError(
        translateApiError(caught, t, "settings.friendKeys.saveFailed"),
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) {
          onClose();
        }
      }}
    >
      <DialogContent
        closeLabel={t("common.close")}
        className="max-w-2xl"
        data-testid="friend-key-edit-dialog"
      >
        <DialogHeader>
          <DialogTitle className="[overflow-wrap:anywhere]">
            {t("settings.friendKeys.editTitle", { label: item.label })}
          </DialogTitle>
          <DialogDescription>
            {t("settings.friendKeys.editDescription")}
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid min-w-0 gap-4"
          noValidate
          onSubmit={(event) => void handleSubmit(event)}
        >
          <div
            className="grid gap-2 rounded-lg border border-l-4 border-warning/30 border-l-warning bg-warning-soft p-3 text-sm text-foreground"
            data-testid="friend-key-edit-warnings"
          >
            <p className="m-0 font-semibold text-warning">
              {t("settings.friendKeys.editWarningsLead")}
            </p>
            <ul className="m-0 grid list-disc gap-1 pl-5 text-sm leading-relaxed text-foreground">
              <li>{t("settings.friendKeys.editNarrowingWarning")}</li>
              <li>{t("settings.friendKeys.editWideningWarning")}</li>
              <li>{t("settings.friendKeys.editExpiryWarning")}</li>
            </ul>
          </div>
          <KeyFormFields
            idPrefix="friend-key-edit"
            testIdPrefix="friend-key-edit"
            values={values}
            onChange={(patch) =>
              setValues((current) => ({ ...current, ...patch }))
            }
            disabled={pending}
          />
          {error ? (
            <ErrorState message={error} testId="friend-key-edit-error" />
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              data-testid="friend-key-edit-cancel"
              onClick={onClose}
              disabled={pending}
            >
              {t("common.cancel")}
            </Button>
            <Button
              type="submit"
              data-testid="friend-key-edit-save"
              disabled={pending}
              aria-busy={pending}
            >
              {pending
                ? t("settings.friendKeys.saving")
                : t("settings.friendKeys.save")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RevokeKeyDialog({
  item,
  onClose,
  onRevoke,
}: {
  item: FriendApiKey;
  onClose: () => void;
  onRevoke: (keyId: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirmRevoke() {
    setPending(true);
    setError(null);
    try {
      await onRevoke(item.id);
      onClose();
    } catch (caught) {
      setError(
        translateApiError(caught, t, "settings.friendKeys.revokeFailed"),
      );
    } finally {
      setPending(false);
    }
  }

  return (
    <AlertDialog
      open
      onOpenChange={(open) => {
        if (!open && !pending) {
          onClose();
        }
      }}
    >
      <AlertDialogContent
        className="grid-cols-1"
        data-testid="friend-key-revoke-dialog"
      >
        <AlertDialogHeader>
          <AlertDialogTitle className="[overflow-wrap:anywhere]">
            {t("settings.friendKeys.revokeTitle", { label: item.label })}
          </AlertDialogTitle>
          <AlertDialogDescription className="[overflow-wrap:anywhere]">
            {t("settings.friendKeys.revokeDescription")}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <ul
          className="m-0 grid min-w-0 list-disc gap-1.5 pl-5 text-sm text-muted-foreground [overflow-wrap:anywhere]"
          data-testid="friend-key-revoke-warnings"
        >
          <li>{t("settings.friendKeys.revokeImmediateWarning")}</li>
          <li>{t("settings.friendKeys.revokeConnectionsWarning")}</li>
        </ul>
        {error ? (
          <ErrorState message={error} testId="friend-key-revoke-error" />
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel
            data-testid="friend-key-revoke-cancel"
            disabled={pending}
          >
            {t("common.cancel")}
          </AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            data-testid="friend-key-revoke-confirm"
            onClick={() => void confirmRevoke()}
            disabled={pending}
            aria-busy={pending}
          >
            {pending
              ? t("settings.friendKeys.revoking")
              : t("settings.friendKeys.revokeConfirm")}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

export function FriendApiKeysSection() {
  const { t, i18n } = useTranslation();
  const [keys, setKeys] = useState<FriendApiKey[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [created, setCreated] = useState<FriendApiKeyCreated | null>(null);
  const [editing, setEditing] = useState<FriendApiKey | null>(null);
  const [revoking, setRevoking] = useState<FriendApiKey | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    getFriendKeys()
      .then((items) => {
        if (!cancelled) {
          setKeys(items);
        }
      })
      .catch((caught) => {
        if (!cancelled) {
          setLoadError(
            translateApiError(caught, t, "settings.friendKeys.loadFailed"),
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
    // Load on mount and explicit retry; listing errors stay local to this section.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadTick]);

  function handleCreated(next: FriendApiKeyCreated) {
    setCreated(next);
    setKeys((current) => [metadataFromCreated(next), ...current]);
  }

  async function handleSave(
    keyId: string,
    values: FriendApiKeyUpdateInput,
  ) {
    const updated = await updateFriendKey(keyId, values);
    setKeys((current) =>
      current.map((item) => (item.id === keyId ? updated : item)),
    );
  }

  async function handleRevoke(keyId: string) {
    const updated = await revokeFriendKey(keyId);
    setKeys((current) =>
      current.map((item) => (item.id === keyId ? updated : item)),
    );
  }

  return (
    <Card
      className="grid min-w-0 grid-cols-1 content-start gap-4 p-5"
      data-testid="settings-friend-keys"
    >
      <div className="flex min-w-0 items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15">
          <KeyRound className="size-4" aria-hidden="true" />
        </span>
        <div className="min-w-0 space-y-1">
          <h2 className={sectionTitleClass}>{t("settings.friendKeys.title")}</h2>
          <p className={hintClass}>{t("settings.friendKeys.lead")}</p>
        </div>
      </div>

      {created ? (
        <SecretPanel created={created} onDismiss={() => setCreated(null)} />
      ) : null}

      <div className="grid min-w-0 gap-3" data-testid="friend-keys-list-panel">
        <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
          <h3 className="m-0 text-sm font-bold tracking-[-0.01em] text-foreground">
            {t("settings.friendKeys.listTitle")}
          </h3>
          {loadError ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              data-testid="friend-keys-retry"
              onClick={() => setReloadTick((tick) => tick + 1)}
            >
              {t("settings.friendKeys.retry")}
            </Button>
          ) : null}
        </div>
        {loading ? (
          <LoadingState
            label={t("settings.friendKeys.loading")}
            testId="friend-keys-loading"
          />
        ) : null}
        {loadError ? (
          <ErrorState message={loadError} testId="friend-keys-error" />
        ) : null}
        {!loading && !loadError && keys.length === 0 ? (
          <div
            className="rounded-lg border border-dashed border-border bg-muted/20 px-4 py-6 text-center text-sm text-muted-foreground"
            data-testid="friend-keys-empty"
          >
            {t("settings.friendKeys.empty")}
          </div>
        ) : null}
        {!loading && !loadError && keys.length > 0 ? (
          <ul
            className="m-0 grid min-w-0 list-none gap-3 p-0"
            data-testid="friend-keys-list"
          >
            {keys.map((item) => {
              const revoked = item.status === "revoked";
              return (
                <li
                  key={item.id}
                  className="grid min-w-0 gap-3 rounded-lg border border-border bg-card p-4"
                  data-testid="friend-key-row"
                  data-key-id={item.id}
                >
                  <div className="flex min-w-0 flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <h4 className="m-0 break-words text-sm font-bold text-foreground [overflow-wrap:anywhere]">
                        {item.label}
                      </h4>
                      {item.note ? (
                        <p className="m-0 break-words text-xs leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">
                          {item.note}
                        </p>
                      ) : null}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge
                        variant={STATUS_VARIANT[item.status]}
                        data-testid="friend-key-status"
                      >
                        {t(`settings.friendKeys.status.${item.status}`)}
                      </Badge>
                      {!revoked ? (
                        <>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            data-testid="friend-key-edit"
                            onClick={() => setEditing(item)}
                          >
                            <Pencil aria-hidden="true" />
                            {t("settings.friendKeys.edit")}
                          </Button>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            data-testid="friend-key-revoke"
                            onClick={() => setRevoking(item)}
                          >
                            <Trash2 aria-hidden="true" />
                            {t("settings.friendKeys.revoke")}
                          </Button>
                        </>
                      ) : null}
                    </div>
                  </div>

                  <div className="flex min-w-0 flex-wrap items-center gap-2 text-xs text-muted-foreground">
                    <span>{t("settings.friendKeys.maskedSecret")}</span>
                    <code
                      className="break-all rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground"
                      data-testid="friend-key-masked"
                    >
                      {item.secret_masked}
                    </code>
                  </div>

                  <div className="flex min-w-0 flex-wrap gap-1.5">
                    {item.course_scopes.map((course) => (
                      <Badge
                        key={course}
                        variant="outline"
                        data-testid={`friend-key-course-badge-${course}`}
                      >
                        {course.toUpperCase()}
                      </Badge>
                    ))}
                  </div>

                  <dl className="m-0 grid min-w-0 grid-cols-1 gap-x-4 gap-y-2 border-t border-border pt-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
                    <div className="grid min-w-0 gap-0.5">
                      <dt className="text-muted-foreground">
                        {t("settings.friendKeys.expiryLabel")}
                      </dt>
                      <dd
                        className="m-0 break-words font-semibold text-foreground"
                        data-testid="friend-key-expiry-value"
                      >
                        {item.expires_at
                          ? formatDate(item.expires_at, i18n.language)
                          : t("settings.friendKeys.noExpiry")}
                      </dd>
                    </div>
                    <div className="grid min-w-0 gap-0.5">
                      <dt className="text-muted-foreground">
                        {t("settings.friendKeys.lastUsedLabel")}
                      </dt>
                      <dd
                        className="m-0 break-words font-semibold text-foreground"
                        data-testid="friend-key-last-used-value"
                      >
                        {item.last_used_at
                          ? formatDate(item.last_used_at, i18n.language)
                          : t("settings.friendKeys.neverUsed")}
                      </dd>
                    </div>
                    <div className="grid min-w-0 gap-0.5">
                      <dt className="text-muted-foreground">
                        {t("settings.friendKeys.createdLabel")}
                      </dt>
                      <dd className="m-0 break-words font-semibold text-foreground">
                        {formatDate(item.created_at, i18n.language)}
                      </dd>
                    </div>
                    <div className="grid min-w-0 gap-0.5">
                      <dt className="text-muted-foreground">
                        {t("settings.friendKeys.updatedLabel")}
                      </dt>
                      <dd className="m-0 break-words font-semibold text-foreground">
                        {formatDate(item.updated_at, i18n.language)}
                      </dd>
                    </div>
                    {item.revoked_at ? (
                      <div className="grid min-w-0 gap-0.5">
                        <dt className="text-muted-foreground">
                          {t("settings.friendKeys.revokedLabel")}
                        </dt>
                        <dd
                          className="m-0 break-words font-semibold text-foreground"
                          data-testid="friend-key-revoked-value"
                        >
                          {formatDate(item.revoked_at, i18n.language)}
                        </dd>
                      </div>
                    ) : null}
                  </dl>

                  {item.status === "active" ? (
                    <FriendKeyConnections
                      key={item.updated_at}
                      keyId={item.id}
                    />
                  ) : null}
                </li>
              );
            })}
          </ul>
        ) : null}
      </div>

      <CreateKeyForm onCreated={handleCreated} />

      {editing ? (
        <EditKeyDialog
          key={editing.id}
          item={editing}
          onClose={() => setEditing(null)}
          onSave={handleSave}
        />
      ) : null}
      {revoking ? (
        <RevokeKeyDialog
          key={revoking.id}
          item={revoking}
          onClose={() => setRevoking(null)}
          onRevoke={handleRevoke}
        />
      ) : null}
    </Card>
  );
}
