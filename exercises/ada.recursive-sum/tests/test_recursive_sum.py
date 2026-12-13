from solution import recursive_sum


def test_zero_returns_zero() -> None:
    assert recursive_sum(0) == 0


def test_small_sum() -> None:
    assert recursive_sum(4) == 10


def test_larger_sum() -> None:
    assert recursive_sum(100) == 5050
