import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  getConfiguredControlUiOrigin,
  loadPublicConfig,
  studySessionUrl,
  subscribePublicConfig,
} from "../controlUi";
import { cn } from "../lib/utils";
import { Button, type ButtonProps } from "./ui/button";

interface OpenAtlasLinkProps {
  testId?: string;
  className?: string;
  variant?: ButtonProps["variant"];
  size?: ButtonProps["size"];
}

function useConfiguredControlUiOrigin(): string | null {
  const [configuredOrigin, setConfiguredOrigin] = useState<string | null>(
    getConfiguredControlUiOrigin,
  );

  useEffect(() => {
    const unsubscribe = subscribePublicConfig(() => {
      setConfiguredOrigin(getConfiguredControlUiOrigin());
    });
    setConfiguredOrigin(getConfiguredControlUiOrigin());
    void loadPublicConfig();
    return unsubscribe;
  }, []);

  return configuredOrigin;
}

export function OpenAtlasLink({
  testId,
  className,
  variant = "default",
  size = "default",
}: OpenAtlasLinkProps) {
  const { t } = useTranslation();
  const configuredOrigin = useConfiguredControlUiOrigin();

  return (
    <Button asChild variant={variant} size={size} className={cn(className)}>
      <a
        data-testid={testId}
        href={studySessionUrl(window.location, null, configuredOrigin)}
        target="_blank"
        rel="noreferrer"
      >
        <span>{t("nav.openAtlas")}</span>
      </a>
    </Button>
  );
}
