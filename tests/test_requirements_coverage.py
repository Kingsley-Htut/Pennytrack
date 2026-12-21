"""The 3.0 requirements coverage table in docs/testing.md stays true.

Every 3.0 requirement in docs/requirements-v3.md has a row, and every test
file and checklist section a row names exists, so the table cannot point at
something that was renamed or removed.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADING = "## 3.0 requirements coverage"


def read(relative_path: str) -> str:
    """Return the text of a file in the repository."""
    return (ROOT / relative_path).read_text(encoding="utf-8")


def coverage_rows() -> dict[str, tuple[str, str]]:
    """Return the table's rows: requirement ID -> (tests cell, checklist cell)."""
    text = read("docs/testing.md")
    section = text.split(HEADING, 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        match = re.match(r"(N?FR-\d+) ", cells[0]) if len(cells) == 3 else None
        if match:
            rows[match.group(1)] = (cells[1], cells[2])
    return rows


def new_requirements() -> list[str]:
    """Return the IDs of the requirements that 3.0 adds, in order."""
    text = read("docs/requirements-v3.md")
    functional = re.findall(r"^#### (FR-\d+) ", text, re.MULTILINE)
    new_section = text.split("### 6.2 New in 3.0", 1)[1].split("\n## ", 1)[0]
    non_functional = re.findall(r"^\| (NFR-\d+) \|", new_section, re.MULTILINE)
    return functional + non_functional


def checklist_sections() -> set[str]:
    """Return the numbers of the manual app checklist's sections."""
    text = read("docs/manual-app-checklist.md")
    return set(re.findall(r"^## (\d+)\. ", text, re.MULTILINE))


def test_every_new_requirement_has_one_row() -> None:
    ids = new_requirements()
    assert len(ids) == 24
    assert list(coverage_rows()) == ids


def test_every_named_test_file_exists() -> None:
    for requirement, (tests, _) in coverage_rows().items():
        names = re.findall(r"`(test_\w+\.py)`", tests)
        assert names, requirement
        for name in names:
            assert (ROOT / "tests" / name).is_file(), f"{requirement}: {name}"


def test_every_named_checklist_section_exists() -> None:
    sections = checklist_sections()
    for requirement, (_, checklist) in coverage_rows().items():
        for number in re.findall(r"\d+", checklist):
            assert number in sections, f"{requirement}: section {number}"
