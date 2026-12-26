import type { ReactNode } from "react";
import { CheckCircle2, TriangleAlert, type LucideIcon } from "lucide-react";

import { cn } from "../../lib/utils";

type NoticeVariant = "success" | "warning";

const VARIANT_STYLES: Record<
  NoticeVariant,
  { className: string; icon: LucideIcon }
> = {
  success: {
    className: "border-primary/40 bg-accent text-accent-foreground",
    icon: CheckCircle2,
  },
  warning: {
    className: "border-warning/40 bg-warning-soft text-warning",
    icon: TriangleAlert,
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
        "m-0 flex items-start gap-2 rounded-lg border px-3 py-2 text-xs font-medium",
        config.className,
        className,
      )}
    >
      <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
      <span>{children}</span>
    </div>
  );
}
