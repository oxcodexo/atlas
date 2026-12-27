import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus, Sparkles } from "lucide-react";

import { CreateWikiNoteDialog } from "../components/CreateWikiNoteDialog";
import { DraftWikiConceptDialog } from "../components/DraftWikiConceptDialog";
import { WikiLintPanel } from "../components/WikiLintPanel";
import { WikiSearch } from "../components/WikiSearch";
import { Button } from "../components/ui/button";
import { eyebrowClass, mutedClass } from "../lib/styles";

export function WikiIndexPage() {
  const { t } = useTranslation();
  const [createOpen, setCreateOpen] = useState(false);
  const [draftOpen, setDraftOpen] = useState(false);

  return (
    <section aria-labelledby="wiki-title" className="grid min-w-0 gap-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 max-w-3xl space-y-2">
          <p className={eyebrowClass}>{t("wiki.eyebrow")}</p>
          <h1
            id="wiki-title"
            className="m-0 text-3xl font-bold tracking-[-0.025em] text-foreground sm:text-4xl"
          >
            {t("wiki.title")}
          </h1>
          <p className={mutedClass}>{t("wiki.lead")}</p>
        </div>
        <div className="flex w-full flex-wrap items-start gap-2 self-start sm:w-auto sm:shrink-0 sm:self-auto">
          <Button
            type="button"
            data-testid="wiki-new-note-button"
            onClick={() => setCreateOpen(true)}
          >
            <Plus aria-hidden="true" />
            {t("wiki.create.title")}
          </Button>
          <Button
            type="button"
            variant="outline"
            data-testid="wiki-draft-concept-button"
            onClick={() => setDraftOpen(true)}
          >
            <Sparkles aria-hidden="true" />
            {t("wiki.draft.open")}
          </Button>
        </div>
      </header>

      <WikiSearch statusPanel={<WikiLintPanel />} />

      <CreateWikiNoteDialog open={createOpen} onOpenChange={setCreateOpen} />
      <DraftWikiConceptDialog open={draftOpen} onOpenChange={setDraftOpen} />
    </section>
  );
}
