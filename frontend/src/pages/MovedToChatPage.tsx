import { useTranslation } from "react-i18next";
import { MessageSquare } from "lucide-react";

import { OpenAtlasLink } from "../components/OpenAtlasLink";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "../components/ui/card";
import { eyebrowClass } from "../lib/styles";

interface MovedToChatPageProps {
  titleKey: string;
  leadKey: string;
}

export function MovedToChatPage({ titleKey, leadKey }: MovedToChatPageProps) {
  const { t } = useTranslation();

  return (
    <section
      className="mx-auto grid w-full max-w-3xl min-w-0 grid-cols-1 gap-6"
      data-testid="chat-moved-notice"
    >
      <header className="min-w-0 space-y-2">
        <p className={eyebrowClass}>{t("moved.eyebrow")}</p>
        <h1 className="m-0 break-words text-3xl font-extrabold tracking-[-0.03em] text-foreground sm:text-4xl">
          {t(titleKey)}
        </h1>
        <p className="m-0 max-w-2xl break-words text-sm leading-relaxed text-muted-foreground sm:text-base">
          {t(leadKey)}
        </p>
      </header>

      <Card className="min-w-0 overflow-hidden border-l-4 border-l-primary">
        <CardHeader className="pb-4">
          <div className="flex min-w-0 items-center gap-3">
            <span
              className="grid size-10 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground ring-1 ring-inset ring-primary/15"
              aria-hidden="true"
            >
              <MessageSquare className="size-5" />
            </span>
            <CardTitle asChild className="min-w-0">
              <h2 className="break-words">{t("moved.title")}</h2>
            </CardTitle>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="m-0 break-words text-sm leading-relaxed text-muted-foreground">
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
