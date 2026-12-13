"""Write the submitted solution into the writable tmpfs, then run pytest.

The source arrives through an environment variable because Docker refuses
``docker cp`` writes into a container whose root filesystem is read-only. The
variable is removed before pytest starts so the student's own code cannot read
the submission back through the environment.
"""

from __future__ import annotations

import os
import pathlib
import sys

EXERCISES_DIR = pathlib.Path("/opt/atlas/exercises")
WORK_DIR = pathlib.Path("/work")


def main() -> int:
    exercise_id = os.environ.pop("ATLAS_EXERCISE_ID", "")
    code = os.environ.pop("ATLAS_STUDENT_CODE", "")
    tests_dir = EXERCISES_DIR / exercise_id / "tests"
    if not exercise_id or not tests_dir.is_dir():
        print("The requested exercise is not available in the sandbox.", file=sys.stderr)
        return 3

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    (WORK_DIR / "solution.py").write_text(code, encoding="utf-8")
    os.chdir(WORK_DIR)

    import pytest

    return int(
        pytest.main(
            [
                "-q",
                "--color=no",
                "--tb=short",
                "-p",
                "no:cacheprovider",
                str(tests_dir),
            ]
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
