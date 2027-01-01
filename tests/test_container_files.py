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
    pattern = r"^([\w-]+)(?:\[\w+\])?==(\S+)"
    found = re.findall(pattern, read("requirements-hosted.txt"), re.M)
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
    for name in ("requirements-hosted.txt", "requirements-operator.txt"):
        blocks = re.split(r"^(?=[\w-]+(?:\[\w+\])?==)", read(name), flags=re.M)[1:]
        assert blocks
        for block in blocks:
            assert "--hash=sha256:" in block, block.splitlines()[0]
    assert "--require-hashes" in read("Dockerfile")


def test_the_base_images_are_named_by_fingerprint() -> None:
    stages = re.findall(r"^FROM (\S+)", read("Dockerfile"), re.M)
    bases = [stage for stage in stages if not stage == "build"]
    assert len(bases) == 2
    assert len(set(bases)) == 1
    assert re.fullmatch(rf"python:3\.13\.\d+-slim{DIGEST}", bases[0])
    assert re.search(rf"image: postgres:18\.\d+{DIGEST}$", read("compose.yaml"), re.M)


def test_nothing_runs_as_root() -> None:
    users = re.findall(r"^USER (\S+)", read("Dockerfile"), re.M)
    assert users == ["10001:10001", "10001:10001"]


def test_the_website_takes_nothing_from_the_migration_image() -> None:
    lines = read("Dockerfile").splitlines()
    text = "\n".join(line for line in lines if not line.startswith("#"))
    build, _, website = re.split(r"^FROM ", text, flags=re.M)[1:]
    assert re.findall(r"^COPY (.+)$", website, re.M) == [
        "--from=build /app /app",
        "LICENSE /app/LICENSE",
    ]
    for word in ("operator", "migrat", "alembic"):
        assert word not in build.lower()
        assert word not in read("requirements-hosted.txt").lower()


def test_the_images_use_the_versions_the_tests_use() -> None:
    extras = tomllib.loads(read("pyproject.toml"))["project"]["optional-dependencies"]
    for extra, name in (
        ("hosted", "requirements-hosted.txt"),
        ("operator", "requirements-operator.txt"),
    ):
        for item in extras[extra]:
            package, version = re.sub(r"\[.*\]", "", item).split("==")
            pattern = rf"^{package}(\[\w+\])?=={re.escape(version)} "
            assert re.search(pattern, read(name), re.M), item


def test_the_image_leaves_out_everything_that_is_not_named() -> None:
    lines = read(".dockerignore").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]
    assert rules[0] == "*"
    assert {rule for rule in rules if rule.startswith("!")} == {
        "!LICENSE",
        "!requirements-hosted.txt",
        "!src/pennytrack",
        "!src/pennytrack_hosted",
        "!requirements-operator.txt",
        "!migrations",
        "!scripts/migrate_database.py",
        "!scripts/invitations.py",
        "!scripts/deleted_accounts.py",
    }


def test_only_this_computer_can_open_the_local_website() -> None:
    text = read("compose.yaml")
    assert re.findall(r"ports: (.*)", text) == ['["127.0.0.1:8000:8000"]']
    assert "networks: [back]" in text
    assert "internal: true" in text


def test_no_secret_is_written_down() -> None:
    text = read("compose.yaml")
    for name in (
        "PENNYTRACK_SECRET_KEY",
        "PENNYTRACK_LOCAL_PASSWORD",
        "PENNYTRACK_LOCAL_APP_PASSWORD",
        "PENNYTRACK_LOCAL_BACKUP_PASSWORD",
        "PENNYTRACK_LOCAL_LIST_PASSWORD",
        "PENNYTRACK_HEALTH_KEY",
        "PENNYTRACK_LOCAL_RECORDER_PASSWORD",
        "PENNYTRACK_GOOGLE_CLIENT_ID",
        "PENNYTRACK_GOOGLE_CLIENT_SECRET",
    ):
        assert f"${{{name}:-}}" in text
    assert "SECRET" not in read("Dockerfile")


@pytest.mark.parametrize(
    "name",
    [
        "app/src/pennytrack/web/app.py",
        "app/packages/flask/app.py",
        "app/packages/certifi/cacert.pem",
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
        "app/packages/certifi/private.pem",
        "app/src/pennytrack_hosted/cacert.pem",
        "app/README.md",
        "app/migrations/env.py",
        "app/scripts/migrate_database.py",
        "app/scripts/invitations.py",
        "app/scripts/deleted_accounts.py",
        "app/operator/alembic/__init__.py",
        "app/packages/alembic/__init__.py",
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


def test_the_local_website_uses_the_restricted_login() -> None:
    addresses = re.findall(r"PENNYTRACK_DATABASE_URL: (\S+)", read("compose.yaml"))
    assert len(addresses) == 1
    assert addresses[0].startswith("postgresql://pennytrack_app:")


def test_the_local_list_of_deleted_accounts_is_on_another_server() -> None:
    text = read("compose.yaml")
    addresses = re.findall(r"PENNYTRACK_DELETED_LIST_URL: (\S+)", text)
    assert len(addresses) == 1
    assert addresses[0].startswith("postgresql://pennytrack_recorder:")
    assert addresses[0].endswith("@deleted-list/deleted")
    images = re.findall(r"image: (postgres:\S+)", text)
    assert len(images) == 2 and len(set(images)) == 1
