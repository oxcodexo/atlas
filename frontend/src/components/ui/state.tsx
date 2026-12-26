import type { ReactNode } from "react";
import { CircleAlert, Inbox, LoaderCircle, type LucideIcon } from "lucide-react";

import { cn } from "../../lib/utils";

export function LoadingState({
  label,
  className,
  testId,
}: {
  label: string;
  className?: string;
  testId?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      data-testid={testId}
      className={cn(
        "flex items-center justify-center gap-3 rounded-xl border border-border bg-card px-4 py-10 text-sm font-medium text-muted-foreground shadow-[var(--shadow-card)]",
        className,
      )}
    >
      <LoaderCircle
        className="size-5 animate-spin text-primary motion-reduce:animate-none"
        aria-hidden="true"
      />
      <span>{label}</span>
    </div>
  );
}

export function ErrorState({
  message,
  className,
  testId,
  id,
}: {
  message: string;
  className?: string;
  testId?: string;
  id?: string;
}) {
  return (
    <div
      id={id}
      role="alert"
      data-testid={testId}
      className={cn(
        "flex items-start gap-2.5 rounded-lg border border-l-4 border-destructive/30 border-l-destructive bg-destructive-soft px-3.5 py-2.5 text-sm font-medium leading-relaxed text-destructive",
        className,
      )}
    >
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0 break-words">{message}</span>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
  className,
  testId,
}: {
  title: string;
  description?: string;
  icon?: LucideIcon;
  action?: ReactNode;
  className?: string;
  testId?: string;
}) {
  return (
    <div
      data-testid={testId}
      className={cn(
        "flex flex-col items-center justify-center gap-4 rounded-xl border border-dashed border-border bg-card px-6 py-12 text-center shadow-[var(--shadow-card)]",
        className,
      )}
    >
      <span className="grid size-12 place-items-center rounded-xl bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15">
        <Icon className="size-5" aria-hidden="true" />
      </span>
      <div className="space-y-1.5">
        <p className="text-base font-bold tracking-[-0.015em] text-foreground">
          {title}
        </p>
        {description ? (
          <p className="max-w-md text-sm leading-relaxed text-muted-foreground">
            {description}
          </p>
        ) : null}
      </div>
      {action ? <div className="pt-1">{action}</div> : null}
    </div>
  );
}
