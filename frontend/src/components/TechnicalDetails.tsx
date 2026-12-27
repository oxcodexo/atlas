import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

export function TechnicalDetails({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <details className="mt-1.5 text-xs">
      <summary className="cursor-pointer font-medium text-muted-foreground transition-colors hover:text-foreground">
        {t("common.technicalDetails")}
      </summary>
      <pre className="mt-1.5 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md border border-destructive/30 bg-destructive-soft p-2.5 font-mono text-[11px] leading-relaxed text-destructive [overflow-wrap:anywhere]">
        {children}
      </pre>
    </details>
  );
}
