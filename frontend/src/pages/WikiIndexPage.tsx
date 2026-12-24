import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus, Sparkles } from "lucide-react";

import { CreateWikiNoteDialog } from "../components/CreateWikiNoteDialog";
import { DraftWikiConceptDialog } from "../components/DraftWikiConceptDialog";
import { WikiLintPanel } from "../components/WikiLintPanel";
import { WikiSearch } from "../components/WikiSearch";
import { Button } from "../components/ui/button";

export function WikiIndexPage() {
  const { t } = useTranslation();
  const [createOpen, setCreateOpen] = useState(false);
  const [draftOpen, setDraftOpen] = useState(false);

  return (
    <section className="grid gap-5">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0 max-w-3xl space-y-2">
          <p className="m-0 text-xs font-bold uppercase tracking-[0.18em] text-primary">
            {t("wiki.eyebrow")}
          </p>
          <h1 className="m-0 text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
            {t("wiki.title")}
          </h1>
          <p className="m-0 text-sm leading-relaxed text-muted-foreground">
            {t("wiki.lead")}
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-start gap-2 self-start sm:self-auto">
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
