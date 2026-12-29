"""The 4.0 requirements and security threats stay consistent and honest.

The requirements carry on the numbering of 3.1 without gaps or repeats, every
threat and 4.0 decision record names requirements that exist, and the pages say
plainly that the hosted edition is not released.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = "docs/requirements-v4.md"
THREATS = "docs/security-threats.md"


def read(relative_path: str) -> str:
    """Return the text of a file in the repository."""
    return (ROOT / relative_path).read_text(encoding="utf-8")


def flat(text: str) -> str:
    """Return ``text`` on one line, so a phrase may cross a line break."""
    return " ".join(text.split())


def requirement_numbers(relative_path: str, prefix: str) -> list[int]:
    """Return the FR or NFR numbers a requirements document defines, in order."""
    pattern = {"FR": r"^#### FR-(\d+) ", "NFR": r"^\| NFR-(\d+) \| [^|]+ \| "}[prefix]
    return [int(n) for n in re.findall(pattern, read(relative_path), re.MULTILINE)]


def threat_rows() -> dict[int, list[str]]:
    """Return each threat's number and the requirement IDs its row names."""
    rows = re.findall(r"^\| T(\d+) \|.*\| ([^|]+) \|$", read(THREATS), re.MULTILINE)
    return {int(number): cell.split(", ") for number, cell in rows}


def test_the_requirements_carry_on_from_3_1() -> None:
    for prefix in ("FR", "NFR"):
        first = max(requirement_numbers("docs/requirements-v3.1.md", prefix)) + 1
        new = requirement_numbers(REQUIREMENTS, prefix)
        assert new, prefix
        assert new == list(range(first, first + len(new))), prefix


def known_requirements() -> set[str]:
    """Return the ID of every requirement that 4.0 adds."""
    return {
        f"{prefix}-{number}"
        for prefix in ("FR", "NFR")
        for number in requirement_numbers(REQUIREMENTS, prefix)
    }


def test_the_threats_are_numbered_without_gaps() -> None:
    numbers = list(threat_rows())
    assert numbers
    assert numbers == list(range(1, len(numbers) + 1))


def test_every_threat_names_requirements_that_exist() -> None:
    known = known_requirements()
    for number, named in threat_rows().items():
        assert set(named) <= known, f"T{number}"


def test_both_pages_say_the_hosted_edition_is_not_released() -> None:
    assert "There is no hosted PennyTrack to use yet." in flat(read(REQUIREMENTS))
    assert "The hosted edition does not exist yet" in flat(read(THREATS))


def test_the_readme_links_both_pages_as_unreleased() -> None:
    readme = flat(read("README.md"))
    assert "Being built, not released:" in readme
    assert f"({REQUIREMENTS})" in readme
    assert f"({THREATS})" in readme


def test_the_4_0_records_name_requirements_that_exist() -> None:
    records = sorted((ROOT / "docs" / "decisions").glob("003[3-8]-*.md"))
    assert len(records) == 6
    for record in records:
        named = set(re.findall(r"\bN?FR-\d+\b", record.read_text(encoding="utf-8")))
        assert named, record.name
        assert named <= known_requirements(), record.name


def test_the_architecture_calls_the_hosted_edition_a_plan() -> None:
    section = read("docs/architecture.md").split("## The planned hosted edition", 1)[1]
    assert "None of it is built or released yet." in flat(section)
