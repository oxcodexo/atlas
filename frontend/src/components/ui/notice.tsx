import type { ReactNode } from "react";
import { CheckCircle2, Info, TriangleAlert, type LucideIcon } from "lucide-react";

import { cn } from "../../lib/utils";

type NoticeVariant = "success" | "warning" | "info";

const VARIANT_STYLES: Record<
  NoticeVariant,
  { className: string; icon: LucideIcon }
> = {
  success: {
    className:
      "border-success/30 border-l-success bg-success-soft text-success",
    icon: CheckCircle2,
  },
  warning: {
    className:
      "border-warning/30 border-l-warning bg-warning-soft text-warning",
    icon: TriangleAlert,
  },
  info: {
    className:
      "border-primary/30 border-l-primary bg-accent text-accent-foreground",
    icon: Info,
  },
};

export function Notice({
  variant = "success",
  icon,
  className,
  testId,
  role,
  children,
}: {
  variant?: NoticeVariant;
  icon?: LucideIcon;
  className?: string;
  testId?: string;
  role?: "status" | "alert";
  children: ReactNode;
}) {
  const config = VARIANT_STYLES[variant];
  const Icon = icon ?? config.icon;

  return (
    <div
      role={role}
      data-testid={testId}
      className={cn(
        "m-0 flex items-start gap-2.5 rounded-lg border border-l-4 px-3.5 py-2.5 text-sm font-medium leading-relaxed shadow-sm",
        config.className,
        className,
      )}
    >
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}
