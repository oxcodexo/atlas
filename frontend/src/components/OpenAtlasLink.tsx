import { useTranslation } from "react-i18next";
import { ExternalLink } from "lucide-react";

import { studySessionUrl } from "../controlUi";
import { cn } from "../lib/utils";
import { Button, type ButtonProps } from "./ui/button";

interface OpenAtlasLinkProps {
  testId?: string;
  className?: string;
  variant?: ButtonProps["variant"];
  size?: ButtonProps["size"];
}

export function OpenAtlasLink({
  testId,
  className,
  variant = "default",
  size = "default",
}: OpenAtlasLinkProps) {
  const { t } = useTranslation();

  return (
    <Button asChild variant={variant} size={size} className={cn(className)}>
      <a
        data-testid={testId}
        href={studySessionUrl()}
        target="_blank"
        rel="noreferrer"
      >
        <ExternalLink aria-hidden="true" />
        <span>{t("nav.openAtlas")}</span>
      </a>
    </Button>
  );
}
