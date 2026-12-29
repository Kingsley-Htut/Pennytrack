"""Tests for the store of previewed imports (ADR 0017)."""

import re
import threading
from pathlib import Path

import pytest

from pennytrack.web import create_app
from pennytrack.web.import_drafts import (
    DRAFT_SECONDS,
    EXTENSION_KEY,
    KEEP_DRAFTS,
    ImportDraft,
    ImportDrafts,
)

DRAFT = ImportDraft("date,amount,category,description\n", "bank.csv", 1, ())


class Clock:
    """A clock that only moves when a test moves it."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_defaults_are_five_drafts_for_one_hour() -> None:
    assert (KEEP_DRAFTS, DRAFT_SECONDS) == (5, 3600)


def test_a_stored_draft_can_be_taken_once() -> None:
    drafts = ImportDrafts()
    code = drafts.store(DRAFT)
    assert len(drafts) == 1
    assert drafts.take(code) == DRAFT
    assert drafts.take(code) is None
    assert len(drafts) == 0


def test_an_unknown_code_gives_nothing() -> None:
    drafts = ImportDrafts()
    drafts.store(DRAFT)
    assert drafts.take("not-a-code") is None
    assert drafts.take("") is None
    assert len(drafts) == 1


def test_a_draft_expires_after_its_time() -> None:
    clock = Clock()
    drafts = ImportDrafts(seconds=60, clock=clock)
    kept = drafts.store(DRAFT)
    gone = drafts.store(DRAFT)
    clock.now += 59
    assert drafts.take(kept) == DRAFT
    clock.now += 1
    assert drafts.take(gone) is None


def test_only_the_newest_drafts_are_kept() -> None:
    drafts = ImportDrafts(keep=2)
    first = drafts.store(DRAFT)
    second = drafts.store(DRAFT)
    third = drafts.store(DRAFT)
    assert len(drafts) == 2
    assert drafts.take(first) is None
    assert drafts.take(second) == DRAFT
    assert drafts.take(third) == DRAFT


def test_a_draft_belongs_to_its_owner() -> None:
    drafts = ImportDrafts()
    code = drafts.store(DRAFT, "sam")
    assert drafts.take(code, "kim") is None
    assert drafts.take(code) is None
    # The wrong person's try does not use it up.
    assert drafts.take(code, "sam") == DRAFT


def test_nobody_s_drafts_push_out_another_owner_s() -> None:
    drafts = ImportDrafts(keep=2)
    first = drafts.store(DRAFT, "sam")
    codes = [drafts.store(DRAFT, "kim") for _ in range(3)]
    second = drafts.store(DRAFT, "sam")
    assert [drafts.take(code, "kim") for code in codes] == [None, DRAFT, DRAFT]
    assert drafts.take(first, "sam") == drafts.take(second, "sam") == DRAFT


def test_codes_are_long_random_and_safe_in_a_form() -> None:
    drafts = ImportDrafts(keep=50)
    codes = {drafts.store(DRAFT) for _ in range(50)}
    assert len(codes) == 50
    for code in codes:
        assert re.fullmatch(r"[A-Za-z0-9_-]{32}", code)


@pytest.mark.parametrize("settings", [{"keep": 0}, {"seconds": 0}])
def test_limits_must_be_greater_than_zero(settings: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        ImportDrafts(**settings)


def test_a_draft_is_handed_out_once_across_threads() -> None:
    drafts = ImportDrafts()
    code = drafts.store(DRAFT)
    results: list[ImportDraft | None] = []
    start = threading.Barrier(8)

    def take() -> None:
        start.wait()
        results.append(drafts.take(code))

    threads = [threading.Thread(target=take) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(DRAFT) == 1
    assert results.count(None) == 7


def test_each_app_has_its_own_store(tmp_path: Path) -> None:
    first = create_app(tmp_path / "one.db").extensions[EXTENSION_KEY]
    second = create_app(tmp_path / "two.db").extensions[EXTENSION_KEY]
    assert isinstance(first, ImportDrafts)
    assert first is not second
