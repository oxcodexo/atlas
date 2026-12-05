import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  ApiError,
  archiveSource,
  listSources,
  reingestSource,
  uploadSource,
  type Source,
  type SourceCourse,
  type SourceKind,
  type SourceSensitivity,
  type SourceStatus,
} from "../api";

const COURSES: { value: SourceCourse; label: string }[] = [
  { value: "ada", label: "ADA — Algorithmique et structures de données" },
  { value: "euler", label: "EULER — Mathématiques" },
  { value: "turing", label: "TURING — Informatique théorique" },
  { value: "codd", label: "CODD — Bases de données" },
  { value: "shannon", label: "SHANNON — Réseaux" },
  { value: "berners", label: "BERNERS — Web" },
];

const KINDS: { value: SourceKind; label: string }[] = [
  { value: "slides", label: "Diapositives" },
  { value: "td", label: "TD / exercices" },
  { value: "exam", label: "Examen" },
  { value: "external", label: "Référence externe" },
  { value: "notes", label: "Notes personnelles" },
];

const SENSITIVITIES: { value: SourceSensitivity; label: string }[] = [
  { value: "course", label: "Cours — envoi cloud et LlamaParse autorisés" },
  { value: "personal", label: "Personnel — conversion locale uniquement" },
  { value: "restricted", label: "Restreint — conversion locale uniquement" },
];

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

const JOB_LABELS: Record<string, string> = {
  queued: "en file",
  running: "en cours",
  succeeded: "réussie",
  failed: "échouée",
  dead: "abandonnée",
  cancelled: "annulée",
};

function formatBytes(size: number): string {
  if (size < 1024) {
    return `${size} o`;
  }
  if (size < 1024 * 1024) {
    return `${(size / 1024).toFixed(1)} Ko`;
  }
  return `${(size / (1024 * 1024)).toFixed(1)} Mo`;
}

export function SourcesPage() {
  const [sources, setSources] = useState<Source[]>([]);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [course, setCourse] = useState<SourceCourse>("ada");
  const [kind, setKind] = useState<SourceKind>("slides");
  const [sensitivity, setSensitivity] = useState<SourceSensitivity>("course");
  const [uploading, setUploading] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const body = await listSources(includeArchived);
      setSources(body.items);
      setError(null);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Impossible de charger les sources.",
      );
    } finally {
      setLoading(false);
    }
  }, [includeArchived]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const active = sources.some(
      (source) => source.status === "queued" || source.status === "processing",
    );
    if (!active) {
      return;
    }
    const timer = window.setInterval(() => {
      void load();
    }, 2_000);
    return () => window.clearInterval(timer);
  }, [load, sources]);

  async function handleUpload(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (file === null) {
      setFormError("Choisissez un fichier PDF, DOCX, PPTX ou image.");
      return;
    }
    setUploading(true);
    setFormError(null);
    try {
      await uploadSource({
        file,
        title: title.trim() || file.name,
        course,
        kind,
        sensitivity,
      });
      setFile(null);
      setTitle("");
      const input = form.querySelector<HTMLInputElement>('input[type="file"]');
      if (input) {
        input.value = "";
      }
      await load();
    } catch (caught) {
      setFormError(
        caught instanceof ApiError
          ? caught.message
          : "L'import du fichier a échoué.",
      );
    } finally {
      setUploading(false);
    }
  }

  async function handleReingest(source: Source) {
    setBusyId(source.id);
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
      setBusyId(null);
    }
  }

  async function handleArchive(source: Source) {
    if (!window.confirm(`Archiver « ${source.title} » ?`)) {
      return;
    }
    setBusyId(source.id);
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
      setBusyId(null);
    }
  }

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Ingestion</p>
          <h1>Sources</h1>
          <p className="muted">
            Importez un PDF, un DOCX, un PPTX ou une image. Docling extrait le
            texte, les tableaux et les formules page par page ; LlamaParse ne
            reçoit que les pages du cours qui échouent au contrôle de qualité,
            et seulement si une clé est configurée.
          </p>
        </div>
      </header>

      <article className="panel">
        <h2>Importer un document</h2>
        <form className="source-form" onSubmit={(event) => void handleUpload(event)}>
          <label>
            Fichier
            <input
              type="file"
              accept=".pdf,.docx,.pptx,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            />
          </label>
          <label>
            Titre
            <input
              type="text"
              value={title}
              maxLength={300}
              placeholder="ADA — jeu de diapositives"
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <label>
            Cours
            <select value={course} onChange={(event) => setCourse(event.target.value as SourceCourse)}>
              {COURSES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Type
            <select value={kind} onChange={(event) => setKind(event.target.value as SourceKind)}>
              {KINDS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="form-span">
            Sensibilité
            <select
              value={sensitivity}
              onChange={(event) => setSensitivity(event.target.value as SourceSensitivity)}
            >
              {SENSITIVITIES.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          {formError ? (
            <p className="form-error form-span" role="alert">
              {formError}
            </p>
          ) : null}
          <div className="form-span form-actions">
            <button type="submit" className="primary" disabled={uploading}>
              {uploading ? "Import en cours…" : "Importer et ingérer"}
            </button>
            <span className="muted">
              PDF, DOCX, PPTX, PNG, JPEG, WebP, TIFF ou BMP.
            </span>
          </div>
        </form>
      </article>

      <div className="list-heading">
        <h2>Documents importés</h2>
        <label className="inline-check">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(event) => setIncludeArchived(event.target.checked)}
          />
          Afficher les sources archivées
        </label>
      </div>

      {loading ? <p className="muted">Chargement des sources…</p> : null}
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}

      {!loading && sources.length === 0 ? (
        <article className="panel note">
          <p className="muted">
            Aucune source pour l'instant. Importez un premier document ADA pour
            lancer la chaîne d'ingestion.
          </p>
        </article>
      ) : null}

      <div className="source-list">
        {sources.map((source) => (
          <SourceCard
            key={source.id}
            source={source}
            busy={busyId === source.id}
            onReingest={() => void handleReingest(source)}
            onArchive={() => void handleArchive(source)}
          />
        ))}
      </div>
    </section>
  );
}

