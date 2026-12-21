"""The decision records and the 3.1 requirements stay consistent.

Every architecture decision record (ADR) in docs/decisions is listed exactly
once in the index, every row of the index points at a record, the index names
the right next number, and every record says when it was accepted. The 3.1
requirements carry on the numbering of 3.0 without gaps or repeats.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECISIONS = ROOT / "docs" / "decisions"
RECORD_NAME = re.compile(r"^(\d{4})-[a-z0-9-]+\.md$")
INDEX_ROW = re.compile(r"^\| \[(\d{4})\]\(((\d{4})-[a-z0-9-]+\.md)\) \|", re.MULTILINE)


def read(relative_path: str) -> str:
    """Return the text of a file in the repository."""
    return (ROOT / relative_path).read_text(encoding="utf-8")


def record_files() -> dict[str, str]:
    """Return the records on disk: number -> file name."""
    found = {}
    for path in sorted(DECISIONS.glob("*.md")):
        match = RECORD_NAME.match(path.name)
        if match:
            assert match.group(1) not in found, f"two records numbered {match.group(1)}"
            found[match.group(1)] = path.name
    return found


def index_rows() -> list[tuple[str, str]]:
    """Return the index rows in order: (number shown, file linked)."""
    text = read("docs/decisions/README.md")
    rows = []
    for match in INDEX_ROW.finditer(text):
        assert match.group(1) == match.group(3), match.group(0)
        rows.append((match.group(1), match.group(2)))
    return rows


def requirement_ids(relative_path: str) -> list[str]:
    """Return the FR and NFR IDs a requirements document defines, in order."""
    text = read(relative_path)
    functional = re.findall(r"^#### (FR-\d+) ", text, re.MULTILINE)
    non_functional = re.findall(r"^\| (NFR-\d+) \| [^|]+ \| ", text, re.MULTILINE)
    return functional + non_functional


def number(requirement_id: str) -> int:
    """Return the number of an ID such as ``FR-40``."""
    return int(requirement_id.split("-")[1])


def test_every_record_is_listed_once_in_order() -> None:
    files = record_files()
    rows = index_rows()
    assert [name for _, name in rows] == [files[n] for n in sorted(files)]


def test_the_records_are_numbered_without_gaps() -> None:
    numbers = [int(n) for n in record_files()]
    assert numbers == list(range(1, len(numbers) + 1))


def test_the_index_names_the_next_number() -> None:
    text = read("docs/decisions/README.md")
    next_number = f"{len(record_files()) + 1:04d}"
    assert f"Use the next number ({next_number})" in text
    assert f"`# {next_number}: Title`" in text


def test_every_record_has_a_title_and_an_accepted_date() -> None:
    for number_text, name in record_files().items():
        text = (DECISIONS / name).read_text(encoding="utf-8")
        assert text.startswith(f"# {number_text}: "), name
        if int(number_text) >= 5:
            assert re.search(r"^Accepted \(\d{4}-\d{2}-\d{2}\)$", text, re.MULTILINE), (
                name
            )


def test_the_3_1_records_say_what_was_decided() -> None:
    licence = read("docs/decisions/0030-mit-licence.md")
    assert "Copyright (c) 2026 Kingsley Htut" in licence
    assert "Option A, MIT" in licence
    support = read("docs/decisions/0031-contributions-and-support.md")
    assert "Options B and D." in support
    assert "No reply time is promised" in support


def test_the_3_1_requirements_carry_on_from_3_0() -> None:
    old = requirement_ids("docs/requirements-v3.md")
    new = requirement_ids("docs/requirements-v3.1.md")
    for prefix in ("FR", "NFR"):
        old_numbers = [number(i) for i in old if i.startswith(prefix + "-")]
        new_numbers = [number(i) for i in new if i.startswith(prefix + "-")]
        assert new_numbers, prefix
        first = max(old_numbers) + 1
        assert new_numbers == list(range(first, first + len(new_numbers))), prefix


def test_the_3_1_requirements_are_linked() -> None:
    assert "(docs/requirements-v3.1.md)" in read("README.md")
    assert "[requirements-v3.md](requirements-v3.md)" in read(
        "docs/requirements-v3.1.md"
    )
