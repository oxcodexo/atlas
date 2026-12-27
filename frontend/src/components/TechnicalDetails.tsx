import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

export function TechnicalDetails({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <details className="mt-1.5 min-w-0 text-xs">
      <summary className="w-fit cursor-pointer rounded-md font-semibold text-muted-foreground transition-colors marker:text-primary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card">
        {t("common.technicalDetails")}
      </summary>
      <pre className="mt-1.5 max-h-64 max-w-full overflow-auto overscroll-contain whitespace-pre-wrap break-words rounded-md border border-destructive/30 bg-destructive-soft p-2.5 font-mono text-[11px] leading-relaxed text-destructive [overflow-wrap:anywhere]">
        {children}
      </pre>
    </details>
  );
}
