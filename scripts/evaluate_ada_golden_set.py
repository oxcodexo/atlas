#!/usr/bin/env python3
"""Compatibility wrapper for the former ADA-only golden-set runner.

The harness is now course-aware; use ``scripts/evaluate_golden_set.py``. This
wrapper keeps existing commands and links working by defaulting to the ADA set.
"""

from __future__ import annotations

from evaluate_golden_set import main

if __name__ == "__main__":
    raise SystemExit(main())
