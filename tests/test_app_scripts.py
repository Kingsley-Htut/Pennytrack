"""The scripts that build and install PennyTrack.app (ADR 0029).

``scripts/build_app.zsh`` rebuilds the app with Briefcase and
``scripts/install_app.zsh`` puts it in the Applications folder. Briefcase,
codesign and the Applications folder exist only on a Mac, so the scripts run
here against a copy of the project in a temporary folder, with small
stand-ins for the Mac's tools and a temporary Applications folder
(``PENNYTRACK_APPLICATIONS``). The real build and install are checked on the
owner's Mac (docs/manual-app-checklist.md, sections 11 and 12). The runs need
zsh, so they are skipped where it is not installed.
"""

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts/build_app.zsh"
INSTALL = ROOT / "scripts/install_app.zsh"
SCRIPTS = (BUILD, INSTALL)

BUNDLE_IDENTIFIER = "io.github.kingsley-htut.pennytrack"
BUILT_APP = "build/pennytrack/macos/app/PennyTrack.app"
BUILT_FROM = "build/pennytrack/built-from.txt"
PREVIOUS = "build/installed-previous/PennyTrack.app"

ZSH = shutil.which("zsh")
# git in the copy of the project: a fixed author and none of the owner's
# settings (such as signing commits).
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}
needs_zsh = pytest.mark.skipif(ZSH is None, reason="zsh is not installed")


def text(script: Path) -> str:
    """Return a script's text."""
    return script.read_text(encoding="utf-8")


# --- What the scripts say ------------------------------------------------------


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_the_script_exists_and_says_how_to_run_it(script: Path) -> None:
    assert f"zsh scripts/{script.name}" in text(script)


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_the_script_has_no_exclamation_mark(script: Path) -> None:
    # zsh history expansion would change a "!" pasted into Terminal.
    assert "!" not in text(script)


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_the_script_never_touches_data_log_preferences_or_dock(script: Path) -> None:
    body = text(script)
    for forbidden in (
        "/.pennytrack",
        "$HOME",
        "~/",
        "Library/",
        "defaults ",
        "com.apple.dock",
        "killall",
        "sudo",
    ):
        assert forbidden not in body, forbidden


@pytest.mark.parametrize(
    ("script", "allowed"),
    [
        (BUILD, {'rm -rf -- "$app_build"'}),
        (INSTALL, {'rm -rf -- "$staging"', 'rm -rf -- "$previous"'}),
    ],
    ids=["build_app.zsh", "install_app.zsh"],
)
def test_the_script_deletes_only_its_own_folders(script: Path, allowed: set) -> None:
    removals = {
        line.strip()
        for line in text(script).splitlines()
        if re.search(r"\brm\b", line) and not line.lstrip().startswith("#")
    }
    assert removals == allowed


def test_the_folders_the_scripts_delete_are_build_output_or_their_own() -> None:
    assert "app_build=build/pennytrack\n" in text(BUILD)
    body = text(INSTALL)
    assert "staging=$applications/.$app_name.app.installing\n" in body
    assert "previous_folder=build/installed-previous\n" in body


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_the_script_names_the_agreed_app(script: Path) -> None:
    with (ROOT / "pyproject.toml").open("rb") as file:
        briefcase = tomllib.load(file)["tool"]["briefcase"]
    app = briefcase["app"]["pennytrack"]
    body = text(script)
    assert f"bundle_id={briefcase['bundle']}.pennytrack\n" in body
    assert f"app_name={app['formal_name']}\n" in body
    # Where Briefcase puts the app: build/<app>/macos/app/<formal name>.app
    assert "built_app=build/pennytrack/macos/app/$app_name.app\n" in body or (
        "app_build=build/pennytrack\n" in body
        and "built_app=$app_build/macos/app/$app_name.app\n" in body
    )


