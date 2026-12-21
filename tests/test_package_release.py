"""The script that makes the release download (ADR 0032).

``scripts/package_release.zsh`` checks a built PennyTrack.app and zips it with
its SHA-256 file. codesign, ditto, lipo, otool and the real app exist only on a
Mac, so here the script runs against a copy of the project in a temporary
folder, with a stand-in app and small stand-ins for the Mac's tools
(``PENNYTRACK_TOOLS``). The real run is on the owner's Mac
(docs/testing.md, the download checklist). The runs need zsh, so they are
skipped where it is not installed.
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/package_release.zsh"
NOTICES = "src/pennytrack/THIRD-PARTY-NOTICES.md"
BUNDLE_IDENTIFIER = "io.github.kingsley-htut.pennytrack"
BUILT_APP = "build/pennytrack/macos/app/PennyTrack.app"
BUILT_FROM = "build/pennytrack/built-from.txt"
VERSION = "3.1.0"

ZSH = shutil.which("zsh")
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def script_text() -> str:
    """Return the script's text."""
    return SCRIPT.read_text(encoding="utf-8")


# --- What the script says ------------------------------------------------------


def test_the_script_says_how_to_run_it() -> None:
    body = script_text()
    assert "zsh scripts/package_release.zsh\n" in body
    assert "zsh scripts/package_release.zsh --test\n" in body


def test_the_script_has_no_exclamation_mark() -> None:
    assert "!" not in script_text()


def test_the_script_never_touches_data_log_preferences_or_the_installed_app() -> None:
    body = script_text()
    for forbidden in (
        "/.pennytrack",
        "Library/",
        "/Applications",
        "defaults ",
        "sudo",
        "codesign -s",
        "codesign --sign",
        "--force",
    ):
        assert forbidden not in body, forbidden


def test_the_script_deletes_only_its_own_temporary_folder() -> None:
    removals = {
        line.strip()
        for line in script_text().splitlines()
        if re.search(r"\brm\b", line) and not line.lstrip().startswith("#")
    }
    assert removals == {"trap 'rm -rf -- \"$work\"' EXIT"}


def test_the_script_uses_apple_s_tools_first() -> None:
    assert "path=(${PENNYTRACK_TOOLS:-/usr/bin} $path)\n" in script_text()


def test_the_script_repeats_no_version() -> None:
    assert not re.search(r"\d+\.\d+\.\d+", script_text())


def test_the_zip_is_made_and_checked_with_ditto() -> None:
    body = script_text()
    assert 'ditto -c -k --keepParent "$built_app"' in body
    assert "ditto -x -k" in body
    assert "codesign --verify --deep --strict" in body
    assert "diff -rq" in body
    assert "shasum -a 256 -c" in body


def test_release_output_is_ignored_by_git() -> None:
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "dist/" in lines
    assert "dist=dist\n" in script_text()


