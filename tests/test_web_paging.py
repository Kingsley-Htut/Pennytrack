"""Tests for splitting results into pages."""

import pytest

from pennytrack.web.paging import paginate

ITEMS = list(range(1, 31))


def test_first_page_holds_25_items() -> None:
    page = paginate(ITEMS, 1)
    assert page.items == tuple(range(1, 26))
    assert (page.number, page.per_page, page.total, page.pages) == (1, 25, 30, 2)


def test_last_page_holds_the_rest() -> None:
    assert paginate(ITEMS, 2).items == (26, 27, 28, 29, 30)


def test_page_past_the_end_is_empty() -> None:
    page = paginate(ITEMS, 3)
    assert page.items == ()
    assert page.pages == 2


def test_empty_list_has_one_page() -> None:
    page = paginate([], 1)
    assert (page.items, page.pages) == ((), 1)


@pytest.mark.parametrize("number", [0, -1])
def test_page_numbers_start_at_one(number: int) -> None:
    with pytest.raises(ValueError):
        paginate(ITEMS, number)
