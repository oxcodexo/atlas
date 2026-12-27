import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { getConnectInfo, type ConnectInfo } from "../api";
import { BrandMark } from "../components/BrandMark";
import { ThemeMenu } from "../components/ThemeMenu";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { ErrorState, LoadingState } from "../components/ui/state";
import { copyText } from "../lib/clipboard";
import { hintClass, sectionTitleClass } from "../lib/styles";

const KEY = "YOUR_ATLAS_KEY";
const codeClass =
  "m-0 min-w-0 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/30 p-3 font-mono text-xs leading-relaxed text-foreground";

function snippets(url: string): Record<string, string> {
  return {
    chatgpt: url,
    claude: url,
    "claude-code": `claude mcp add --transport http atlas ${url} --header "Authorization: Bearer ${KEY}"`,
    opencode: JSON.stringify(
      {
        mcp: {
          atlas: {
            type: "remote",
            url,
            headers: { Authorization: `Bearer ${KEY}` },
          },
        },
      },
      null,
      2,
    ),
    grok: `${url}\nAuthorization: Bearer ${KEY}`,
    generic: `${url}\nAuthorization: Bearer ${KEY}`,
  };
}

export function ConnectPage() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<ConnectInfo | null>(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    getConnectInfo()
      .then(setInfo)
      .catch(() => setFailed(true));
  }, []);

  return (
    <main className="mx-auto grid w-full max-w-3xl min-w-0 grid-cols-1 gap-4 p-4">
      <header className="flex items-center justify-between gap-3">
        <BrandMark />
        <ThemeMenu />
      </header>
      <h1 className="m-0 text-2xl font-bold text-foreground">
        {t("connect.title")}
      </h1>
      <p className={hintClass}>{t("connect.lead")}</p>
      {failed ? <ErrorState message={t("connect.loadFailed")} /> : null}
      {!info && !failed ? <LoadingState label={t("connect.loading")} /> : null}
      {info ? (
        <>
          <Card className="grid min-w-0 gap-2 p-5">
            <h2 className={sectionTitleClass}>{t("connect.url")}</h2>
            <pre className={codeClass} data-testid="connect-mcp-url">
              {info.mcp_url}
            </pre>
          </Card>
          <Card className="grid min-w-0 gap-2 p-5" data-testid="connect-access">
            <h2 className={sectionTitleClass}>{t("connect.accessTitle")}</h2>
            <p className={hintClass}>{t("connect.accessConsent")}</p>
            <p className={hintClass}>{t("connect.accessWidening")}</p>
            <p className={hintClass}>{t("connect.accessRevoke")}</p>
          </Card>
          {Object.entries(snippets(info.mcp_url)).map(([client, snippet]) => (
            <Card
              key={client}
              className="grid min-w-0 gap-2 p-5"
              data-testid={`connect-client-${client}`}
            >
              <h2 className={sectionTitleClass}>
                {t(`connect.client.${client}.title`)}
              </h2>
              <p className={hintClass}>{t(`connect.client.${client}.steps`)}</p>
              <pre className={codeClass}>{snippet}</pre>
            </Card>
          ))}
          <Card className="grid min-w-0 gap-2 p-5">
            <h2 className={sectionTitleClass}>{t("connect.prompt")}</h2>
            <pre className={codeClass} data-testid="connect-prompt">
              {info.prompt}
            </pre>
            <div>
              <Button
                type="button"
                variant="outline"
                onClick={() => void copyText(info.prompt).then(setCopied)}
              >
                {copied
                  ? t("settings.friendKeys.copied")
                  : t("settings.friendKeys.copyPrompt")}
              </Button>
            </div>
          </Card>
        </>
      ) : null}
    </main>
  );
}
