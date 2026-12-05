import type {
  SourceCourse,
  SourceKind,
  SourceSensitivity,
  SourceStatus,
} from "./api";

export const COURSES: { value: SourceCourse; label: string; title: string }[] = [
  {
    value: "ada",
    label: "ADA",
    title: "Programmation Python & Structures de Données",
  },
  {
    value: "euler",
    label: "EULER",
    title: "Mathématiques Appliquées à l'IA",
  },
  {
    value: "turing",
    label: "TURING",
    title: "Fondements de l'IA et du Machine Learning",
  },
  {
    value: "codd",
    label: "CODD",
    title: "Bases de Données SQL & NoSQL",
  },
  {
    value: "shannon",
    label: "SHANNON",
    title: "Compétence Numérique & Culture IA",
  },
  {
    value: "berners",
    label: "BERNERS",
    title: "Développement Web & API REST Hybride",
  },
];

export const KINDS: { value: SourceKind; label: string }[] = [
  { value: "slides", label: "Diapositives" },
  { value: "td", label: "TD / exercices" },
  { value: "exam", label: "Examen" },
  { value: "external", label: "Référence externe" },
  { value: "notes", label: "Notes personnelles" },
];

export const SENSITIVITIES: { value: SourceSensitivity; label: string }[] = [
  { value: "course", label: "Cours — envoi cloud et LlamaParse autorisés" },
  { value: "personal", label: "Personnel — conversion locale uniquement" },
  { value: "restricted", label: "Restreint — conversion locale uniquement" },
];

export const SOURCE_STATUS_LABELS: Record<SourceStatus, string> = {
  queued: "En attente",
  processing: "Ingestion…",
  ready: "Prêt",
  failed: "Échec",
  superseded: "Remplacé",
  archived: "Archivé",
};

export const SOURCE_STATUS_CLASS: Record<SourceStatus, string> = {
  queued: "pending",
  processing: "pending",
  ready: "ok",
  failed: "down",
  superseded: "neutral",
  archived: "neutral",
};

export const JOB_STATUS_LABELS: Record<string, string> = {
  queued: "en file",
  running: "en cours",
  succeeded: "réussie",
  failed: "échouée",
  dead: "abandonnée",
  cancelled: "annulée",
};

export const ENGINE_LABELS: Record<string, string> = {
  docling: "Docling",
  llamaparse: "LlamaParse",
};

export function isSourceInFlight(status: SourceStatus): boolean {
  return status === "queued" || status === "processing";
}

export function kindLabel(kind: SourceKind): string {
  return KINDS.find((item) => item.value === kind)?.label ?? kind;
}

export function sensitivityLabel(sensitivity: SourceSensitivity): string {
  return sensitivity === "course"
    ? "Cours"
    : sensitivity === "personal"
      ? "Personnel"
      : "Restreint";
}
