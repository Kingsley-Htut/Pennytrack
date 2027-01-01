"""GitHub's checks and the rules for ``main`` fit together (NFR-28, NFR-33).

GitHub waits for ever for a required check that no job reports, and ignores a
job that no rule requires. So the two files are compared here.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name: str) -> str:
    """Return the text of a file in the project folder."""
    return (ROOT / name).read_text(encoding="utf-8")


def job_names() -> set[str]:
    """Return the names that GitHub gives the workflow's jobs."""
    jobs = read(".github/workflows/ci.yml").split("\njobs:\n", 1)[1]
    names = set()
    for part in re.split(r"^  (?=\w+:$)", jobs, flags=re.M)[1:]:
        name = part.split(":", 1)[0]
        matrix = re.search(r"python-version: \[(.+)\]", part)
        if matrix is None:
            names.add(name)
        else:
            versions = re.findall(r'"([\d.]+)"', matrix.group(1))
            names.update(f"{name} ({version})" for version in versions)
    return names


def rules() -> dict[str, dict]:
    """Return the rules for main: type -> parameters."""
    ruleset = json.loads(read(".github/rulesets/main.json"))
    return {rule["type"]: rule.get("parameters", {}) for rule in ruleset["rules"]}


def test_every_job_is_required_before_a_merge() -> None:
    checks = rules()["required_status_checks"]
    required = {check["context"] for check in checks["required_status_checks"]}
    assert required == job_names() == {"checks (3.11)", "checks (3.13)", "image"}
    assert checks["strict_required_status_checks_policy"] is True


def test_nobody_can_go_around_the_rules() -> None:
    ruleset = json.loads(read(".github/rulesets/main.json"))
    assert ruleset["enforcement"] == "active"
    assert ruleset["bypass_actors"] == []
    assert ruleset["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    assert {"deletion", "non_fast_forward", "pull_request"} <= set(rules())
    assert rules()["pull_request"]["allowed_merge_methods"] == ["squash"]


def test_no_check_can_be_left_out_for_some_files() -> None:
    text = read(".github/workflows/ci.yml")
    assert "paths" not in text
    assert not re.search(r"^\s*(if|continue-on-error):", text, re.M)


def test_actions_are_named_by_their_exact_code_and_only_read() -> None:
    text = read(".github/workflows/ci.yml")
    used = re.findall(r"uses: (\S+)( # v[\d.]+)?", text)
    assert used
    for action, version in used:
        assert re.fullmatch(r"[\w-]+/[\w-]+@[0-9a-f]{40}", action), action
        assert version, action
    assert "\npermissions:\n  contents: read\n" in text
    assert "write" not in text


def test_github_and_compose_use_the_same_postgres() -> None:
    pattern = r"image: (postgres:\S+)"
    # compose.yaml starts two of them: the main database, and the list of deleted
    # accounts (ADR 0048).
    found = [
        set(re.findall(pattern, read(name)))
        for name in (".github/workflows/ci.yml", "compose.yaml")
    ]
    assert found[0] == found[1] and len(found[0]) == 1
    # The script for a developer's computer must not take the two for one long name.
    assert "compose.yaml | sort -u)" in read("scripts/test_with_postgres.zsh")
