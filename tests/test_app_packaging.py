"""Briefcase's settings for building PennyTrack.app (ADR 0025, ADR 0028).

Briefcase only builds on a Mac (ADR 0027), so these checks read its settings
in pyproject.toml: the agreed names, the icon files, the licence setting and
the exact versions of everything inside the app. The build itself, its
signature and the built app are checked on the owner's Mac
(docs/manual-app-checklist.md, section 11). Where the desktop dependencies
are installed, the last checks also compare the pins with what is installed.
"""

import importlib.metadata
import re
import tomllib
from pathlib import Path

import pytest
from packaging.licenses import canonicalize_license_expression
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]

# Agreed in docs/requirements-v3.md, section 9.
BUNDLE_IDENTIFIER = "io.github.kingsley-htut.pennytrack"
APP_NAME = "PennyTrack"

# Everything the app imports, directly or through its dependencies. Briefcase
# installs exactly these, so a new dependency must be added here on purpose.
IN_THE_APP = {
    "flask",
    "flask-wtf",
    "waitress",
    "werkzeug",
    "jinja2",
    "itsdangerous",
    "wtforms",
    "click",
    "blinker",
    "markupsafe",
    "pywebview",
    "pyobjc-core",
    "pyobjc-framework-cocoa",
    "pyobjc-framework-quartz",
    "pyobjc-framework-webkit",
    "pyobjc-framework-security",
    "pyobjc-framework-uniformtypeidentifiers",
    "proxy-tools",
    "bottle",
    "typing-extensions",
}


def pyproject() -> dict:
    """Return pyproject.toml as a dictionary."""
    with (ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)


def briefcase() -> dict:
    """Return the ``[tool.briefcase]`` table."""
    return pyproject()["tool"]["briefcase"]


def app() -> dict:
    """Return the settings of the one app, ``pennytrack``."""
    return briefcase()["app"]["pennytrack"]


def pins() -> dict[str, str]:
    """Return the app's requirements as {normalised name: exact version}."""
    result = {}
    for line in app()["requires"]:
        requirement = Requirement(line)
        (specifier,) = requirement.specifier
        assert specifier.operator == "==", line
        result[canonicalize_name(requirement.name)] = specifier.version
    return result


def test_there_is_one_app_named_pennytrack() -> None:
    assert list(briefcase()["app"]) == ["pennytrack"]


def test_the_bundle_identifier_is_the_agreed_one() -> None:
    # Briefcase joins the bundle and the app name.
    assert f"{briefcase()['bundle']}.pennytrack" == BUNDLE_IDENTIFIER


def test_the_app_is_called_pennytrack() -> None:
    assert app()["formal_name"] == APP_NAME


def test_the_app_holds_the_package_only() -> None:
    assert app()["sources"] == ["src/pennytrack"]
    assert (ROOT / "src/pennytrack/__main__.py").is_file()


def test_the_icon_is_the_committed_app_icon() -> None:
    icon = ROOT / app()["icon"]
    assert icon == ROOT / "packaging/icons/PennyTrack"
    assert icon.with_suffix(".icns").is_file()
    assert icon.with_suffix(".png").is_file()


def test_the_app_is_built_for_apple_silicon_only() -> None:
    assert app()["macOS"]["universal_build"] is False


def test_pip_s_scripts_are_left_out_of_the_app() -> None:
    # Their first line names the build folder on the Mac that built the app
    # (ADR 0032); scripts/package_release.zsh refuses an app that has them.
    assert app()["macOS"]["cleanup_paths"] == [
        "{app.formal_name}.app/Contents/Resources/app_packages/bin"
    ]


def test_the_version_comes_from_the_package() -> None:
    assert "version" not in briefcase()
    assert "version" not in app()
    assert "version" in pyproject()["project"]["dynamic"]


def test_the_description_fits_briefcase_s_limit() -> None:
    # Briefcase takes the app's description from [project] and warns when it
    # is longer than 80 characters, because some formats cut it off.
    description = pyproject()["project"]["description"]
    assert "Mac app" in description
    assert len(description) <= 80


def test_the_project_and_the_app_are_under_the_mit_licence() -> None:
    # ADR 0030: the same SPDX expression and licence file in both places.
    for settings in (pyproject()["project"], briefcase()):
        assert settings["license"] == "MIT"
        assert canonicalize_license_expression(settings["license"]) == "MIT"
        assert settings["license-files"] == ["LICENSE"]
    assert (ROOT / "LICENSE").is_file()


def test_the_build_tool_can_read_the_licence_expression() -> None:
    # setuptools reads a licence expression and license-files from 77.0.3.
    requires = pyproject()["build-system"]["requires"]
    assert requires == ["setuptools>=77.0.3"]


def test_every_requirement_is_one_exact_version() -> None:
    lines = app()["requires"]
    assert len(pins()) == len(lines), "a package is listed twice"
    for line in lines:
        assert re.fullmatch(r"[A-Za-z0-9_.-]+==[0-9.]+", line), line


def test_the_app_holds_exactly_the_agreed_packages() -> None:
    assert set(pins()) == IN_THE_APP


def test_the_pins_meet_the_project_dependencies() -> None:
    pinned = pins()
    for line in pyproject()["project"]["dependencies"]:
        requirement = Requirement(line)
        version = pinned[canonicalize_name(requirement.name)]
        assert requirement.specifier.contains(version), (line, version)


def test_the_pins_meet_the_desktop_extra() -> None:
    pinned = pins()
    for line in pyproject()["project"]["optional-dependencies"]["desktop"]:
        requirement = Requirement(line)
        version = pinned[canonicalize_name(requirement.name)]
        assert requirement.specifier.contains(version), (line, version)


def test_the_pins_match_requirements_desktop() -> None:
    pinned = pins()
    text = (ROOT / "requirements-desktop.txt").read_text(encoding="utf-8")
    checked = 0
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if "==" not in line:
            continue
        requirement = Requirement(line)
        name = canonicalize_name(requirement.name)
        if name == "briefcase":
            continue
        (specifier,) = requirement.specifier
        assert pinned[name] == specifier.version, line
        checked += 1
    assert checked == 7


def test_briefcase_is_not_inside_the_app() -> None:
    assert "briefcase" not in pins()


def test_wheels_are_found_in_the_ignored_build_folder() -> None:
    assert app()["requirement_installer_args"] == ["--find-links", "build/wheels"]


@pytest.mark.parametrize("folder", ["build/", "dist/", "/logs/", "/.briefcase/"])
def test_briefcase_output_is_ignored_by_git(folder: str) -> None:
    # build/ holds the app and the wheels, dist/ packages, logs/ the logs of
    # failed commands, and .briefcase/ the environment Briefcase installs the
    # app's packages with. None of it is ever committed.
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert folder in ignored


def installed_version(distribution: str) -> str:
    """Return an installed distribution's version, or skip the test."""
    try:
        importlib.metadata.version("pywebview")
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("the desktop dependencies are not installed")
    return importlib.metadata.version(distribution)


@pytest.mark.parametrize("name", sorted(IN_THE_APP))
def test_the_installed_versions_match_the_pins(name: str) -> None:
    assert installed_version(name) == pins()[name]