def test_the_build_script_repeats_no_version() -> None:
    # Versions are read from requirements-desktop.txt, pyproject.toml and the
    # package, so raising a pin never needs the script changed.
    assert not re.search(r"\d+\.\d+\.\d+", text(BUILD))


def test_build_output_and_the_previous_copy_are_ignored_by_git() -> None:
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "build/" in lines


@needs_zsh
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_zsh_can_read_the_script(script: Path) -> None:
    result = subprocess.run(
        [ZSH, "-n", str(script)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


# --- Running the scripts with stand-ins -------------------------------------------

# Each stand-in is a small sh script. Calls are recorded in $FAKE_LOG. A fake
# app's Info.plist is plain "key=value" lines.
STAND_INS = {
    "uname": """
case "$1" in
  -s) echo "${FAKE_SYSTEM:-Darwin}" ;;
  -m) echo arm64 ;;
esac
""",
    "pgrep": """
echo "pgrep $*" >> "$FAKE_LOG"
[ -n "$FAKE_RUNNING" ]
""",
    "codesign": """
echo "codesign $*" >> "$FAKE_LOG"
for last in "$@"; do :; done
case "$1" in
  --verify)
    [ -e "$last/Contents/BAD_SIGNATURE" ] && exit 1
    case "$last" in *.installing) [ -n "$FAKE_BAD_COPY" ] && exit 1 ;; esac
    exit 0 ;;
  -dv)
    echo "Signature=${FAKE_SIGNATURE:-adhoc}" >&2 ;;
esac
""",
    "plutil": """
sed -n "s/^$2=//p" "$4"
""",
    "lipo": """
echo arm64
""",
    "ditto": """
echo "ditto $*" >> "$FAKE_LOG"
cp -R "$1" "$2"
""",
    "open": """
echo "open $*" >> "$FAKE_LOG"
""",
    "briefcase": """
echo "briefcase $*" >> "$FAKE_LOG"
case "$1" in
  --version) echo "${FAKE_BRIEFCASE:-0.4.8}" ;;
  create)
    app=build/pennytrack/macos/app/PennyTrack.app
    mkdir -p "$app/Contents/MacOS"
    printf 'CFBundleIdentifier=%s\\nCFBundleShortVersionString=%s\\n' \\
      io.github.kingsley-htut.pennytrack "${FAKE_BUILT_VERSION:-$FAKE_VERSION}" \\
      > "$app/Contents/Info.plist" ;;
esac
""",
}


def write_stand_ins(folder: Path) -> None:
    """Write the stand-ins for the Mac's tools into ``folder``."""
    folder.mkdir(parents=True)
    for name, body in STAND_INS.items():
        path = folder / name
        path.write_text("#!/bin/sh\n" + body.lstrip(), encoding="utf-8")
        path.chmod(0o755)


def git(project: Path, *args: str) -> str:
    """Run git in ``project`` and return its output."""
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        cwd=project,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def fake_app(path: Path, version: str, *, bundle: str = BUNDLE_IDENTIFIER) -> Path:
    """Make a stand-in PennyTrack.app at ``path``."""
    (path / "Contents/MacOS").mkdir(parents=True)
    (path / "Contents/Info.plist").write_text(
        f"CFBundleIdentifier={bundle}\nCFBundleShortVersionString={version}\n",
        encoding="utf-8",
    )
    (path / "Contents/MacOS/PennyTrack").write_text(version, encoding="utf-8")
    return path


class Mac:
    """A copy of the project, stand-in tools and a temporary Applications."""

    version = "2.0.0"

    def __init__(self, tmp_path: Path) -> None:
        self.project = tmp_path / "Pennytrack"
        self.applications = tmp_path / "Applications"
        self.home = tmp_path / "home"
        self.log = tmp_path / "calls.log"
        self.bin = tmp_path / "bin"
        for folder in (self.project / "scripts", self.applications, self.home):
            folder.mkdir(parents=True)
        for script in SCRIPTS:
            shutil.copy(script, self.project / "scripts" / script.name)
        for name in ("pyproject.toml", "requirements-desktop.txt", ".gitignore"):
            shutil.copy(ROOT / name, self.project / name)
        package = self.project / "src/pennytrack"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(
            f'__version__ = "{self.version}"\n', encoding="utf-8"
        )
        self.make_venv()
        write_stand_ins(self.bin)
        self.log.touch()
        git(self.project, "init", "-q")
        git(self.project, "add", ".")
        git(self.project, "commit", "-q", "-m", "the project")
        self.env = {
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.home),
            "FAKE_LOG": str(self.log),
            "FAKE_VERSION": self.version,
            "PENNYTRACK_APPLICATIONS": str(self.applications),
            "LC_ALL": "C",
            **GIT_ENV,
        }

    def make_venv(self) -> None:
        """Make a .venv whose python records pip calls and runs the rest."""
        venv_bin = self.project / ".venv/bin"
        venv_bin.mkdir(parents=True)
        (venv_bin / "activate").write_text(
            f'export PATH="{venv_bin}:$PATH"\n', encoding="utf-8"
        )
        python = venv_bin / "python"
        python.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then\n'
            '  echo "python $*" >> "$FAKE_LOG"\n'
            "  exit 0\n"
            "fi\n"
            f'exec "{sys.executable}" "$@"\n',
            encoding="utf-8",
        )
        python.chmod(0o755)

    def run(
        self, script: str, *, answer: str = "", **env: str
    ) -> subprocess.CompletedProcess:
        """Run one of the scripts from the copy of the project."""
        return subprocess.run(
            [ZSH, str(self.project / "scripts" / script)],
            input=answer,
            capture_output=True,
            text=True,
            env={**self.env, **env},
            cwd=self.home,
            check=False,
            timeout=60,
        )

    def calls(self) -> str:
        """Return the recorded calls to the stand-ins."""
        return self.log.read_text(encoding="utf-8")

    def built(self, version: str = "2.0.0", *, commit: str | None = None) -> Path:
        """Make a built app and its built-from.txt, as build_app.zsh does."""
        app = fake_app(self.project / BUILT_APP, version)
        (self.project / BUILT_FROM).write_text(
            f"commit={commit or git(self.project, 'rev-parse', 'HEAD')}\n"
            "state=clean\n"
            f"version={version}\n"
            "built=2026-12-21 10:00:00 +1100\n",
            encoding="utf-8",
        )
        return app

    def installed_version(self) -> str:
        """Return the version of the installed stand-in app."""
        executable = self.applications / "PennyTrack.app/Contents/MacOS/PennyTrack"
        return executable.read_text(encoding="utf-8")

    def applications_list(self) -> list[str]:
        """Return the names in the Applications folder, hidden ones too."""
        return sorted(path.name for path in self.applications.iterdir())


