#!/usr/bin/env python3
"""Generate the synthetic EULER starter source used by the golden set.

The PDF is committed under ``evals/euler/sources/`` so the starter golden set
can be reproduced without an external course download. It contains six pages of
short, citable French course notes covering the concepts the starter questions
assess. Regenerate it only when the notes change, then re-ingest the source and
re-run ``make golden-set-check COURSE=euler``.

    uv run python scripts/generate_euler_starter_source.py
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evals" / "euler" / "sources" / "mathematiques-appliquees-ia.pdf"
TITLE = "Mathématiques Appliquées à l'IA — Notes de cours"

PAGES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Dérivées et gradient",
        (
            "La dérivée mesure le taux de variation instantané d'une fonction.",
            "La dérivée de x^2 est 2x.",
            "La règle de la chaîne s'écrit d/dx f(g(x)) = f'(g(x)) g'(x).",
            "Le gradient rassemble les dérivées partielles d'une fonction de plusieurs variables.",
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
            "Le produit matriciel n'est pas commutatif en général : A B est différent de B A.",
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
            "La régularisation L2, ou ridge, ajoute une pénalité sur la taille des coefficients.",
        ),
    ),
)


def build() -> Path:
    styles = getSampleStyleSheet()
    story: list[object] = []
    for index, (heading, paragraphs) in enumerate(PAGES):
        story.append(Paragraph(f"EULER: {heading}", styles["Title"]))
        story.append(Spacer(1, 18))
        for text in paragraphs:
            story.append(Paragraph(text, styles["BodyText"]))
            story.append(Spacer(1, 10))
        if index < len(PAGES) - 1:
            story.append(PageBreak())

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(OUTPUT),
        pagesize=A4,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54,
        title=TITLE,
    )
    document.build(story)
    return OUTPUT


def main() -> None:
    print(f"wrote {build()}")


if __name__ == "__main__":
    main()
