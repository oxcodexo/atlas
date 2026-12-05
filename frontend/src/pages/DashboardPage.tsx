import { Link } from "react-router-dom";

import { useAuth } from "../auth";

export function DashboardPage() {
  const { user } = useAuth();

  return (
    <section className="page-section">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Phase 0 · walking skeleton</p>
          <h1>Tableau de bord</h1>
          <p className="muted">
            Bonjour {user?.username}. La pile ATLAS est démarrée et votre session
            est active.
          </p>
        </div>
        <Link className="button-link" to="/system">
          Voir l'état du système
        </Link>
      </header>

      <div className="grid two">
        <article className="panel">
          <h2>Ce qui fonctionne déjà</h2>
          <ul className="checklist">
            <li>PostgreSQL et migrations versionnées</li>
            <li>API FastAPI et worker avec file de tâches</li>
            <li>Connexion locale Argon2id, sessions et CSRF</li>
            <li>Interface React servie par le service d'étude</li>
            <li>Page système avec battement de cœur des services</li>
          </ul>
        </article>

        <article className="panel">
          <h2>Surfaces de travail</h2>
          <p>
            Le chat et la délégation vivent dans OpenClaw Control UI. L'étude,
            l'ingestion et les quiz vivront dans cette application.
          </p>
          <div className="link-stack">
            <a href="http://127.0.0.1:18789" target="_blank" rel="noreferrer">
              Ouvrir OpenClaw Control UI ↗
            </a>
            <a href="http://127.0.0.1:20128" target="_blank" rel="noreferrer">
              Ouvrir le tableau de bord 9Router ↗
            </a>
          </div>
        </article>
      </div>

      <article className="panel note">
        <h2>Prochaine étape</h2>
        <p>
          Configurer 9Router puis lancer le model doctor. Tant qu'il n'a pas
          validé le chat, les appels d'outils, le JSON et les embeddings, les
          fonctions d'ingestion restent désactivées.
        </p>
      </article>
    </section>
  );
}