@pytest.mark.skipif(ZSH is None, reason="zsh is not installed")
def test_zsh_can_read_the_script() -> None:
    result = subprocess.run(
        [ZSH, "-n", str(SCRIPT)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


# --- Running the script with stand-ins ----------------------------------------------

# A program file in the stand-in app starts with "MACHO <archs>", for example
# "MACHO arm64 x86_64". "LIB <path>" and "RPATH <path>" lines add a linked
# library or a library search path. The Info.plist is "key=value" lines. The
# stand-in file pads the names with spaces, as macOS's file does when it is
# given several files.
STAND_INS = {
    "uname": """
echo "${FAKE_SYSTEM:-Darwin}"
""",
    "codesign": """
for last in "$@"; do :; done
case "$1" in
  --verify)
    [ -e "$last/Contents/BAD_SIGNATURE" ] && exit 1
    exit 0 ;;
  -dv)
    echo "Signature=${FAKE_SIGNATURE:-adhoc}" >&2 ;;
esac
""",
    "plutil": """
sed -n "s/^$2=//p" "$4"
""",
    "file": """
for f in "$@"; do
  if head -c 5 "$f" | grep -q MACHO; then
    archs=$(head -n 1 "$f" | cut -d' ' -f2-)
    case "$archs" in
      *" "*)
        echo "$f:        Mach-O universal binary with 2 architectures: [$archs]"
        for a in $archs; do
          echo "$f (for architecture $a):	Mach-O 64-bit"
        done ;;
      *) echo "$f:        Mach-O 64-bit dynamically linked shared library $archs" ;;
    esac
  else
    echo "$f:        ASCII text"
  fi
done
""",
    "lipo": """
head -n 1 "$2" | cut -d' ' -f2-
""",
    "otool": """
if [ "$1" = "-L" ]; then
  echo "$2:"
  printf '\\t@rpath/Python (compatibility version 3.12.0)\\n'
  printf '\\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0)\\n'
  awk '/^LIB / {printf "\\t%s\\n", substr($0, 5)}' "$2"
else
  sed -n 's/^RPATH //p' "$2" | while read -r rpath; do
    echo "          cmd LC_RPATH"
    echo "      cmdsize 32"
    echo "         path $rpath (offset 12)"
  done
fi
""",
    "ditto": f"""
exec "{sys.executable}" "$FAKE_DITTO" "$@"
""",
}

# The stand-in ditto: -c -k --keepParent SRC ZIP and -x -k ZIP DEST, with
# Python's zipfile, keeping symbolic links. FAKE_BAD_ZIP leaves a file out.
FAKE_DITTO = """
import os, sys, zipfile
args = sys.argv[1:]
if args[0] == "-c":
    source, target = args[-2], args[-1]
    parent = os.path.dirname(source)
    with zipfile.ZipFile(target, "w") as archive:
        for folder, dirs, files in os.walk(source):
            for name in sorted(dirs + files):
                path = os.path.join(folder, name)
                relative = os.path.relpath(path, parent)
                if os.path.islink(path):
                    info = zipfile.ZipInfo(relative)
                    info.external_attr = 0o120777 << 16
                    archive.writestr(info, os.readlink(path))
                elif os.path.isdir(path):
                    archive.writestr(relative + "/", "")
                elif os.path.isfile(path):
                    if os.environ.get("FAKE_BAD_ZIP") and name == "LEAVE_OUT":
                        continue
                    archive.write(path, relative)
else:
    source, target = args[-2], args[-1]
    with zipfile.ZipFile(source) as archive:
        for info in archive.infolist():
            path = os.path.join(target, info.filename)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if info.filename.endswith("/"):
                os.makedirs(path, exist_ok=True)
            elif (info.external_attr >> 16) & 0o170000 == 0o120000:
                os.symlink(archive.read(info).decode(), path)
            else:
                with open(path, "wb") as out:
                    out.write(archive.read(info))
"""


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


def notice_packages() -> list[tuple[str, str]]:
    """Return (name, version) for each package the notices list."""
    text = (ROOT / NOTICES).read_text(encoding="utf-8")
    return re.findall(r"^### (\S+) (\S+)$", text, re.MULTILINE)


class Mac:
    """A copy of the project with a built stand-in app and stand-in tools."""

    def __init__(self, tmp_path: Path) -> None:
        self.project = tmp_path / "Pennytrack"
        self.home = tmp_path / "home"
        self.tools = tmp_path / "tools"
        for folder in (self.project / "scripts", self.home, self.tools):
            folder.mkdir(parents=True)
        shutil.copy(SCRIPT, self.project / "scripts" / SCRIPT.name)
        for name in ("pyproject.toml", ".gitignore"):
            shutil.copy(ROOT / name, self.project / name)
        package = self.project / "src/pennytrack"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(
            f'__version__ = "{VERSION}"\n', encoding="utf-8"
        )
        shutil.copy(ROOT / NOTICES, self.project / NOTICES)
        venv_bin = self.project / ".venv/bin"
        venv_bin.mkdir(parents=True)
        (venv_bin / "activate").write_text(
            f'export PATH="{venv_bin}:$PATH"\n', encoding="utf-8"
        )
        python = venv_bin / "python"
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        python.chmod(0o755)
        for name, body in STAND_INS.items():
            path = self.tools / name
            path.write_text("#!/bin/sh\n" + body.lstrip(), encoding="utf-8")
            path.chmod(0o755)
        (tmp_path / "fake_ditto.py").write_text(FAKE_DITTO, encoding="utf-8")
        git(self.project, "init", "-q")
        git(self.project, "add", ".")
        git(self.project, "commit", "-q", "-m", "the project")
        self.head = git(self.project, "rev-parse", "HEAD")
        git(self.project, "tag", "-a", f"v{VERSION}", "-m", f"PennyTrack v{VERSION}")
        self.app = self.build()
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.home),
            "PENNYTRACK_TOOLS": str(self.tools),
            "FAKE_DITTO": str(tmp_path / "fake_ditto.py"),
            "LC_ALL": "C",
            **GIT_ENV,
        }

    def build(self) -> Path:
        """Make a stand-in built app and built-from.txt, as build_app.zsh does."""
        app = self.project / BUILT_APP
        contents = app / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Info.plist").write_text(
            f"CFBundleIdentifier={BUNDLE_IDENTIFIER}\n"
            f"CFBundleShortVersionString={VERSION}\n",
            encoding="utf-8",
        )
        (contents / "MacOS/PennyTrack").write_text("MACHO arm64\n")
        python = contents / "Frameworks/Python.framework/Versions/3.12"
        (python / "lib/python3.12").mkdir(parents=True)
        (python / "Python").write_text("MACHO x86_64 arm64\n")
        (python / "lib/python3.12/LICENSE.txt").write_text("PSF\n")
        (contents / "Frameworks/Python.framework/Versions/Current").symlink_to("3.12")
        (contents / "Frameworks/Python.framework/Python").symlink_to(
            "Versions/Current/Python"
        )
        resources = contents / "Resources"
        (resources / "app/pennytrack").mkdir(parents=True)
        shutil.copy(ROOT / NOTICES, resources / "app/pennytrack/THIRD-PARTY-NOTICES.md")
        packages = resources / "app_packages"
        for name, version in notice_packages():
            folder = re.sub(r"[-_.]+", "_", name).lower()
            (packages / f"{folder}-{version}.dist-info").mkdir(parents=True)
        (packages / "markupsafe").mkdir()
        (packages / "markupsafe/_speedups.so").write_text("MACHO arm64\n")
        (resources / "LEAVE_OUT").write_text("a file\n")
        self.built_from(self.head)
        return app

    def built_from(self, commit: str, state: str = "clean") -> None:
        """Write build/pennytrack/built-from.txt."""
        (self.project / BUILT_FROM).write_text(
            f"commit={commit}\nstate={state}\nversion={VERSION}\n"
            "built=2026-12-22 10:00:00 +1100\n",
            encoding="utf-8",
        )

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        """Run the script from the copy of the project."""
        return subprocess.run(
            [ZSH, str(self.project / "scripts" / SCRIPT.name), *args],
            capture_output=True,
            text=True,
            env={**self.env, **env},
            cwd=self.home,
            check=False,
            timeout=120,
        )

    def dist(self) -> list[str]:
        """Return the names in dist/."""
        folder = self.project / "dist"
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


