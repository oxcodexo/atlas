#!/usr/bin/env python3
"""Generate the committed synthetic starter sources used by the golden sets.

Each replicated course has a small synthetic course pack under
``evals/<course>/sources/`` so its starter golden set can be reproduced without
redistributing copyrighted course material. The packs contain six pages of
short, citable course notes.
Regenerate one course only when its notes change, then re-ingest the source and
re-run ``make golden-set-check COURSE=<course>``.

    uv run python scripts/generate_starter_sources.py --course turing
    uv run python scripts/generate_starter_sources.py --course euler
    uv run python scripts/generate_starter_sources.py --course all
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class StarterSource:
    title: str
    filename: str
    pages: tuple[tuple[str, tuple[str, ...]], ...]


SOURCES: dict[str, StarterSource] = {
    "euler": StarterSource(
        title="Mathématiques Appliquées à l'IA — Notes de cours",
        filename="mathematiques-appliquees-ia.pdf",
        pages=(
            (
                "Dérivées et gradient",
                (
                    "La dérivée mesure le taux de variation instantané d'une fonction.",
                    "La dérivée de x^2 est 2x.",
                    "La règle de la chaîne s'écrit d/dx f(g(x)) = f'(g(x)) g'(x).",
                    (
                        "Le gradient rassemble les dérivées partielles d'une fonction de "
                        "plusieurs variables."
                    ),
                    "Pour f(x, y) = x^2 + y^2, le gradient est (2x, 2y).",
                ),
            ),
            (
                "Descente de gradient",
                (
                    (
                        "La descente de gradient minimise une fonction en avançant dans la "
                        "direction opposée au gradient."
                    ),
                    "La mise à jour s'écrit theta = theta - alpha * gradient.",
                    "alpha est le taux d'apprentissage, aussi appelé learning rate.",
                    (
                        "Un taux trop grand fait diverger l'algorithme ; un taux trop petit "
                        "ralentit la convergence."
                    ),
                    (
                        "Pour f(theta) = theta^2, le gradient vaut 2 theta. Avec alpha = 0.1 "
                        "et theta = 1, la nouvelle valeur est 0.8."
                    ),
                ),
            ),
            (
                "Matrices",
                (
                    "Une matrice de taille m x n possède m lignes et n colonnes.",
                    (
                        "Le produit matriciel n'est pas commutatif en général : A B est "
                        "différent de B A."
                    ),
                    "La transposée échange les lignes et les colonnes.",
                    "La matrice identité laisse une matrice inchangée lors de la multiplication.",
                    "Une matrice carrée est inversible seulement si son déterminant est non nul.",
                    "Pour A = [[1, 2], [3, 4]] et x = [1, 0], le produit A x vaut [1, 3].",
                ),
            ),
            (
                "Probabilités",
                (
                    "Une probabilité est toujours comprise entre 0 et 1.",
                    "La somme des probabilités de tous les résultats possibles vaut 1.",
                    "La probabilité conditionnelle s'écrit P(A | B) = P(A et B) / P(B).",
                    "La formule de Bayes s'écrit P(A | B) = P(B | A) P(A) / P(B).",
                    "Deux événements A et B sont indépendants si P(A et B) = P(A) P(B).",
                ),
            ),
            (
                "Statistiques",
                (
                    "La moyenne d'une série est la somme des valeurs divisée par leur nombre.",
                    "La variance est la moyenne des carrés des écarts à la moyenne.",
                    "L'écart-type est la racine carrée de la variance.",
                    "Pour les valeurs 2, 4 et 6, la moyenne vaut 4 et la variance vaut 8/3.",
                    (
                        "La médiane est la valeur du milieu et résiste mieux aux valeurs "
                        "extrêmes que la moyenne."
                    ),
                    (
                        "Dans une loi normale, environ 68 pour cent des valeurs sont à un "
                        "écart-type de la moyenne."
                    ),
                ),
            ),
            (
                "Régression linéaire",
                (
                    "Le modèle de régression linéaire simple s'écrit y = a x + b.",
                    (
                        "L'erreur quadratique moyenne, ou MSE, moyenne les carrés des écarts "
                        "entre les prédictions et les valeurs réelles."
                    ),
                    "La méthode des moindres carrés choisit a et b pour minimiser la MSE.",
                    (
                        "Pour les points (1, 2), (2, 4) et (3, 6), la droite des moindres "
                        "carrés a pour pente 2 et pour ordonnée à l'origine 0."
                    ),
                    (
                        "Le surapprentissage donne une erreur faible sur l'entraînement mais "
                        "élevée sur le test."
                    ),
                    (
                        "La régularisation L2, ou ridge, ajoute une pénalité sur la taille des "
                        "coefficients."
                    ),
                ),
            ),
        ),
    ),
    "turing": StarterSource(
        title="Fondements de l'IA et du Machine Learning — Notes de cours",
        filename="fondements-ia-machine-learning.pdf",
        pages=(
            (
                "Intelligence artificielle et apprentissage",
                (
                    (
                        "L'intelligence artificielle regroupe les techniques qui permettent à "
                        "une machine de réaliser des tâches qui demandent habituellement "
                        "l'intelligence humaine."
                    ),
                    (
                        "L'apprentissage automatique, ou machine learning, est une branche de "
                        "l'IA où le modèle apprend des régularités à partir de données au lieu "
                        "de suivre uniquement des règles écrites à la main."
                    ),
                    (
                        "L'apprentissage supervisé utilise des exemples étiquetés, c'est-à-dire "
                        "des paires entrée-réponse."
                    ),
                    (
                        "L'apprentissage non supervisé cherche des structures dans des données "
                        "sans étiquettes, par exemple des groupes ou des composantes principales."
                    ),
                    (
                        "L'apprentissage par renforcement apprend par essais et erreurs à partir "
                        "de récompenses et de pénalités."
                    ),
                ),
            ),
            (
                "Perceptron et réseaux de neurones",
                (
                    (
                        "Un perceptron est un classifieur linéaire qui sépare les données par "
                        "une frontière linéaire."
                    ),
                    (
                        "Chaque entrée est multipliée par un poids, puis les produits sont "
                        "additionnés et un biais est ajouté."
                    ),
                    (
                        "La sortie du perceptron vaut 1 si la somme pondérée dépasse un seuil, "
                        "et 0 sinon."
                    ),
                    (
                        "Une fonction d'activation non linéaire permet à un réseau de neurones "
                        "d'apprendre des relations non linéaires."
                    ),
                    (
                        "Un réseau multicouche combine plusieurs couches, dont au moins une "
                        "couche cachée, pour représenter des frontières de décision complexes."
                    ),
                ),
            ),
            (
                "Entraînement",
                (
                    (
                        "La fonction de perte mesure l'écart entre la prédiction du modèle et "
                        "la réponse attendue."
                    ),
                    (
                        "La descente de gradient met à jour les poids dans la direction opposée "
                        "au gradient de la perte."
                    ),
                    (
                        "Le taux d'apprentissage, ou learning rate, contrôle la taille du pas "
                        "de chaque mise à jour."
                    ),
                    (
                        "Une époque, ou epoch, correspond à un passage complet sur l'ensemble "
                        "des données d'entraînement."
                    ),
                    (
                        "La taille de lot, ou batch size, est le nombre d'exemples utilisés "
                        "pour calculer une mise à jour."
                    ),
                    (
                        "On sépare les données en un ensemble d'entraînement et un ensemble de "
                        "test pour mesurer la généralisation."
                    ),
                ),
            ),
            (
                "Évaluation",
                (
                    (
                        "L'exactitude, ou accuracy, est la proportion de prédictions correctes "
                        "sur l'ensemble évalué."
                    ),
                    (
                        "Sur un jeu de données déséquilibré, une haute exactitude peut cacher "
                        "de mauvaises performances sur la classe minoritaire."
                    ),
                    (
                        "La précision, ou precision, mesure la proportion de prédictions "
                        "positives qui sont correctes."
                    ),
                    (
                        "Le rappel, ou recall, mesure la proportion de cas positifs réels qui "
                        "sont détectés."
                    ),
                    (
                        "Le score F1 est la moyenne harmonique de la précision et du rappel : "
                        "F1 = 2 * precision * recall / (precision + recall)."
                    ),
                    "La matrice de confusion croise les classes réelles et les classes prédites.",
                    (
                        "Le surapprentissage, ou overfitting, donne une erreur faible sur "
                        "l'entraînement mais élevée sur le test."
                    ),
                ),
            ),
            (
                "Apprentissage non supervisé",
                (
                    (
                        "Le regroupement, ou clustering, classe les exemples en groupes dont "
                        "les membres se ressemblent."
                    ),
                    (
                        "L'algorithme k-means partitionne les données en k groupes en "
                        "minimisant la distance entre chaque point et le centre de son groupe."
                    ),
                    (
                        "La distance euclidienne entre deux points x et y se calcule par la "
                        "racine carrée de la somme des carrés des différences."
                    ),
                    (
                        "L'analyse en composantes principales, ou PCA, projette les données "
                        "sur des axes orthogonaux qui maximisent la variance expliquée."
                    ),
                    (
                        "La réduction de dimension sert à visualiser les données et à réduire "
                        "le bruit."
                    ),
                ),
            ),
            (
                "Éthique et limites",
                (
                    (
                        "Un biais dans les données d'entraînement peut conduire à des "
                        "prédictions injustes envers certains groupes."
                    ),
                    (
                        "L'explicabilité cherche à rendre compréhensibles les raisons d'une "
                        "décision d'un modèle."
                    ),
                    (
                        "La qualité des données compte autant que le modèle : des données "
                        "incomplètes ou mal étiquetées dégradent les résultats."
                    ),
                    (
                        "Un modèle évalué seulement sur ses données d'entraînement ne prouve "
                        "pas sa capacité de généralisation."
                    ),
                    (
                        "L'utilisation responsable de l'IA exige de documenter les limites du "
                        "modèle et de garder un contrôle humain sur les décisions importantes."
                    ),
                ),
            ),
        ),
    ),
    "codd": StarterSource(
        title="Bases de Données SQL & NoSQL — Notes de cours",
        filename="bases-de-donnees-sql-nosql.pdf",
        pages=(
            (
                "Modèle relationnel",
                (
                    "Une table, ou relation, est composée de lignes et de colonnes.",
                    (
                        "Une ligne, ou tuple, représente un enregistrement et une colonne, ou "
                        "attribut, représente une propriété."
                    ),
                    (
                        "Une clé primaire identifie chaque ligne de façon unique et ne peut pas "
                        "être nulle."
                    ),
                    (
                        "Une clé étrangère référence la clé primaire d'une autre table pour "
                        "garantir l'intégrité référentielle."
                    ),
                    (
                        "Un schéma relationnel décrit les tables, leurs colonnes, leurs types "
                        "et leurs contraintes."
                    ),
                ),
            ),
            (
                "Requêtes SQL",
                (
                    (
                        "L'instruction SELECT projette les colonnes demandées depuis une ou "
                        "plusieurs tables."
                    ),
                    "La clause WHERE filtre les lignes selon une condition.",
                    (
                        "La jointure, ou JOIN, combine les lignes de deux tables à partir "
                        "d'une condition de correspondance."
                    ),
                    (
                        "La clause GROUP BY regroupe les lignes pour calculer des agrégats "
                        "comme COUNT, SUM ou AVG."
                    ),
                    ("La clause ORDER BY trie le résultat, par défaut en ordre croissant."),
                    "La clause HAVING filtre les groupes après l'agrégation.",
                ),
            ),
            (
                "Normalisation",
                (
                    (
                        "La normalisation organise les colonnes et les dépendances pour "
                        "réduire la redondance et les anomalies."
                    ),
                    (
                        "La première forme normale, 1NF, exige que chaque valeur d'une colonne "
                        "soit atomique."
                    ),
                    (
                        "La deuxième forme normale, 2NF, exige la 1NF et l'absence de "
                        "dépendance partielle à une clé composée."
                    ),
                    (
                        "La troisième forme normale, 3NF, exige la 2NF et l'absence de "
                        "dépendance transitive entre attributs non clés."
                    ),
                    (
                        "Une anomalie de mise à jour apparaît lorsqu'une même information est "
                        "stockée à plusieurs endroits."
                    ),
                ),
            ),
            (
                "Transactions",
                (
                    (
                        "Une transaction est un ensemble d'opérations exécutées comme une "
                        "unité atomique."
                    ),
                    (
                        "Le modèle ACID garantit l'atomicité, la cohérence, l'isolation et la "
                        "durabilité."
                    ),
                    (
                        "L'atomicité signifie que toutes les opérations d'une transaction "
                        "réussissent ou qu'aucune n'est appliquée."
                    ),
                    (
                        "La cohérence garantit que la base passe d'un état valide à un autre "
                        "état valide."
                    ),
                    ("L'isolation empêche les transactions concurrentes d'interférer entre elles."),
                    (
                        "La durabilité garantit qu'une transaction validée reste enregistrée "
                        "après une panne."
                    ),
                    "COMMIT valide la transaction et ROLLBACK annule ses modifications.",
                ),
            ),
            (
                "Index et performance",
                (
                    ("Un index est une structure de données qui accélère la recherche des lignes."),
                    (
                        "Un index B-tree organise les clés dans un arbre équilibré pour des "
                        "recherches logarithmiques."
                    ),
                    ("Un plan d'exécution décrit la façon dont le SGBD exécute une requête."),
                    (
                        "Un parcours complet de table, ou full table scan, lit toutes les "
                        "lignes et peut être coûteux sur une grande table."
                    ),
                    ("Un index ralentit parfois les écritures car il doit être mis à jour."),
                    "EXPLAIN permet d'inspecter le plan d'exécution d'une requête.",
                ),
            ),
            (
                "NoSQL",
                (
                    (
                        "Les bases NoSQL regroupent les bases document, clé-valeur, colonne "
                        "et graphe."
                    ),
                    (
                        "Une base document stocke des documents JSON ou BSON et permet des "
                        "schémas flexibles."
                    ),
                    (
                        "Une base clé-valeur associe une clé à une valeur et offre un accès "
                        "très rapide."
                    ),
                    "Une base graphe représente les données comme des nœuds et des arêtes.",
                    (
                        "Le théorème CAP affirme qu'un système distribué ne peut garantir "
                        "simultanément que deux des trois propriétés : cohérence, "
                        "disponibilité et tolérance aux partitions."
                    ),
                    (
                        "La cohérence éventuelle, ou eventual consistency, accepte des "
                        "réplicas temporairement différents puis convergents."
                    ),
                ),
            ),
        ),
    ),
    "shannon": StarterSource(
        title="Compétence Numérique & Culture IA — Notes de cours",
        filename="competence-numerique-culture-ia.pdf",
        pages=(
            (
                "Identité numérique et vie privée",
                (
                    (
                        "Une donnée personnelle est toute information qui permet d'identifier "
                        "une personne, directement ou indirectement."
                    ),
                    (
                        "L'empreinte numérique, ou digital footprint, est l'ensemble des "
                        "traces laissées par une personne en ligne."
                    ),
                    (
                        "Le consentement éclairé signifie que la personne comprend quelles "
                        "données sont collectées et pourquoi."
                    ),
                    (
                        "Le règlement général sur la protection des données, ou RGPD, encadre "
                        "la collecte et l'utilisation des données personnelles en Europe."
                    ),
                    (
                        "Le principe de minimisation demande de ne collecter que les données "
                        "nécessaires à la finalité."
                    ),
                ),
            ),
            (
                "Cybersécurité",
                (
                    (
                        "Le phishing, ou hameçonnage, est une attaque d'ingénierie sociale qui "
                        "incite la victime à révéler des informations confidentielles."
                    ),
                    ("Un mot de passe robuste est long, unique et difficile à deviner."),
                    (
                        "Un gestionnaire de mots de passe stocke les mots de passe dans un "
                        "coffre chiffré."
                    ),
                    (
                        "L'authentification multifacteur, ou MFA, combine au moins deux "
                        "preuves d'identité différentes."
                    ),
                    (
                        "Un logiciel malveillant, ou malware, est un programme conçu pour "
                        "nuire, espionner ou prendre le contrôle d'un système."
                    ),
                    "Une mise à jour de sécurité corrige des vulnérabilités connues.",
                ),
            ),
            (
                "Culture IA",
                (
                    (
                        "L'intelligence artificielle générative produit du texte, des images "
                        "ou du code à partir de modèles entraînés sur de grands corpus."
                    ),
                    (
                        "Les données d'entraînement sont les exemples utilisés pour ajuster "
                        "les paramètres d'un modèle."
                    ),
                    (
                        "Une hallucination est une réponse plausible mais incorrecte produite "
                        "par un modèle génératif."
                    ),
                    (
                        "Un biais algorithmique apparaît lorsque les données ou la conception "
                        "du modèle favorisent systématiquement certains groupes."
                    ),
                    (
                        "Un prompt est l'instruction fournie à un modèle génératif pour "
                        "obtenir une réponse."
                    ),
                ),
            ),
            (
                "Usage responsable de l'IA",
                (
                    (
                        "Il faut vérifier les affirmations d'un modèle génératif avant de les "
                        "utiliser dans un travail évalué."
                    ),
                    (
                        "La transparence consiste à indiquer quand un contenu a été produit "
                        "avec l'aide de l'IA."
                    ),
                    (
                        "Le droit d'auteur protège les œuvres originales et interdit de "
                        "reproduire un texte sans autorisation."
                    ),
                    "Le plagiat consiste à présenter le travail d'autrui comme le sien.",
                    (
                        "Une bonne pratique est de citer ses sources et de conserver une "
                        "trace de ses vérifications."
                    ),
                ),
            ),
            (
                "Données et algorithmes",
                (
                    (
                        "Un algorithme est une suite finie d'instructions qui transforme des "
                        "entrées en sorties."
                    ),
                    (
                        "Un jeu de données, ou dataset, est un ensemble structuré d'exemples "
                        "utilisés pour l'analyse ou l'apprentissage."
                    ),
                    (
                        "Un système de recommandation propose des contenus en estimant leur "
                        "pertinence pour un utilisateur."
                    ),
                    (
                        "Un filtre à bulles, ou filter bubble, limite l'exposition à des "
                        "opinions différentes."
                    ),
                    (
                        "La collecte de données doit respecter la finalité annoncée et la "
                        "durée de conservation."
                    ),
                ),
            ),
            (
                "Société et éthique",
                (
                    (
                        "La fracture numérique, ou digital divide, désigne les inégalités "
                        "d'accès aux outils numériques et aux compétences associées."
                    ),
                    (
                        "La surveillance de masse consiste à observer systématiquement les "
                        "activités d'une population."
                    ),
                    (
                        "L'intelligence artificielle peut aider à détecter des fraudes, mais "
                        "elle peut aussi reproduire des discriminations."
                    ),
                    (
                        "L'esprit critique consiste à évaluer la fiabilité d'une source, d'un "
                        "argument et d'une preuve."
                    ),
                    (
                        "Une régulation de l'IA fixe des règles de transparence, de sécurité "
                        "et de responsabilité."
                    ),
                    (
                        "L'utilisation responsable de l'IA exige de documenter les limites du "
                        "modèle et de garder un contrôle humain sur les décisions importantes."
                    ),
                ),
            ),
        ),
    ),
    "berners": StarterSource(
        title="Développement Web & API REST Hybride — Notes de cours",
        filename="developpement-web-api-rest.pdf",
        pages=(
            (
                "Fondamentaux du Web",
                (
                    (
                        "Le Web repose sur un modèle client-serveur : le client envoie une "
                        "requête et le serveur renvoie une réponse."
                    ),
                    (
                        "HTTP est le protocole de communication entre le navigateur et le "
                        "serveur web."
                    ),
                    (
                        "Une URL identifie une ressource par son schéma, son hôte, son chemin "
                        "et sa chaîne de requête."
                    ),
                    "HTML décrit la structure et le contenu d'une page web.",
                    "CSS contrôle la présentation visuelle des éléments HTML.",
                    (
                        "JavaScript ajoute de l'interactivité et peut modifier le DOM dans le "
                        "navigateur."
                    ),
                ),
            ),
            (
                "Méthodes HTTP et codes de statut",
                (
                    "GET lit une ressource sans la modifier.",
                    "POST crée une nouvelle ressource ou soumet des données.",
                    (
                        "PUT remplace entièrement une ressource, tandis que PATCH applique "
                        "une modification partielle."
                    ),
                    "DELETE supprime une ressource.",
                    (
                        "Le code 200 indique un succès, 201 indique une création, 400 une "
                        "requête invalide, 404 une ressource introuvable et 500 une erreur "
                        "du serveur."
                    ),
                ),
            ),
            (
                "Principes REST",
                (
                    "Une API REST expose des ressources identifiées par des URI.",
                    (
                        "Une API REST est sans état, ou stateless : chaque requête contient "
                        "tout ce qui est nécessaire pour être traitée."
                    ),
                    (
                        "Une interface uniforme utilise les méthodes HTTP standard et des "
                        "représentations comme JSON."
                    ),
                    (
                        "Une représentation est la forme transmise d'une ressource, par "
                        "exemple un objet JSON."
                    ),
                    (
                        "Le HATEOAS décrit une contrainte REST où les réponses incluent des "
                        "liens vers les actions possibles."
                    ),
                ),
            ),
            (
                "Conception d'API",
                (
                    ("Un paramètre de chemin, comme /users/42, identifie une ressource précise."),
                    ("Un paramètre de requête, comme ?page=2, filtre ou pagine une collection."),
                    (
                        "Un corps de requête transporte les données envoyées au serveur, "
                        "généralement en JSON."
                    ),
                    (
                        "Une méthode est idempotente si l'exécuter plusieurs fois produit le "
                        "même état final ; GET, PUT et DELETE sont idempotents, POST ne l'est "
                        "pas en général."
                    ),
                    (
                        "Un code 401 signifie non authentifié et un code 403 signifie "
                        "authentifié mais non autorisé."
                    ),
                ),
            ),
            (
                "Architecture web hybride",
                (
                    (
                        "Le rendu côté serveur, ou SSR, génère le HTML sur le serveur avant "
                        "de l'envoyer au navigateur."
                    ),
                    (
                        "Le rendu côté client, ou CSR, exécute JavaScript dans le navigateur "
                        "pour construire l'interface."
                    ),
                    (
                        "Une application monopage, ou SPA, charge une seule page HTML puis "
                        "met à jour l'interface via des appels API."
                    ),
                    (
                        "CORS contrôle les requêtes entre des origines différentes et peut "
                        "autoriser un domaine à appeler l'API."
                    ),
                    (
                        "Un jeton d'authentification, ou token, est envoyé avec chaque requête "
                        "pour prouver l'identité ; une session stocke souvent l'état "
                        "d'authentification côté serveur."
                    ),
                ),
            ),
            (
                "Tests et sécurité",
                (
                    (
                        "La validation des entrées côté serveur empêche d'enregistrer des "
                        "données malformées ou dangereuses."
                    ),
                    (
                        "L'injection SQL se produit lorsqu'une entrée utilisateur est "
                        "interprétée comme du code SQL ; les requêtes paramétrées préviennent "
                        "cette attaque."
                    ),
                    "HTTPS chiffre la communication entre le navigateur et le serveur.",
                    (
                        "La limitation de débit, ou rate limiting, restreint le nombre de "
                        "requêtes par client."
                    ),
                    (
                        "Les tests automatisés vérifient le comportement attendu des routes "
                        "et des composants."
                    ),
                    (
                        "Un test d'intégration de l'API vérifie le statut HTTP, le corps de "
                        "réponse et les effets sur les données."
                    ),
                ),
            ),
        ),
    ),
}


def build(course: str) -> Path:
    source = SOURCES[course]
    styles = getSampleStyleSheet()
    story: list[object] = []
    for index, (heading, paragraphs) in enumerate(source.pages):
        story.append(Paragraph(escape(f"{course.upper()}: {heading}"), styles["Title"]))
        story.append(Spacer(1, 18))
        for text in paragraphs:
            story.append(Paragraph(escape(text), styles["BodyText"]))
            story.append(Spacer(1, 10))
        if index < len(source.pages) - 1:
            story.append(PageBreak())

    output = ROOT / "evals" / course / "sources" / source.filename
    output.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(output),
        pagesize=A4,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54,
        title=source.title,
    )
    document.build(story)
    return output


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--course",
        choices=[*SOURCES, "all"],
        default="all",
        help="course starter source to generate, or all",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    courses = list(SOURCES) if args.course == "all" else [args.course]
    for course in courses:
        print(f"wrote {build(course)}")


if __name__ == "__main__":
    main()