function SourceCard({
  source,
  busy,
  onReingest,
  onArchive,
}: {
  source: Source;
  busy: boolean;
  onReingest: () => void;
  onArchive: () => void;
}) {
  const job = source.job;
  const inFlight = source.status === "queued" || source.status === "processing";
  const courseLabel =
    COURSES.find((item) => item.value === source.course)?.label ?? source.course;

  return (
    <article className="panel source-card" data-testid={`source-${source.id}`}>
      <div className="source-card-main">
        <div>
          <div className="source-card-heading">
            <Link to={`/sources/${source.id}`} className="source-title">
              {source.title}
            </Link>
            <span className={`badge ${STATUS_CLASS[source.status]}`}>
              {STATUS_LABELS[source.status]}
            </span>
            {source.version > 1 ? (
              <span className="badge neutral">v{source.version}</span>
            ) : null}
          </div>
          <p className="muted source-meta">
            {courseLabel} · {KINDS.find((item) => item.value === source.kind)?.label ?? source.kind}
            {" · "}
            {source.sensitivity === "course" ? "Cours" : source.sensitivity === "personal" ? "Personnel" : "Restreint"}
            {" · "}
            {formatBytes(source.size_bytes)}
            {source.page_count !== null ? ` · ${source.page_count} page(s)` : ""}
          </p>
          <p className="muted source-file">
            <code>{source.filename}</code> · SHA-256 <code>{source.sha256.slice(0, 12)}…</code>
          </p>
        </div>

        <div className="source-actions">
          <Link className="ghost" to={`/sources/${source.id}`}>
            Ouvrir
          </Link>
          <button type="button" className="ghost" onClick={onReingest} disabled={busy || inFlight}>
            {busy ? "…" : "Réingérer"}
          </button>
          {source.status !== "archived" ? (
            <button type="button" className="ghost danger" onClick={onArchive} disabled={busy}>
              Archiver
            </button>
          ) : null}
        </div>
      </div>

      {job ? (
        <div className="job-row">
          <div className="job-progress" aria-hidden="true">
            <span style={{ width: `${job.progress}%` }} />
          </div>
          <span className="muted job-caption">
            Tâche {JOB_LABELS[job.status] ?? job.status} · {job.progress}%
            {job.stage ? ` · ${job.stage}` : ""}
            {job.status === "queued" && job.last_error ? " · nouvel essai programmé" : ""}
          </span>
          {job.last_error ? (
            <p className="job-error" role="status">
              {job.last_error}
            </p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