@pytest.fixture
def mac(tmp_path: Path) -> Mac:
    if ZSH is None:
        pytest.skip("zsh is not installed")
    return Mac(tmp_path)


def last_line(result: subprocess.CompletedProcess) -> str:
    """Return the last line a script printed."""
    return result.stdout.strip().splitlines()[-1]


# --- build_app.zsh ----------------------------------------------------------------


def test_build_makes_the_app_and_records_where_it_came_from(mac: Mac) -> None:
    stale = mac.project / "build/pennytrack/old-file"
    stale.parent.mkdir(parents=True)
    stale.write_text("from an earlier build", encoding="utf-8")

    result = mac.run("build_app.zsh")

    assert result.returncode == 0, result.stdout + result.stderr
    assert last_line(result).startswith(f"DONE: built {BUILT_APP} (2.0.0, ")
    assert not stale.exists()
    head = git(mac.project, "rev-parse", "HEAD")
    built_from = (mac.project / BUILT_FROM).read_text(encoding="utf-8")
    assert built_from.splitlines()[:3] == [
        f"commit={head}",
        "state=clean",
        "version=2.0.0",
    ]
    calls = mac.calls()
    assert "python -m pip wheel --no-deps proxy_tools==0.1.0 -w build/wheels" in calls
    assert "briefcase create macOS app --no-input" in calls
    assert "briefcase build macOS app --no-input --no-update" in calls
    assert f"codesign --verify --deep --strict {BUILT_APP}" in calls