@pytest.fixture
def mac(tmp_path: Path) -> Mac:
    if ZSH is None:
        pytest.skip("zsh is not installed")
    return Mac(tmp_path)


def last_line(result: subprocess.CompletedProcess) -> str:
    """Return the last line the script printed."""
    return result.stdout.strip().splitlines()[-1]


RELEASE_ZIP = f"PennyTrack-{VERSION}-macOS-arm64.zip"


def test_a_release_package_is_the_zip_and_its_checksum(mac: Mac) -> None:
    result = mac.run()

    assert result.returncode == 0, result.stdout + result.stderr
    assert mac.dist() == [RELEASE_ZIP, f"{RELEASE_ZIP}.sha256"]
    zip_path = mac.project / "dist" / RELEASE_ZIP
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    checksum = (mac.project / "dist" / f"{RELEASE_ZIP}.sha256").read_text()
    assert checksum == f"{digest}  {RELEASE_ZIP}\n"
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
    assert "PennyTrack.app/Contents/MacOS/PennyTrack" in names
    assert all(name.startswith("PennyTrack.app/") for name in names)
    assert last_line(result) == (
        f"DONE: dist/{RELEASE_ZIP} ({_size(zip_path)}) and dist/{RELEASE_ZIP}.sha256,"
        f" release package of PennyTrack {VERSION} from {mac.head[:7]}."
    )
    for expected in (
        "check: the current commit carries the tag v3.1.0",
        "check: signature valid (strict), ad hoc",
        "check: main program arm64 only; all 3 program files contain arm64",
        "check: all 2 symbolic links stay inside the app",
        f"check: SHA-256 {digest}",
    ):
        assert expected in result.stdout


