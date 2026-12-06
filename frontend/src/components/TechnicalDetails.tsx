import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

export function TechnicalDetails({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <details className="technical-details">
      <summary>{t("common.technicalDetails")}</summary>
      <pre className="job-error">{children}</pre>
    </details>
  );
}
