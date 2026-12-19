"""The desktop dependencies: declared for the Mac only, kept out of CI.

ADR 0024 chose pywebview for the window and ADR 0025 chose Briefcase to build
the app. ADR 0027 keeps both out of the Linux CI jobs. These checks read the
project files, so they run everywhere. The last ones also check the installed
versions, and are skipped where the desktop dependencies are not installed.
"""

import importlib
import importlib.metadata
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MAC_ONLY = "sys_platform == 'darwin'"

# Exact versions for everything that touches the window or builds the app.
PINNED = {
    "pywebview": "6.2.1",
    "pyobjc-core": "13.1",
    "pyobjc-framework-Cocoa": "13.1",
    "pyobjc-framework-Quartz": "13.1",
    "pyobjc-framework-WebKit": "13.1",
    "pyobjc-framework-Security": "13.1",
    "pyobjc-framework-UniformTypeIdentifiers": "13.1",
    "briefcase": "0.4.8",
}
DESKTOP_ONLY = ("pywebview", "pyobjc", "briefcase")


def project() -> dict:
    """Return the ``[project]`` table of pyproject.toml."""
    with (ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)["project"]


def requirement_lines(name: str) -> list[str]:
    """Return a requirements file's lines without comments and blank lines."""
    text = (ROOT / name).read_text(encoding="utf-8")
    lines = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return [line for line in lines if line]


def test_core_dependencies_have_no_desktop_package() -> None:
    for requirement in project()["dependencies"]:
        assert not requirement.lower().startswith(DESKTOP_ONLY), requirement


def test_desktop_extra_holds_pywebview_for_macos_only() -> None:
    extra = project()["optional-dependencies"]["desktop"]
    assert extra, "the desktop extra is empty"
    assert any(item.startswith("pywebview") for item in extra)
    for requirement in extra:
        assert requirement.replace('"', "'").endswith(MAC_ONLY), requirement


def test_desktop_extra_allows_the_pinned_pywebview() -> None:
    (pywebview,) = [
        item
        for item in project()["optional-dependencies"]["desktop"]
        if item.startswith("pywebview")
    ]
    assert ">=6.2.1" in pywebview and "<7" in pywebview


def test_briefcase_is_a_development_tool_only() -> None:
    declared = project()["dependencies"] + [
        item for items in project()["optional-dependencies"].values() for item in items
    ]
    assert not any(item.lower().startswith("briefcase") for item in declared)


def test_requirements_desktop_builds_on_the_dev_requirements() -> None:
    lines = requirement_lines("requirements-desktop.txt")
    assert lines[:2] == ["-r requirements-dev.txt", "-e .[desktop]"]


@pytest.mark.parametrize(("name", "version"), sorted(PINNED.items()))
def test_requirements_desktop_pins_exact_versions(name: str, version: str) -> None:
    pattern = rf"{re.escape(name)}=={re.escape(version)}(\s*;.*)?"
    lines = requirement_lines("requirements-desktop.txt")
    assert any(re.fullmatch(pattern, line) for line in lines), name


def test_window_pins_apply_to_macos_only() -> None:
    for line in requirement_lines("requirements-desktop.txt"):
        if line.startswith(("pywebview", "pyobjc")):
            assert line.replace('"', "'").endswith(MAC_ONLY), line


def test_ci_requirements_have_no_desktop_package() -> None:
    for line in requirement_lines("requirements-dev.txt"):
        assert "desktop" not in line
        assert not line.lower().startswith(DESKTOP_ONLY), line


def installed_version(distribution: str) -> str:
    """Return an installed distribution's version, or skip the test."""
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        pytest.skip(f"{distribution} is not installed (desktop dependencies)")


@pytest.mark.parametrize(("name", "version"), sorted(PINNED.items()))
def test_installed_desktop_versions_match_the_pins(name: str, version: str) -> None:
    assert installed_version(name) == version


def test_installed_window_toolkit_imports() -> None:
    installed_version("pywebview")
    for module in ("webview", "objc", "WebKit"):
        assert importlib.import_module(module) is not None
