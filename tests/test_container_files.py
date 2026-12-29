"""The files that build and run the container image keep their promises.

They are read as text, so no Docker is needed. ``scripts/
check_container_image.py`` checks a built image.
"""

import importlib.util
import os
import re
import shutil
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
DIGEST = r"@sha256:[0-9a-f]{64}"


def read(name: str) -> str:
    """Return the text of a file in the project folder."""
    return (ROOT / name).read_text(encoding="utf-8")


def load_checker() -> ModuleType:
    """Import scripts/check_container_image.py, which is not a package."""
    path = ROOT / "scripts" / "check_container_image.py"
    spec = importlib.util.spec_from_file_location("check_container_image", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hosted_pins() -> dict[str, str]:
    """Return the packages in the image: name -> version."""
    found = re.findall(r"^([\w-]+)==(\S+)", read("requirements-hosted.txt"), re.M)
    return {name.lower(): version for name, version in found}


def test_the_image_and_the_mac_app_use_the_same_versions() -> None:
    project = tomllib.loads(read("pyproject.toml"))
    pins = project["tool"]["briefcase"]["app"]["pennytrack"]["requires"]
    mac = dict(pin.lower().split("==") for pin in pins)
    hosted = hosted_pins()
    assert {"flask", "flask-wtf", "waitress"} <= set(hosted)
    shared = {name: version for name, version in hosted.items() if name in mac}
    assert shared == {name: mac[name] for name in shared}
    for name in ("pywebview", "pyobjc-core", "briefcase", "pytest", "ruff"):
        assert name not in hosted


def test_every_package_has_a_fingerprint() -> None:
    text = read("requirements-hosted.txt")
    for block in re.split(r"^(?=[\w-]+==)", text, flags=re.M)[1:]:
        assert "--hash=sha256:" in block, block.splitlines()[0]
    assert "--require-hashes" in read("Dockerfile")


def test_the_base_images_are_named_by_fingerprint() -> None:
    bases = re.findall(r"^FROM (\S+)", read("Dockerfile"), re.M)
    assert len(bases) == 2
    assert len(set(bases)) == 1
    assert re.fullmatch(rf"python:3\.13\.\d+-slim{DIGEST}", bases[0])
    assert re.search(rf"image: postgres:18\.\d+{DIGEST}$", read("compose.yaml"), re.M)


def test_the_website_does_not_run_as_root() -> None:
    users = re.findall(r"^USER (\S+)", read("Dockerfile"), re.M)
    assert users == ["10001:10001"]


def test_the_image_leaves_out_everything_that_is_not_named() -> None:
    lines = read(".dockerignore").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]
    assert rules[0] == "*"
    assert {rule for rule in rules if rule.startswith("!")} == {
        "!LICENSE",
        "!requirements-hosted.txt",
        "!src/pennytrack",
        "!src/pennytrack_hosted",
    }


def test_only_this_computer_can_open_the_local_website() -> None:
    text = read("compose.yaml")
    assert re.findall(r"ports: (.*)", text) == ['["127.0.0.1:8000:8000"]']
    assert "networks: [back]" in text
    assert "internal: true" in text


def test_no_secret_is_written_down() -> None:
    text = read("compose.yaml")
    for name in ("PENNYTRACK_SECRET_KEY", "PENNYTRACK_LOCAL_PASSWORD"):
        assert f"${{{name}:-}}" in text
    assert "SECRET" not in read("Dockerfile")


@pytest.mark.parametrize(
    "name",
    [
        "app/src/pennytrack/web/app.py",
        "app/packages/flask/app.py",
        "app/LICENSE",
        "usr/lib/python3/test/sample.db",
    ],
)
def test_the_checker_accepts_what_belongs_in_the_image(name: str) -> None:
    assert load_checker().find_problems([name]) == []


@pytest.mark.parametrize(
    "name",
    [
        "app/tests/test_x.py",
        "app/src/pennytrack/tests/test_x.py",
        "app/src/pennytrack/desktop/window.py",
        "app/src/.git/config",
        "app/src/pennytrack/.env",
        "app/src/pennytrack/pennytrack.db",
        "app/src/pennytrack/export.csv",
        "app/src/pennytrack/server.key",
        "app/README.md",
        "./app/src/other/file.py",
    ],
)
def test_the_checker_finds_what_must_not_be_in_the_image(name: str) -> None:
    assert load_checker().find_problems([name])


def test_the_checker_finds_docker_where_docker_desktop_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    command = tmp_path / "docker"
    command.write_text("#!/bin/sh\n", encoding="utf-8")
    command.chmod(0o755)
    checker = load_checker()
    monkeypatch.setattr(checker, "DOCKER_FOLDERS", (tmp_path,))
    monkeypatch.setenv("PATH", os.devnull)
    checker.find_docker()
    assert shutil.which("docker") == str(command)


def test_the_checker_says_so_when_there_is_no_docker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    checker = load_checker()
    monkeypatch.setattr(checker, "DOCKER_FOLDERS", (tmp_path,))
    monkeypatch.setenv("PATH", os.devnull)
    assert checker.main(["name:tag"]) == 1
    assert "The docker command was not found." in capsys.readouterr().err
