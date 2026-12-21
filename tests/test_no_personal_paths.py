"""No file in the project names a real person's home folder.

The repository is public (requirements-v3.1 NFR-23), so examples, tests and
docs use made-up home folders such as ``/Users/someone`` or ``/Users/you``.
A path copied from the owner's Mac, such as a build folder in a test, would
show the owner's account name and folder layout to everyone.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Folders and files that are part of the project, not build output or caches.
PROJECT_PARTS = (
    ".github",
    "docs",
    "examples",
    "packaging",
    "scripts",
    "src",
    "tests",
)
TEXT_SUFFIXES = {
    ".css",
    ".html",
    ".js",
    ".json",
    ".md",
    ".py",
    ".toml",
    ".txt",
    ".yml",
    ".yaml",
    ".zsh",
}
HOME_FOLDER = re.compile(r"/Users/([A-Za-z0-9._-]+)")
# The made-up names the docs and tests use, and "..." for "any".
PLACEHOLDERS = {"someone", "you", "..."}


def project_text_files() -> list[Path]:
    """Return the project's text files, in a fixed order."""
    files = [path for path in ROOT.glob("*") if path.is_file()]
    for part in PROJECT_PARTS:
        files.extend(path for path in (ROOT / part).rglob("*") if path.is_file())
    return sorted(
        path
        for path in files
        if path.suffix in TEXT_SUFFIXES and "__pycache__" not in path.parts
    )


def test_the_scan_sees_the_project() -> None:
    names = {path.relative_to(ROOT).as_posix() for path in project_text_files()}
    assert "README.md" in names
    assert "tests/test_app_bundle.py" in names
    assert "scripts/build_app.zsh" in names


def test_home_folders_are_placeholders() -> None:
    found = []
    for path in project_text_files():
        text = path.read_text(encoding="utf-8")
        for match in HOME_FOLDER.finditer(text):
            if match.group(1) not in PLACEHOLDERS:
                found.append(f"{path.relative_to(ROOT)}: {match.group(0)}")
    assert found == []