def _size(path: Path) -> str:
    """Return the size du -h shows for ``path``."""
    out = subprocess.run(["du", "-h", str(path)], capture_output=True, text=True)
    return out.stdout.split()[0]


def test_a_test_package_needs_no_tag_and_is_named_after_the_commit(mac: Mac) -> None:
    git(mac.project, "tag", "-d", f"v{VERSION}")

    result = mac.run("--test")

    assert result.returncode == 0, result.stdout + result.stderr
    name = f"PennyTrack-{VERSION}-{mac.head[:7]}-test-macOS-arm64.zip"
    assert mac.dist() == [name, f"{name}.sha256"]
    assert "test package" in last_line(result)


def _write(mac: Mac, relative: str, text: str) -> None:
    path = mac.app / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


BREAKERS: dict[str, tuple[Callable[[Mac], object], str]] = {
    "not a Mac": (lambda m: None, "can only be made on a Mac"),
    "uncommitted change": (
        lambda m: (m.project / "notes.txt").write_text("x"),
        "uncommitted changes. Commit them",
    ),
    "no build": (lambda m: shutil.rmtree(m.app), "There is no built app"),
    "build from another commit": (
        lambda m: m.built_from("0" * 40),
        "The built app is from 0000000",
    ),
    "built with uncommitted changes": (
        lambda m: m.built_from(m.head, "uncommitted changes"),
        "built with uncommitted changes",
    ),
    "no tag": (
        lambda m: git(m.project, "tag", "-d", f"v{VERSION}"),
        "There is no annotated tag v3.1.0",
    ),
    "lightweight tag": (
        lambda m: (
            git(m.project, "tag", "-d", f"v{VERSION}"),
            git(m.project, "tag", f"v{VERSION}"),
        ),
        "There is no annotated tag v3.1.0",
    ),
    "bad signature": (
        lambda m: _write(m, "Contents/BAD_SIGNATURE", "x"),
        "signature does not verify",
    ),
    "not ad hoc": (lambda m: None, "not signed ad hoc"),
    "wrong bundle identifier": (
        lambda m: _write(
            m,
            "Contents/Info.plist",
            f"CFBundleIdentifier=other.app\nCFBundleShortVersionString={VERSION}\n",
        ),
        "bundle identifier is not",
    ),
    "wrong version inside": (
        lambda m: _write(
            m,
            "Contents/Info.plist",
            f"CFBundleIdentifier={BUNDLE_IDENTIFIER}\nCFBundleShortVersionString=9.9.9\n",
        ),
        "does not say version 3.1.0",
    ),
    "universal main program": (
        lambda m: _write(m, "Contents/MacOS/PennyTrack", "MACHO x86_64 arm64\n"),
        "not arm64 only",
    ),
    "an Intel-only library": (
        lambda m: _write(m, "Contents/Resources/app_packages/x/y.so", "MACHO x86_64\n"),
        "has no Apple silicon code",
    ),
    "a library from outside": (
        lambda m: _write(
            m,
            "Contents/Resources/app_packages/x/y.so",
            "MACHO arm64\nLIB /opt/anaconda3/lib/libz.dylib (compat)\n",
        ),
        "uses a library outside the app and macOS: /opt/anaconda3/lib/libz.dylib",
    ),
    "a search path outside": (
        lambda m: _write(
            m,
            "Contents/Resources/app_packages/x/y.so",
            "MACHO arm64\nRPATH /usr/local/lib\n",
        ),
        "looks for libraries in /usr/local/lib",
    ),
    "a link outside": (
        lambda m: (m.app / "Contents/Resources/outside").symlink_to("/tmp"),
        "points outside the app",
    ),
    "the builder's home folder": (
        lambda m: _write(m, "Contents/Resources/a.txt", f"{m.home}/Developer/x\n"),
        "contain '",
    ),
    ".venv": (
        lambda m: _write(m, "Contents/Resources/a.txt", "x/.venv/lib\n"),
        "contain '/.venv/'",
    ),
    "Anaconda": (
        lambda m: _write(
            m, "Contents/Resources/a.txt", "#!/opt/anaconda3/bin/python\n"
        ),
        "contain '/opt/anaconda3'",
    ),
    "pip scripts": (
        lambda m: _write(m, "Contents/Resources/app_packages/bin/flask", "x\n"),
        "pip's scripts",
    ),
    "no notices in the app": (
        lambda m: (
            m.app / "Contents/Resources/app/pennytrack/THIRD-PARTY-NOTICES.md"
        ).unlink(),
        "The app has no",
    ),
    "old notices in the app": (
        lambda m: _write(
            m, "Contents/Resources/app/pennytrack/THIRD-PARTY-NOTICES.md", "old\n"
        ),
        "notices in the app differ",
    ),
    "no Python licence": (
        lambda m: (
            m.app
            / "Contents/Frameworks/Python.framework/Versions/3.12/lib/python3.12"
            / "LICENSE.txt"
        ).unlink(),
        "Python's LICENSE.txt is not in the app",
    ),
    "a package without a notice": (
        lambda m: (
            m.app / "Contents/Resources/app_packages/requests-2.0.0.dist-info"
        ).mkdir(),
        "does not list exactly the 21 packages",
    ),
    "a notice without a package": (
        lambda m: shutil.rmtree(
            m.app / "Contents/Resources/app_packages/bottle-0.13.5.dist-info"
        ),
        "does not list exactly the 19 packages",
    ),
}
EXTRA_ENV = {
    "not a Mac": {"FAKE_SYSTEM": "Linux"},
    "not ad hoc": {"FAKE_SIGNATURE": "x"},
}


