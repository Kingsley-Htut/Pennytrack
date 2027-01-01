"""Publishing the image: only on purpose, and checked from outside (ADR 0050)."""

import io
import json
import re
import shlex
import sys
import urllib.error
from email.message import Message
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_container_image as container  # noqa: E402
import check_published_image as published  # noqa: E402

WORKFLOW = (ROOT / ".github/workflows/publish-image.yml").read_text(encoding="utf-8")
SCRIPT = (ROOT / "scripts/publish_image.zsh").read_text(encoding="utf-8")
COMMIT = "0123456789abcdef0123456789abcdef01234567"
DIGEST = "sha256:" + "ab" * 32


# The workflow


def test_it_runs_only_when_somebody_starts_it() -> None:
    events = WORKFLOW.split("\non:\n")[1].split("\npermissions:")[0]
    assert re.findall(r"^  (\w+):", events, re.M) == ["workflow_dispatch"]
    assert '"$GITHUB_REF" != refs/heads/main' in WORKFLOW
    assert '"$GITHUB_SHA" != "$ASKED"' in WORKFLOW


def test_it_may_write_only_to_the_registry() -> None:
    assert "\npermissions:\n  contents: read\n" in WORKFLOW
    assert re.findall(r"(\S+): write", WORKFLOW) == ["packages"]
    assert re.findall(r"secrets\.(\w+)", WORKFLOW) == ["GITHUB_TOKEN"]
    assert "persist-credentials: false" in WORKFLOW


def test_what_somebody_typed_never_becomes_a_command() -> None:
    used = re.findall(r"^(.*)\$\{\{ (.+?) \}\}", WORKFLOW, re.M)
    assert [(before.strip(), name) for before, name in used] == [
        ("ASKED:", "inputs.commit"),
        ("TOKEN:", "secrets.GITHUB_TOKEN"),
    ]


def test_its_helpers_are_the_ones_of_the_other_checks() -> None:
    used = re.findall(r"uses: (\S+ # \S+)", WORKFLOW)
    other = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert len(used) == WORKFLOW.count("uses:") == 1
    assert all(action in other for action in used)


def test_it_checks_before_it_publishes_and_never_moves_a_name() -> None:
    steps = [
        WORKFLOW.index(text)
        for text in (
            "docker build",
            "check_container_image.py",
            "docker login",
            "docker push",
        )
    ]
    assert steps == sorted(steps)
    assert "latest" not in WORKFLOW.replace("ubuntu-latest", "")
    assert WORKFLOW.index("if ! found=") < WORKFLOW.index("docker push")


def test_every_file_means_the_same_image() -> None:
    assert f"NAME: {published.NAME}\n" in WORKFLOW
    assert f'NAME="{published.NAME}"' in SCRIPT
    assert 'WORKFLOW="publish-image.yml"' in SCRIPT


def test_the_script_asks_before_it_starts() -> None:
    assert SCRIPT.index('[[ "$answer" == publish ]]') < SCRIPT.index("gh workflow run")
    required = json.loads((ROOT / ".github/rulesets/main.json").read_text("utf-8"))
    (rule,) = [r for r in required["rules"] if r["type"] == "required_status_checks"]
    names = {check["context"] for check in rule["parameters"]["required_status_checks"]}
    listed = re.search(r"^for name in (.+); do$", SCRIPT, re.M)
    assert listed is not None and set(shlex.split(listed[1])) == names


# The check from outside


class Registry:
    """A made-up registry. It remembers what it was asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, answer: object) -> None:
        self.answer = answer
        self.asked: list[tuple[str, dict[str, str]]] = []
        monkeypatch.setattr(published, "fetch", self.fetch)

    def fetch(self, url: str, headers: dict[str, str]) -> tuple[dict[str, str], bytes]:
        self.asked.append((url, headers))
        if "/token?" in url:
            return {}, b'{"token": "anonymous"}'
        if isinstance(self.answer, int):
            raise urllib.error.HTTPError(
                url, self.answer, "", Message(), io.BytesIO(b"")
            )
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"docker-content-digest": str(self.answer)}, b"{}"


def test_it_asks_without_signing_in(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = Registry(monkeypatch, DIGEST)
    assert published.public_digest(COMMIT) == DIGEST
    (token, nothing), (manifest, headers) = registry.asked
    assert nothing == {}
    assert token.endswith(f"scope=repository:{published.REPOSITORY}:pull")
    assert manifest.endswith(f"/manifests/{COMMIT}")
    assert headers["Authorization"] == "Bearer anonymous"


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (401, "not public"),
        (403, "not public"),
        (404, "no published image"),
        (500, "answered 500"),
        (TimeoutError("made-up"), "did not answer (TimeoutError)"),
        ("latest", "gave no digest"),
        (DIGEST + "0", "gave no digest"),
    ],
)
def test_it_says_what_is_wrong(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: object,
    message: str,
) -> None:
    Registry(monkeypatch, answer)
    monkeypatch.setattr(container, "find_docker", lambda: None)
    assert published.main([COMMIT]) == 1
    printed = capsys.readouterr()
    assert message in printed.err and "DONE" not in printed.out


@pytest.mark.parametrize("commit", ["main", COMMIT[:7], COMMIT.upper(), f"{COMMIT}\n"])
def test_it_needs_a_whole_commit(
    commit: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert published.main([commit]) == 1
    assert "full commit" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("revision", "checks", "code"),
    [(COMMIT, 0, 0), (COMMIT, 1, 1), ("f" * 40, 0, 1), (None, 0, 1)],
)
def test_it_downloads_by_digest_and_runs_every_check(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    revision: str | None,
    checks: int,
    code: int,
) -> None:
    Registry(monkeypatch, DIGEST)
    image = f"{published.NAME}@{DIGEST}"
    called: list[tuple[str, ...]] = []
    labels = revision and {"org.opencontainers.image.revision": revision}

    def docker(*arguments: str) -> str:
        called.append(arguments)
        return json.dumps([{"Config": {"Labels": labels}}])

    monkeypatch.setattr(container, "docker", docker)
    monkeypatch.setattr(container, "find_docker", lambda: None)
    monkeypatch.setattr(container, "main", lambda argv: checks + (argv != [image]))
    assert published.main([COMMIT]) == code
    assert (called[0][0], called[0][-1]) == ("pull", image)
    assert (
        f"DONE: this is the published image:\n  {image}" in capsys.readouterr().out
    ) == (code == 0)