def test_build_notes_uncommitted_changes(mac: Mac) -> None:
    (mac.project / "scripts/notes.txt").write_text("not committed", encoding="utf-8")

    result = mac.run("build_app.zsh")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "state=uncommitted changes" in (mac.project / BUILT_FROM).read_text(
        encoding="utf-8"
    )
    assert last_line(result).endswith(
        "uncommitted changes). Install it with: zsh scripts/install_app.zsh"
    )


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_SYSTEM": "Linux"}, "can only be built on a Mac"),
        ({"FAKE_BRIEFCASE": "0.4.7"}, "Briefcase 0.4.8 is needed"),
        ({"FAKE_RUNNING": "yes"}, "Quit it first"),
    ],
    ids=["not a Mac", "other Briefcase", "app running"],
)
def test_build_stops_before_changing_anything(
    mac: Mac, env: dict, message: str
) -> None:
    stale = mac.project / "build/pennytrack/old-file"
    stale.parent.mkdir(parents=True)
    stale.write_text("from an earlier build", encoding="utf-8")

    result = mac.run("build_app.zsh", **env)

    assert result.returncode == 1
    assert message in result.stdout
    assert last_line(result).startswith("STOP: ")
    assert last_line(result).endswith("Nothing was changed.")
    assert stale.exists()
    assert "briefcase create" not in mac.calls()


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"FAKE_BUILT_VERSION": "1.9.9"}, "says version '1.9.9', but the code is"),
        ({"FAKE_SIGNATURE": "Developer ID"}, "not signed ad hoc"),
    ],
    ids=["wrong version", "not ad hoc"],
)
def test_build_fails_when_the_built_app_is_wrong(
    mac: Mac, env: dict, message: str
) -> None:
    result = mac.run("build_app.zsh", **env)

    assert result.returncode == 1
    assert message in result.stdout
    assert last_line(result).startswith("FAILED: ")
    assert not (mac.project / BUILT_FROM).exists()


def test_build_never_writes_to_home_or_applications(mac: Mac) -> None:
    result = mac.run("build_app.zsh")

    assert result.returncode == 0, result.stdout + result.stderr
    assert list(mac.home.iterdir()) == []
    assert mac.applications_list() == []


# --- install_app.zsh --------------------------------------------------------------


def test_install_puts_the_app_in_applications_and_opens_it(mac: Mac) -> None:
    mac.built()

    result = mac.run("install_app.zsh")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        last_line(result) == f"DONE: installed PennyTrack 2.0.0 in {mac.applications}."
    )
    assert mac.applications_list() == ["PennyTrack.app"]
    assert mac.installed_version() == "2.0.0"
    assert "Installed: none" in result.stdout
    assert "Keep in Dock" in result.stdout
    assert f"open {mac.applications}/PennyTrack.app" in mac.calls()
    assert not (mac.project / PREVIOUS).exists()