@pytest.mark.parametrize("case", list(BREAKERS))
def test_the_script_stops_and_makes_nothing(mac: Mac, case: str) -> None:
    breaker, message = BREAKERS[case]
    breaker(mac)

    result = mac.run(**EXTRA_ENV.get(case, {}))

    assert result.returncode == 1, result.stdout + result.stderr
    assert message in result.stdout, result.stdout
    assert last_line(result).startswith("STOP: ")
    assert last_line(result).endswith("Nothing was changed.")
    assert mac.dist() == []


def test_a_zip_that_does_not_unpack_to_the_same_app_is_refused(mac: Mac) -> None:
    result = mac.run(FAKE_BAD_ZIP="yes")

    assert result.returncode == 1
    assert "The unpacked copy differs from the build" in result.stdout
    assert mac.dist() == []


def test_an_unknown_option_is_refused(mac: Mac) -> None:
    result = mac.run("--publish")

    assert result.returncode == 1
    assert "Unknown option '--publish'" in result.stdout
    assert mac.dist() == []


def test_running_again_replaces_both_files_together(mac: Mac) -> None:
    assert mac.run().returncode == 0

    result = mac.run()

    assert result.returncode == 0, result.stdout + result.stderr
    assert mac.dist() == [RELEASE_ZIP, f"{RELEASE_ZIP}.sha256"]
    zip_path = mac.project / "dist" / RELEASE_ZIP
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    checksum = (mac.project / "dist" / f"{RELEASE_ZIP}.sha256").read_text()
    assert checksum == f"{digest}  {RELEASE_ZIP}\n"
