"""Registered code exercises that the sandbox is allowed to run.

The registry is deliberately small and explicit. A quiz item stores only the
exercise id, a public prompt, and starter code; hidden tests live in the runner
image under ``exercises/<id>/tests``. Removing an exercise from this module
makes existing attempts fail closed instead of running arbitrary code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CodeExerciseDifficulty = Literal["easy", "medium", "hard"]


@dataclass(frozen=True)
class CodeExercise:
    id: str
    course: str
    title: str
    title_fr: str
    prompt: str
    prompt_fr: str
    starter_code: str
    rationale: str
    rationale_fr: str
    concept_ids: tuple[str, ...]
    function_name: str
    difficulty: CodeExerciseDifficulty = "medium"


CODE_EXERCISES: tuple[CodeExercise, ...] = (
    CodeExercise(
        id="ada.recursive-sum",
        course="ada",
        title="Recursive sum",
        title_fr="Somme récursive",
        prompt=(
            "Implement recursive_sum(n) so it returns 1 + 2 + ... + n using "
            "recursion and a base case. Return 0 when n is zero."
        ),
        prompt_fr=(
            "Implémentez recursive_sum(n) pour renvoyer 1 + 2 + ... + n en "
            "utilisant la récursion et un cas de base. Renvoyez 0 quand n vaut zéro."
        ),
        starter_code=(
            "def recursive_sum(n: int) -> int:\n"
            '    """Return 1 + 2 + ... + n using recursion."""\n'
            "    raise NotImplementedError\n"
        ),
        rationale=(
            "A recursive sum multiplies the work into a smaller call and stops at "
            "the base case n == 0."
        ),
        rationale_fr=(
            "Une somme récursive réduit le travail à un appel plus petit et "
            "s'arrête au cas de base n == 0."
        ),
        concept_ids=("ada.concept.recursion", "ada.concept.base-case"),
        function_name="recursive_sum",
        difficulty="easy",
    ),
    CodeExercise(
        id="ada.fibonacci",
        course="ada",
        title="Recursive Fibonacci",
        title_fr="Fibonacci récursif",
        prompt=(
            "Implement fibonacci(n) so it returns the n-th Fibonacci number using "
            "recursion. fibonacci(0) is 0 and fibonacci(1) is 1."
        ),
        prompt_fr=(
            "Implémentez fibonacci(n) pour renvoyer le n-ième nombre de Fibonacci "
            "en utilisant la récursion. fibonacci(0) vaut 0 et fibonacci(1) vaut 1."
        ),
        starter_code=(
            "def fibonacci(n: int) -> int:\n"
            '    """Return the n-th Fibonacci number using recursion."""\n'
            "    raise NotImplementedError\n"
        ),
        rationale=(
            "Each Fibonacci value is the sum of the two previous values, with two "
            "base cases for 0 and 1."
        ),
        rationale_fr=(
            "Chaque valeur de Fibonacci est la somme des deux valeurs précédentes, "
            "avec deux cas de base pour 0 et 1."
        ),
        concept_ids=("ada.concept.recursion", "ada.concept.base-case"),
        function_name="fibonacci",
        difficulty="medium",
    ),
    CodeExercise(
        id="ada.binary-search",
        course="ada",
        title="Binary search",
        title_fr="Recherche dichotomique",
        prompt=(
            "Implement binary_search(values, target) on an ascending sorted list. "
            "Return the index of target, or -1 when it is absent."
        ),
        prompt_fr=(
            "Implémentez binary_search(values, target) sur une liste triée par ordre "
            "croissant. Renvoyez l'indice de target, ou -1 s'il est absent."
        ),
        starter_code=(
            "def binary_search(values: list[int], target: int) -> int:\n"
            '    """Return the index of target in sorted values, or -1."""\n'
            "    raise NotImplementedError\n"
        ),
        rationale=(
            "Binary search discards half of the remaining range on each comparison, "
            "which requires the input to stay sorted."
        ),
        rationale_fr=(
            "La recherche dichotomique écarte la moitié de l'intervalle restant à "
            "chaque comparaison, ce qui exige que l'entrée reste triée."
        ),
        concept_ids=("ada.concept.binary-search", "ada.concept.search"),
        function_name="binary_search",
        difficulty="medium",
    ),
)

CODE_EXERCISES_BY_ID: dict[str, CodeExercise] = {
    exercise.id: exercise for exercise in CODE_EXERCISES
}


def get_code_exercise(exercise_id: str) -> CodeExercise | None:
    """Return a registered exercise, or ``None`` for an unknown id."""

    return CODE_EXERCISES_BY_ID.get(exercise_id)


def select_code_exercises(
    *,
    course: str,
    concept_ids: list[str],
    limit: int,
    difficulty: str | None = None,
) -> list[CodeExercise]:
    """Select registered exercises deterministically for a course request.

    Exercises that match a requested concept win. When no exercise advertises
    one of the concepts, every exercise in the course is eligible so a code quiz
    still works for a broad concept request. Results keep registry order, which
    makes generation reproducible.
    """

    course_exercises = [exercise for exercise in CODE_EXERCISES if exercise.course == course]
    requested = set(concept_ids)
    matching = [
        exercise for exercise in course_exercises if requested.intersection(exercise.concept_ids)
    ]
    candidates = matching or course_exercises
    if difficulty is not None:
        preferred = [exercise for exercise in candidates if exercise.difficulty == difficulty]
        if preferred:
            candidates = preferred
    return candidates[:limit]


__all__ = [
    "CODE_EXERCISES",
    "CODE_EXERCISES_BY_ID",
    "CodeExercise",
    "CodeExerciseDifficulty",
    "get_code_exercise",
    "select_code_exercises",
]
