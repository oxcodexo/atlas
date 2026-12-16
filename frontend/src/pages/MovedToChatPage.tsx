import { useTranslation } from "react-i18next";

import { OpenAtlasLink } from "../components/OpenAtlasLink";

interface MovedToChatPageProps {
  titleKey: string;
  leadKey: string;
}

export function MovedToChatPage({ titleKey, leadKey }: MovedToChatPageProps) {
  const { t } = useTranslation();

  return (
    <section className="page-section" data-testid="chat-moved-notice">
      <header className="page-heading">
        <div>
          <p className="eyebrow">{t("moved.eyebrow")}</p>
          <h1>{t(titleKey)}</h1>
          <p className="muted">{t(leadKey)}</p>
        </div>
      </header>

      <article className="panel note">
        <h2>{t("moved.title")}</h2>
        <p className="muted">{t("moved.body")}</p>
        <div className="link-stack">
          <OpenAtlasLink testId="chat-moved-open-atlas" />
        </div>
      </article>
    </section>
  );
}
