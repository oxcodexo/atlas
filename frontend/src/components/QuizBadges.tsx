import { useTranslation } from "react-i18next";

import type { QuizSummary } from "../api";
import {
  QUIZ_DIFFICULTY_CLASS,
  QUIZ_STATUS_CLASS,
  quizDifficultyLabel,
  quizModeLabel,
  quizStatusLabel,
} from "../quizzes";

export function QuizBadges({ quiz }: { quiz: QuizSummary }) {
  const { t } = useTranslation();

  return (
    <div className="badges">
      <span className={`badge ${QUIZ_STATUS_CLASS[quiz.status]}`}>
        {quizStatusLabel(t, quiz.status)}
      </span>
      {quiz.tier === "exam-critical" ? (
        <span className="badge pending">
          {t("quizzes.badge.examCritical")}
        </span>
      ) : null}
      <span className={`badge ${QUIZ_DIFFICULTY_CLASS[quiz.difficulty]}`}>
        {quizDifficultyLabel(t, quiz.difficulty)}
      </span>
      <span className="badge neutral">{quizModeLabel(t, quiz.mode)}</span>
      {quiz.ai_generated ? (
        <span className="badge pending">{t("quizzes.badge.ai")}</span>
      ) : null}
    </div>
  );
}
