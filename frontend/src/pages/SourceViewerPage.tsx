import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import {
  ApiError,
  archiveSource,
  getSource,
  reingestSource,
  uploadSourceVersion,
  type Source,
  type SourceBlock,
  type SourcePage,
  type SourceStatus,
} from "../api";

const STATUS_LABELS: Record<SourceStatus, string> = {
  queued: "En attente",
  processing: "Ingestion…",
  ready: "Prêt",
  failed: "Échec",
  superseded: "Remplacé",
  archived: "Archivé",
};

const STATUS_CLASS: Record<SourceStatus, string> = {
  queued: "pending",
  processing: "pending",
  ready: "ok",
  failed: "down",
  superseded: "neutral",
  archived: "neutral",
};

const ENGINE_LABELS: Record<string, string> = {
  docling: "Docling",
  llamaparse: "LlamaParse",
};

type BoundingBox = [number, number, number, number];

function parseBoundingBox(value: string | null): BoundingBox | null {
  if (!value) {
    return null;
  }
  let numbers: unknown = null;
  try {
    numbers = JSON.parse(value);
  } catch {
    numbers = value.split(",").map((part) => Number(part.trim()));
  }
  if (
    !Array.isArray(numbers) ||
    numbers.length !== 4 ||
    !numbers.every((item) => typeof item === "number" && Number.isFinite(item))
  ) {
    return null;
  }
  const [x0, y0, x1, y1] = numbers;
  return [
    Math.min(Math.max(x0, 0), 1),
    Math.min(Math.max(y0, 0), 1),
    Math.min(Math.max(x1, 0), 1),
    Math.min(Math.max(y1, 0), 1),
  ];
}

function normalize(value: string): string {
  return value.toLocaleLowerCase("fr").replace(/\s+/g, " ").trim();
}

function blockMatchingQuote(page: SourcePage, quote: string): SourceBlock | null {
  const needle = normalize(quote);
  if (!needle) {
    return null;
  }
  return (
    page.blocks.find(
      (block) => block.bbox !== null && normalize(block.text).includes(needle),
    ) ?? null
  );
}

