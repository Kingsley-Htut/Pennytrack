"""The third-party notices list exactly what is inside PennyTrack.app.

PennyTrack.app carries Python and 20 packages made by other people, and their
licences ask for their notices to travel with every copy (ADR 0030,
ADR 0032). ``src/pennytrack/THIRD-PARTY-NOTICES.md`` is inside the app and
gives each package's version, licence and licence text. These checks keep it
in step with the exact versions Briefcase installs (pyproject.toml); the
release script checks the built app against it on the Mac.
"""

import re
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ROOT / "src/pennytrack/THIRD-PARTY-NOTICES.md"
PACKAGE_HEADING = re.compile(r"^### (\S+) (\S+)$", re.MULTILINE)


def notices() -> str:
    """Return the notices file's text."""
    return NOTICES.read_text(encoding="utf-8")


def pins() -> dict[str, str]:
    """Return the app's exact requirements as {normalised name: version}."""
    with (ROOT / "pyproject.toml").open("rb") as file:
        app = tomllib.load(file)["tool"]["briefcase"]["app"]["pennytrack"]
    result = {}
    for line in app["requires"]:
        requirement = Requirement(line)
        (specifier,) = requirement.specifier
        result[canonicalize_name(requirement.name)] = specifier.version
    return result


def sections() -> dict[str, str]:
    """Return each package's section: {heading: text up to the next heading}."""
    text = notices().split("\n## Python packages\n", 1)[1]
    parts = re.split(r"^(### .+)$", text, flags=re.MULTILINE)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def test_the_notices_list_exactly_the_packages_in_the_app() -> None:
    listed = {
        canonicalize_name(name): version
        for name, version in PACKAGE_HEADING.findall(notices())
    }
    assert listed == pins()


def test_the_packages_are_in_alphabetical_order() -> None:
    names = [name.lower() for name, _ in PACKAGE_HEADING.findall(notices())]
    assert names == sorted(names)


def test_every_package_names_its_licence_and_gives_its_terms() -> None:
    for heading, body in sections().items():
        assert re.search(r"^Licence: \S", body, re.MULTILINE), heading
        assert "```text\n" in body, heading
        assert (
            "Permission is hereby granted" in body
            or ("Redistribution and use in source and binary forms" in body)
            or ("PYTHON SOFTWARE FOUNDATION LICENSE" in body)
            or ("Zope Public License" in body)
        ), heading


def test_python_and_briefcase_are_covered() -> None:
    text = notices()
    assert "## Python\n" in text
    assert "lib/python3.12/LICENSE.txt" in text
    assert "## BeeWare Briefcase\n" in text
    assert "Copyright (c) 2014 Russell Keith-Magee." in text


def test_the_file_is_where_briefcase_copies_the_package_from() -> None:
    with (ROOT / "pyproject.toml").open("rb") as file:
        app = tomllib.load(file)["tool"]["briefcase"]["app"]["pennytrack"]
    assert app["sources"] == ["src/pennytrack"]
    assert NOTICES.parent == ROOT / app["sources"][0]


def test_the_release_script_checks_the_same_file() -> None:
    script = (ROOT / "scripts/package_release.zsh").read_text(encoding="utf-8")
    assert "notices_source=src/pennytrack/THIRD-PARTY-NOTICES.md\n" in script
    assert (
        "notices_in_app=Contents/Resources/app/pennytrack/THIRD-PARTY-NOTICES.md\n"
        in script
    )
