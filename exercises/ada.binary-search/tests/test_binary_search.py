from solution import binary_search


def test_finds_first_element() -> None:
    assert binary_search([1, 3, 5, 7], 1) == 0


def test_finds_middle_element() -> None:
    assert binary_search([1, 3, 5, 7], 5) == 2


def test_finds_last_element() -> None:
    assert binary_search([1, 3, 5, 7], 7) == 3


def test_missing_element_returns_minus_one() -> None:
    assert binary_search([1, 3, 5, 7], 4) == -1


def test_empty_list_returns_minus_one() -> None:
    assert binary_search([], 1) == -1