export function SourceViewerPage() {
  const { sourceId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const [source, setSource] = useState<Source | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [versionFile, setVersionFile] = useState<File | null>(null);
  const [versionError, setVersionError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async () => {
    try {
      const body = await getSource(sourceId);
      setSource(body);
      setError(null);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Impossible de charger cette source.",
      );
    } finally {
      setLoading(false);
    }
  }, [sourceId]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (source === null) {
      return;
    }
    if (source.status !== "queued" && source.status !== "processing") {
      return;
    }
    const timer = window.setInterval(() => {
      void load();
    }, 2_000);
    return () => window.clearInterval(timer);
  }, [load, source]);

  const pages = source?.pages ?? [];
  const pageParam = Number(searchParams.get("page") ?? "1");
  const selectedPage =
    pages.find((page) => page.page_number === pageParam) ?? pages[0] ?? null;

  const quote = searchParams.get("quote");
  const bbox = useMemo(
    () => parseBoundingBox(searchParams.get("bbox")),
    [searchParams],
  );
  const quoteBlock = useMemo(
    () => (selectedPage && quote ? blockMatchingQuote(selectedPage, quote) : null),
    [quote, selectedPage],
  );
  const highlight: BoundingBox | null = bbox ?? (quoteBlock?.bbox ?? null);

  function selectPage(pageNumber: number) {
    setSearchParams({ page: String(pageNumber) });
    setCopied(false);
  }

  function selectBlock(block: SourceBlock) {
    if (block.bbox === null) {
      return;
    }
    const next = new URLSearchParams(searchParams);
    next.set("page", String(selectedPage?.page_number ?? 1));
    next.set("bbox", block.bbox.join(","));
    setSearchParams(next);
    setCopied(false);
  }

  async function handleReingest() {
    if (source === null) {
      return;
    }
    setBusy(true);
    try {
      await reingestSource(source.id);
      await load();
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Le réingestion a échoué.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleArchive() {
    if (source === null || !window.confirm(`Archiver « ${source.title} » ?`)) {
      return;
    }
    setBusy(true);
    try {
      await archiveSource(source.id);
      await load();
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "L'archivage a échoué.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleVersionUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (source === null || versionFile === null) {
      setVersionError("Choisissez le fichier de remplacement.");
      return;
    }
    setVersionError(null);
    setBusy(true);
    try {
      const created = await uploadSourceVersion(source.id, versionFile);
      setVersionFile(null);
      const input = form.querySelector<HTMLInputElement>('input[type="file"]');
      if (input) {
        input.value = "";
      }
      window.location.assign(`/sources/${created.id}`);
    } catch (caught) {
      setVersionError(
        caught instanceof ApiError
          ? caught.message
          : "Le remplacement a échoué.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function copyCitation() {
    if (source === null || selectedPage === null) {
      return;
    }
    const params = new URLSearchParams({ page: String(selectedPage.page_number) });
    if (highlight) {
      params.set("bbox", highlight.join(","));
    }
    if (quote) {
      params.set("quote", quote);
    }
    const url = `${window.location.origin}/sources/${source.id}?${params.toString()}`;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  if (loading && source === null) {
    return <p className="muted">Chargement de la source…</p>;
  }

  if (error && source === null) {
    return (
      <section className="page-section">
        <p className="form-error" role="alert">
          {error}
        </p>
        <Link to="/sources">← Retour aux sources</Link>
      </section>
    );
  }

  if (source === null) {
    return <p className="muted">Source introuvable.</p>;
  }

  const job = source.job;
  const inFlight = source.status === "queued" || source.status === "processing";

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">
            <Link to="/sources">Sources</Link> / {source.course.toUpperCase()}
          </p>
          <h1>{source.title}</h1>
          <p className="muted">
            {source.filename} · v{source.version} ·{" "}
            {source.page_count !== null ? `${source.page_count} page(s)` : "pages inconnues"} ·{" "}
            <span className={`badge ${STATUS_CLASS[source.status]}`}>
              {STATUS_LABELS[source.status]}
            </span>
          </p>
        </div>
        <div className="source-actions">
          <button type="button" className="ghost" onClick={() => void copyCitation()} disabled={!selectedPage}>
            {copied ? "Lien copié" : "Copier le lien de citation"}
          </button>
          <button type="button" className="ghost" onClick={() => void handleReingest()} disabled={busy || inFlight}>
            Réingérer
          </button>
          {source.status !== "archived" ? (
            <button type="button" className="ghost danger" onClick={() => void handleArchive()} disabled={busy}>
              Archiver
            </button>
          ) : null}
        </div>
      </header>

      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {job ? (
        <article className="panel">
          <div className="job-heading">
            <h2>Tâche d'ingestion</h2>
            <span className={`badge ${job.status === "succeeded" ? "ok" : job.status === "dead" || job.status === "failed" ? "down" : "pending"}`}>
              {job.status} · {job.progress}%
            </span>
          </div>
          <div className="job-progress" aria-hidden="true">
            <span style={{ width: `${job.progress}%` }} />
          </div>
          <p className="muted job-caption">
            Essaie {job.attempts}/{job.max_attempts}
            {job.stage ? ` · ${job.stage}` : ""}
            {job.finished_at ? ` · terminée le ${new Date(job.finished_at).toLocaleString("fr-FR")}` : ""}
          </p>
          {job.last_error ? (
            <p className="job-error" role="status">
              {job.last_error}
            </p>
          ) : null}
        </article>
      ) : null}

      <div className="source-viewer">
        <aside className="panel page-list" aria-label="Pages de la source">
          <h2>Pages</h2>
          {pages.length === 0 ? <p className="muted">Aucune page extraite.</p> : null}
          <ol>
            {pages.map((page) => (
              <li key={page.id}>
                <button
                  type="button"
                  className={page.page_number === selectedPage?.page_number ? "page-link active" : "page-link"}
                  onClick={() => selectPage(page.page_number)}
                >
                  <span>Page {page.page_number}</span>
                  <span className={`badge ${page.quality_status === "pass" ? "ok" : "down"}`}>
                    {ENGINE_LABELS[page.engine] ?? page.engine}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </aside>

        <div className="viewer-main">
          {selectedPage ? (
            <>
              <article className="panel">
                <div className="viewer-heading">
                  <h2>Page {selectedPage.page_number}</h2>
                  <span className="muted">
                    {ENGINE_LABELS[selectedPage.engine] ?? selectedPage.engine} · qualité{" "}
                    {Math.round(selectedPage.quality_score * 100)}%
                    {selectedPage.language ? ` · ${selectedPage.language.toUpperCase()}` : ""}
                  </span>
                </div>
                <p className="muted viewer-hint">
                  Page reconstruite à partir des blocs extraits. La zone encadrée
                  correspond au passage cité ; cliquez un bloc pour le surligner.
                </p>
                <div
                  className="page-preview"
                  style={{
                    aspectRatio:
                      selectedPage.width && selectedPage.height
                        ? `${selectedPage.width} / ${selectedPage.height}`
                        : "1 / 1.414",
                  }}
                >
                  {selectedPage.blocks.map((block, index) =>
                    block.bbox === null ? null : (
                      <button
                        type="button"
                        key={`${block.kind}-${index}`}
                        className={`page-block ${block.kind}`}
                        style={{
                          left: `${block.bbox[0] * 100}%`,
                          top: `${block.bbox[1] * 100}%`,
                          width: `${Math.max(block.bbox[2] - block.bbox[0], 0.005) * 100}%`,
                          height: `${Math.max(block.bbox[3] - block.bbox[1], 0.005) * 100}%`,
                        }}
                        title={block.text.slice(0, 200)}
                        onClick={() => selectBlock(block)}
                      />
                    ),
                  )}
                  {highlight ? (
                    <span
                      className="bbox-highlight"
                      style={{
                        left: `${highlight[0] * 100}%`,
                        top: `${highlight[1] * 100}%`,
                        width: `${Math.max(highlight[2] - highlight[0], 0.005) * 100}%`,
                        height: `${Math.max(highlight[3] - highlight[1], 0.005) * 100}%`,
                      }}
                      data-testid="bbox-highlight"
                    />
                  ) : null}
                </div>
                {quote ? (
                  <blockquote className="quote">
                    « {quote} »
                    {quoteBlock === null && !bbox ? (
                      <span className="muted"> — passage non localisé dans les blocs.</span>
                    ) : null}
                  </blockquote>
                ) : null}
              </article>

              <article className="panel">
                <h2>Texte extrait</h2>
                <pre className="extracted">{selectedPage.markdown || selectedPage.text || "Page vide."}</pre>
              </article>

              <article className="panel">
                <h2>Blocs</h2>
                <ul className="block-list">
                  {selectedPage.blocks.length === 0 ? (
                    <li className="muted">Aucun bloc positionné.</li>
                  ) : null}
                  {selectedPage.blocks.map((block, index) => (
                    <li key={`${block.kind}-${index}`}>
                      <button
                        type="button"
                        className="block-link"
                        onClick={() => selectBlock(block)}
                        disabled={block.bbox === null}
                      >
                        <span className={`badge ${block.kind === "table" ? "pending" : block.kind === "formula" ? "neutral" : "ok"}`}>
                          {block.kind}
                        </span>
                        <span>{block.text.slice(0, 300)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </article>
            </>
          ) : (
            <article className="panel note">
              <p className="muted">
                {inFlight
                  ? "L'ingestion est en cours. Les pages apparaîtront ici automatiquement."
                  : "Aucune page disponible pour cette source."}
              </p>
            </article>
          )}
        </div>
      </div>

      <article className="panel">
        <h2>Remplacer le fichier</h2>
        <p className="muted">
          Un fichier différent crée une nouvelle version. L'ancienne version
          reste consultable pour les citations existantes.
        </p>
        <form className="version-form" onSubmit={(event) => void handleVersionUpload(event)}>
          <input
            type="file"
            accept=".pdf,.docx,.pptx,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp"
            onChange={(event) => setVersionFile(event.target.files?.[0] ?? null)}
          />
          <button type="submit" className="primary" disabled={busy || versionFile === null}>
            Créer la version suivante
          </button>
          {versionError ? (
            <p className="form-error" role="alert">
              {versionError}
            </p>
          ) : null}
        </form>
      </article>
    </section>
  );
}
