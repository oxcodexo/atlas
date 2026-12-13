from solution import fibonacci


def test_zero() -> None:
    assert fibonacci(0) == 0


def test_one() -> None:
    assert fibonacci(1) == 1


def test_sequence() -> None:
    assert [fibonacci(n) for n in range(8)] == [0, 1, 1, 2, 3, 5, 8, 13]
