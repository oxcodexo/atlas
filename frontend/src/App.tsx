import { useTranslation } from "react-i18next";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { useAuth } from "./auth";
import { LoadingScreen } from "./components/LoadingScreen";
import { AppLayout } from "./pages/AppLayout";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { LoginPage } from "./pages/LoginPage";
import { MovedToChatPage } from "./pages/MovedToChatPage";
import { ProgressConceptPage } from "./pages/ProgressConceptPage";
import { ProgressPage } from "./pages/ProgressPage";
import { QuizDetailPage } from "./pages/QuizDetailPage";
import { QuizIndexPage } from "./pages/QuizIndexPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SourcesPage } from "./pages/SourcesPage";
import { SourceViewerPage } from "./pages/SourceViewerPage";
import { SystemPage } from "./pages/SystemPage";
import { WikiIndexPage } from "./pages/WikiIndexPage";
import { WikiPageView } from "./pages/WikiPageView";
import { WIKI_SEARCH_URL_KEYS } from "./wiki";

function LegacySearchRedirect() {
  const location = useLocation();
  const incoming = new URLSearchParams(location.search);
  const outgoing = new URLSearchParams();
  for (const key of WIKI_SEARCH_URL_KEYS) {
    const value = incoming.get(key);
    if (value) {
      outgoing.set(key, value);
    }
  }
  const search = outgoing.toString();
  return <Navigate to={`/wiki${search ? `?${search}` : ""}`} replace />;
}

function ProtectedRoutes() {
  const { t } = useTranslation();
  const { status } = useAuth();
  const location = useLocation();

  if (status === "loading") {
    return <LoadingScreen label={t("common.loadingSession")} />;
  }

  if (status === "anonymous") {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }

  return <AppLayout />;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoutes />}>
        <Route
          path="/"
          element={
            <MovedToChatPage
              titleKey="moved.dashboard.title"
              leadKey="moved.dashboard.lead"
            />
          }
        />
        <Route
          path="/dashboard"
          element={
            <MovedToChatPage
              titleKey="moved.dashboard.title"
              leadKey="moved.dashboard.lead"
            />
          }
        />
        <Route path="/sources" element={<SourcesPage />} />
        <Route path="/sources/:sourceId" element={<SourceViewerPage />} />
        <Route path="/search" element={<LegacySearchRedirect />} />
        <Route path="/wiki" element={<WikiIndexPage />} />
        <Route path="/wiki/:pageId" element={<WikiPageView />} />
        <Route path="/quizzes" element={<QuizIndexPage />} />
        <Route path="/quizzes/:quizId" element={<QuizDetailPage />} />
        <Route path="/progress" element={<ProgressPage />} />
        <Route
          path="/progress/concepts/:conceptId"
          element={<ProgressConceptPage />}
        />
        <Route
          path="/review"
          element={<Navigate to="/system/approvals" replace />}
        />
        <Route path="/system" element={<SystemPage />} />
        <Route path="/system/approvals" element={<ApprovalsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/wiki" replace />} />
    </Routes>
  );
}
