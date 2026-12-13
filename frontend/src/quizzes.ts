import type { TFunction } from "i18next";

import type {
  QuizDifficulty,
  QuizItemStatus,
  QuizMode,
  QuizStatus,
} from "./api";

export const QUIZ_MODES: QuizMode[] = [
  "multiple_choice",
  "numeric",
  "short_answer",
  "code",
];
export const QUIZ_STATUSES: QuizStatus[] = [
  "approved",
  "pending_review",
  "failed",
  "generating",
];
export const QUIZ_DIFFICULTIES: QuizDifficulty[] = ["easy", "medium", "hard"];

export const QUIZ_STATUS_CLASS: Record<QuizStatus, string> = {
  generating: "pending",
  approved: "ok",
  pending_review: "pending",
  failed: "down",
};

export const QUIZ_ITEM_STATUS_CLASS: Record<QuizItemStatus, string> = {
  approved: "ok",
  pending_review: "pending",
  rejected: "down",
};

export const QUIZ_DIFFICULTY_CLASS: Record<
  QuizDifficulty | "mixed",
  string
> = {
  easy: "ok",
  medium: "neutral",
  hard: "pending",
  mixed: "neutral",
};

export function quizModeLabel(t: TFunction, mode: QuizMode): string {
  return t(`quizzes.mode.${mode}`);
}

export function quizStatusLabel(t: TFunction, status: QuizStatus): string {
  return t(`quizzes.status.${status}`);
}

export function quizDifficultyLabel(
  t: TFunction,
  difficulty: QuizDifficulty | "mixed",
): string {
  return t(`quizzes.difficulty.${difficulty}`);
}

export function quizItemStatusLabel(
  t: TFunction,
  status: QuizItemStatus,
): string {
  return t(`quizzes.itemStatus.${status}`);
}

export function quizLanguageLabel(
  t: TFunction,
  language: "en" | "fr",
): string {
  return t(`quizzes.language.${language}`);
}
