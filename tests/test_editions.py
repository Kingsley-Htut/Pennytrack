"""The Mac edition never depends on the hosted one (ADR 0033, NFR-41)."""

import ast
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "src" / "pennytrack"
HOSTED = "pennytrack_hosted"

# Imports every module of the local edition that this computer can import,
# with the hosted package blocked, and then builds the web app.
IMPORT_EVERYTHING = f"""
import importlib, pkgutil, sys, tempfile, pathlib
sys.modules["{HOSTED}"] = None
sys.modules["psycopg"] = None
sys.modules["psycopg_pool"] = None
sys.modules["alembic"] = None
import pennytrack
for module in pkgutil.walk_packages(pennytrack.__path__, "pennytrack."):
    if module.name != "pennytrack.__main__":
        importlib.import_module(module.name)
from pennytrack.web import create_app
app = create_app(pathlib.Path(tempfile.mkdtemp()) / "test.db")
assert app.test_client().get("/", base_url="http://localhost").status_code == 200
print("ready")
"""


def imported_names(path: Path) -> set[str]:
    """Return every module name that a Python file imports."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_no_local_module_imports_the_hosted_edition() -> None:
    files = sorted(LOCAL.rglob("*.py"))
    assert len(files) > 40
    for path in files:
        roots = {name.split(".")[0] for name in imported_names(path)}
        assert HOSTED not in roots, path


def test_the_local_edition_works_without_the_hosted_one() -> None:
    done = subprocess.run(
        [sys.executable, "-c", IMPORT_EVERYTHING],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ready"


def test_the_mac_app_does_not_contain_the_hosted_edition() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    sources = project["tool"]["briefcase"]["app"]["pennytrack"]["sources"]
    assert sources == ["src/pennytrack"]
    assert (ROOT / "src" / HOSTED).is_dir()
    assert not (LOCAL / HOSTED).exists()


def test_the_shared_pages_do_not_name_the_mac_parts() -> None:
    for name in ("api", "errors", "pages", "shared_app"):
        for module in imported_names(LOCAL / "web" / f"{name}.py"):
            for part in ("sqlite", "desktop", "backups", "import_1_0", "local_edition"):
                assert part not in module, f"{name}.py imports {module}"


def test_the_hosted_packages_stay_out_of_the_mac_app() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    extras = project["project"]["optional-dependencies"]
    hosted = [*extras["hosted"], *extras["operator"]]
    names = [re.split(r"[\[=<>;]", item)[0].lower() for item in hosted]
    assert "psycopg" in names
    assert all("==" in item for item in hosted)
    app = project["tool"]["briefcase"]["app"]["pennytrack"]["requires"]
    core = project["project"]["dependencies"]
    for item in (*app, *core):
        assert not item.lower().startswith(tuple(names)), item
