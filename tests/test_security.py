from __future__ import annotations

from atlas.security import Security


def test_token_comparison_handles_non_ascii_without_raising() -> None:
    assert Security.tokens_equal("é", "é")
    assert not Security.tokens_equal("é", "e")
