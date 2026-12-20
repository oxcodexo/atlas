import type { SourceKind } from "./api";

const KIND_KEYWORDS: Array<[SourceKind, string[]]> = [
  [
    "exam",
    [
      "exam",
      "examen",
      "final",
      "midterm",
      "partiel",
      "controle",
      "contrôle",
      "test",
    ],
  ],
  [
    "td",
    [
      "td",
      "tp",
      "tutorial",
      "tutorials",
      "exercise",
      "exercises",
      "exercice",
      "exercices",
      "pratique",
      "lab",
      "labs",
      "worksheet",
    ],
  ],
  ["notes", ["notes", "note", "perso", "personal", "brouillon"]],
  [
    "external",
    [
      "external",
      "externe",
      "reference",
      "référence",
      "annexe",
      "reading",
      "lecture",
    ],
  ],
  [
    "slides",
    [
      "slides",
      "slide",
      "diapos",
      "diapo",
      "diaporama",
      "deck",
      "cours",
      "presentation",
      "présentation",
      "cm",
    ],
  ],
];

const IMAGE_SUFFIXES = new Set([
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".tif",
  ".tiff",
  ".bmp",
]);

export const SUPPORTED_ACCEPT =
  ".pdf,.docx,.pptx,.md,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp";

function baseName(filename: string): string {
  return filename.split(/[\\/]/).pop() ?? filename;
}

function splitExtension(filename: string): { stem: string; suffix: string } {
  const name = baseName(filename);
  const dot = name.lastIndexOf(".");
  if (dot <= 0) {
    return { stem: name, suffix: "" };
  }
  return { stem: name.slice(0, dot), suffix: name.slice(dot).toLowerCase() };
}

export function detectTitle(filename: string): string {
  const { stem } = splitExtension(filename);
  const cleaned = stem
    .replace(/[_\-.]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!cleaned) {
    return "Document";
  }
  return (cleaned[0].toUpperCase() + cleaned.slice(1)).slice(0, 300);
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function detectKind(filename: string): SourceKind {
  const name = baseName(filename).toLowerCase();
  const { stem, suffix } = splitExtension(name);
  for (const [kind, keywords] of KIND_KEYWORDS) {
    for (const keyword of keywords) {
      const pattern = new RegExp(
        `(?<![a-z])${escapeRegExp(keyword)}(?![a-z])`,
      );
      if (pattern.test(stem)) {
        return kind;
      }
    }
  }
  if (suffix === ".pptx" || suffix === ".pdf") {
    return "slides";
  }
  if (suffix === ".docx" || suffix === ".md" || IMAGE_SUFFIXES.has(suffix)) {
    return "notes";
  }
  return "notes";
}
