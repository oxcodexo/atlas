import { useTranslation } from "react-i18next";

import { studySessionUrl } from "../controlUi";

interface OpenAtlasLinkProps {
  testId?: string;
  className?: string;
}

export function OpenAtlasLink({
  testId,
  className = "button-link",
}: OpenAtlasLinkProps) {
  const { t } = useTranslation();

  return (
    <a
      className={className}
      data-testid={testId}
      href={studySessionUrl()}
      target="_blank"
      rel="noreferrer"
    >
      {t("nav.openAtlas")}
    </a>
  );
}