def test_install_replaces_after_yes_and_keeps_the_old_copy(mac: Mac) -> None:
    fake_app(mac.applications / "PennyTrack.app", "1.9.0")
    mac.built("2.0.0")

    result = mac.run("install_app.zsh", answer="y\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Installed: PennyTrack 1.9.0" in result.stdout
    assert "Replace it?" in result.stdout
    assert last_line(result).endswith(
        "the replaced copy is in build/installed-previous."
    )
    assert mac.applications_list() == ["PennyTrack.app"]
    assert mac.installed_version() == "2.0.0"
    previous = mac.project / PREVIOUS / "Contents/MacOS/PennyTrack"
    assert previous.read_text(encoding="utf-8") == "1.9.0"


def test_install_keeps_only_one_previous_copy(mac: Mac) -> None:
    fake_app(mac.project / PREVIOUS, "1.8.0")
    fake_app(mac.applications / "PennyTrack.app", "1.9.0")
    mac.built("2.0.0")

    result = mac.run("install_app.zsh", answer="yes\n")

    assert result.returncode == 0, result.stdout + result.stderr
    previous = mac.project / PREVIOUS / "Contents/MacOS/PennyTrack"
    assert previous.read_text(encoding="utf-8") == "1.9.0"


@pytest.mark.parametrize("answer", ["n\n", "\n", ""], ids=["no", "Return", "none"])
def test_install_changes_nothing_without_yes(mac: Mac, answer: str) -> None:
    fake_app(mac.applications / "PennyTrack.app", "1.9.0")
    mac.built("2.0.0")

    result = mac.run("install_app.zsh", answer=answer)

    assert result.returncode == 1
    assert last_line(result) == "STOP: You did not answer y. Nothing was changed."
    assert mac.applications_list() == ["PennyTrack.app"]
    assert mac.installed_version() == "1.9.0"
    assert "open " not in mac.calls()


def test_install_warns_about_a_build_with_uncommitted_changes(mac: Mac) -> None:
    mac.built()
    built_from = mac.project / BUILT_FROM
    built_from.write_text(
        built_from.read_text(encoding="utf-8").replace(
            "state=clean", "state=uncommitted changes"
        ),
        encoding="utf-8",
    )

    result = mac.run("install_app.zsh")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "built with uncommitted changes" in result.stdout


def stop_case(mac: Mac, case: str) -> dict:
    """Set up one reason for the install to stop; return extra environment."""
    if case == "running":
        mac.built()
        return {"FAKE_RUNNING": "yes"}
    if case == "not built":
        return {}
    if case == "no record":
        mac.built()
        (mac.project / BUILT_FROM).unlink()
        return {}
    if case == "other commit":
        mac.built(commit="0" * 40)
        return {}
    if case == "bad signature":
        app = mac.built()
        (app / "Contents/BAD_SIGNATURE").touch()
        return {}
    if case == "not mac":
        mac.built()
        return {"FAKE_SYSTEM": "Linux"}
    if case == "bad copy":
        mac.built()
        return {"FAKE_BAD_COPY": "yes"}
    if case == "other app":
        mac.built()
        fake_app(mac.applications / "PennyTrack.app", "5.0", bundle="com.example.x")
        return {}
    if case == "a file":
        mac.built()
        (mac.applications / "PennyTrack.app").write_text("x", encoding="utf-8")
        return {}
    raise AssertionError(case)


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("running", "PennyTrack is running. Quit it first"),
        ("not built", "There is no built app."),
        ("no record", "built-from.txt is missing."),
        ("other commit", "The built app is from 0000000, but the project is at"),
        ("bad signature", "signature does not verify"),
        ("not mac", "can only be installed on a Mac"),
        ("bad copy", "did not pass its checks"),
        ("other app", "is not PennyTrack (io.github.kingsley-htut.pennytrack)"),
        ("a file", "is not an app folder"),
    ],
)
def test_install_stops_and_changes_nothing(mac: Mac, case: str, message: str) -> None:
    extra = stop_case(mac, case)
    before = mac.applications_list()

    result = mac.run("install_app.zsh", answer="y\n", **extra)

    assert result.returncode == 1
    assert message in result.stdout
    assert last_line(result).startswith("STOP: ")
    assert last_line(result).endswith("Nothing was changed.")
    assert mac.applications_list() == before
    assert not (mac.project / PREVIOUS).exists()
    assert "open " not in mac.calls()


def test_install_never_writes_to_home(mac: Mac) -> None:
    fake_app(mac.applications / "PennyTrack.app", "1.9.0")
    mac.built()

    result = mac.run("install_app.zsh", answer="y\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert list(mac.home.iterdir()) == []
