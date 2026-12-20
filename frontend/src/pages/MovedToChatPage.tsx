import { useTranslation } from "react-i18next";
import { MessageSquare } from "lucide-react";

import { OpenAtlasLink } from "../components/OpenAtlasLink";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "../components/ui/card";

interface MovedToChatPageProps {
  titleKey: string;
  leadKey: string;
}

export function MovedToChatPage({ titleKey, leadKey }: MovedToChatPageProps) {
  const { t } = useTranslation();

  return (
    <section
      className="mx-auto grid max-w-3xl gap-6"
      data-testid="chat-moved-notice"
    >
      <header className="space-y-2">
        <p className="text-xs font-bold uppercase tracking-[0.18em] text-primary">
          {t("moved.eyebrow")}
        </p>
        <h1 className="text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
          {t(titleKey)}
        </h1>
        <p className="max-w-2xl text-sm leading-relaxed text-muted-foreground">
          {t(leadKey)}
        </p>
      </header>

      <Card className="border-l-4 border-l-primary">
        <CardHeader>
          <div className="flex items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground">
              <MessageSquare className="size-5" aria-hidden="true" />
            </span>
            <CardTitle asChild>
              <h2>{t("moved.title")}</h2>
            </CardTitle>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm leading-relaxed text-muted-foreground">
            {t("moved.body")}
          </p>
          <div className="flex flex-wrap gap-2">
            <OpenAtlasLink testId="chat-moved-open-atlas" />
          </div>
        </CardContent>
      </Card>
    </section>
  );
}
