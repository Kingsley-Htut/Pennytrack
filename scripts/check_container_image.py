"""Check a built image of the hosted edition from the outside (ADR 0038).

It looks inside the image for things that must never be there, then runs it
the way a small free host would: read-only, as an ordinary user, with a tenth
of a processor and 512 MB of memory. It needs Docker, and removes every
container it makes.

Usage:
    python scripts/check_container_image.py IMAGE
"""

import argparse
import contextlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

ADDRESS = "pennytrack.test"
# Where Docker Desktop keeps its command. A Mac's Terminal may not look there.
DOCKER_FOLDERS = (
    Path.home() / ".docker" / "bin",
    Path("/usr/local/bin"),
    Path("/Applications/Docker.app/Contents/Resources/bin"),
)
START_SECONDS = 90
# What a visitor gets. The website has no database and no Google here.
PAGES = {
    "/": 200,
    "/hosted-static/hosted.css": 200,
    "/expenses": 401,
    "/api/expenses": 401,
    "/sign-in/new-account": 400,
    "/nope": 404,
}
STOP_SECONDS = 25
# Everything the project puts into the image is under /app.
ALLOWED_IN_APP = {
    "LICENSE",
    "packages",
    "src",
    "src/pennytrack",
    "src/pennytrack_hosted",
}
# The public list of authorities that proves a website is Google. It looks like a
# key by its name, but holds none.
CERTIFICATES = "app/packages/certifi/cacert.pem"
FORBIDDEN = (
    (re.compile(r"(^|/)\.git(/|$)"), "Git history"),
    (re.compile(r"(^|/)\.env"), "a settings file"),
    (re.compile(r"\.(db|sqlite3?|bak\d*|dump|sql|csv)$"), "data"),
    (re.compile(r"\.(pem|key|p12)$"), "a key"),
    (re.compile(r"^app/src/.*(^|/)tests?(/|$)"), "tests"),
    (re.compile(r"^app/src/pennytrack/desktop(/|$)"), "the Mac app's window"),
    (re.compile(r"^app/packages/(alembic|sqlalchemy)(/|$)"), "the migration tool"),
)


class CheckError(Exception):
    """Raised when the image is not as it should be."""


def find_docker() -> None:
    """Let this program find the docker command where Docker Desktop keeps it."""
    folders = [os.environ.get("PATH", ""), *map(str, DOCKER_FOLDERS)]
    os.environ["PATH"] = os.pathsep.join(filter(None, folders))
    if shutil.which("docker") is None:
        raise CheckError("The docker command was not found. Install Docker Desktop.")


def docker(*arguments: str) -> str:
    """Run a docker command and return what it prints."""
    done = subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise CheckError(f"docker {arguments[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def find_problems(names: Iterable[str]) -> list[str]:
    """Return what is wrong with the file names of an image."""
    problems = []
    for name in names:
        path = name.removeprefix("./").rstrip("/")
        if not path.startswith("app/"):
            continue
        inside = path.removeprefix("app/")
        top = inside.split("/")[0]
        area = "/".join(inside.split("/")[:2]) if top == "src" else top
        if area not in ALLOWED_IN_APP:
            problems.append(f"/{path} should not be in the image")
        for pattern, meaning in FORBIDDEN:
            if pattern.search(path) and path != CERTIFICATES:
                problems.append(f"/{path} looks like {meaning}")
    return problems


@contextlib.contextmanager
def container(*arguments: str) -> Iterator[str]:
    """Make a container with ``docker <arguments>`` and remove it afterwards."""
    name = docker(*arguments)
    try:
        yield name
    finally:
        docker("rm", "--force", "--volumes", name)


def check_description(image: str) -> None:
    """Check the image's own settings."""
    # Naming the kind matters on a Mac, whose own kind is different.
    platform = ("--platform", "linux/amd64")
    about = json.loads(docker("image", "inspect", *platform, image))[0]
    kind = f"{about['Os']}/{about['Architecture']}"
    if kind != "linux/amd64":
        raise CheckError(f"The image is for {kind}, not linux/amd64.")
    user = about["Config"]["User"]
    if user.split(":")[0] in ("", "0", "root"):
        raise CheckError("The image runs as root.")
    for setting in about["Config"]["Env"]:
        name = setting.split("=")[0]
        if name.startswith("PENNYTRACK_") or re.search("SECRET|PASSWORD|TOKEN", name):
            raise CheckError(f"The image holds a value for {name}.")
    print(f"  ok    linux/amd64, user {user}, no secrets in its settings")


def check_files(image: str) -> None:
    """Check the names of all the files in the image."""
    with container("create", "--platform", "linux/amd64", image) as name:
        with subprocess.Popen(
            ["docker", "export", name], stdout=subprocess.PIPE
        ) as export:
            with tarfile.open(fileobj=export.stdout, mode="r|") as files:
                names = [member.name for member in files]
    if not any(name.endswith("pennytrack_hosted/__main__.py") for name in names):
        raise CheckError("The website's code is not in the image.")
    problems = find_problems(names)
    if problems:
        raise CheckError("; ".join(problems[:5]))
    print(f"  ok    {len(names)} files: no secrets, data, tests or Git history")


def check_refusal(image: str) -> None:
    """Check that the website does not start without its settings."""
    done = subprocess.run(
        ["docker", "run", "--rm", "--platform", "linux/amd64", image],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 1 or "PENNYTRACK_SECRET_KEY is missing" not in done.stderr:
        raise CheckError("The website started, or failed oddly, without settings.")
    print("  ok    refuses to start without its settings")


def ask(port: str, path: str) -> int:
    """Return the status of a page, or 0 when nothing answers."""
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", headers={"Host": ADDRESS}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=20) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        return 0


def check_running(image: str) -> None:
    """Start the website with a small host's limits, use it and stop it."""
    began = time.monotonic()
    with container(
        *("run", "--detach", "--platform", "linux/amd64"),
        *("--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL"),
        *("--security-opt", "no-new-privileges", "--cpus", "0.1", "--memory", "512m"),
        *("--publish", "127.0.0.1::8000", "--env", f"PENNYTRACK_ADDRESS={ADDRESS}"),
        *("--env", f"PENNYTRACK_SECRET_KEY={secrets.token_hex(32)}"),
        *("--env", "PENNYTRACK_DATABASE_URL=postgresql://nowhere.test/none"),
        *("--env", "PENNYTRACK_DELETED_LIST_URL=postgresql://elsewhere.test/none"),
        *("--env", f"PENNYTRACK_HEALTH_KEY={secrets.token_hex(32)}"),
        *("--env", "PENNYTRACK_GOOGLE_CLIENT_ID=0-x.apps.googleusercontent.com"),
        *("--env", f"PENNYTRACK_GOOGLE_CLIENT_SECRET={secrets.token_hex(16)}"),
        image,
    ) as name:
        port = docker("port", name, "8000/tcp").splitlines()[0].rsplit(":", 1)[1]
        while ask(port, "/health/live") != 200:
            if time.monotonic() - began > START_SECONDS:
                raise CheckError(f"No answer in {START_SECONDS} seconds.")
            time.sleep(0.25)
        print(f"  ok    ready after {time.monotonic() - began:.1f} seconds")
        for path, expected in PAGES.items():
            status = ask(port, path)
            if status != expected:
                raise CheckError(f"{path} answered {status}, not {expected}.")
        print("  ok    the front page is open, and the pages for members are closed")
        write = "open('/app/src/new.py', 'w')"
        tried = subprocess.run(
            ["docker", "exec", name, "python", "-c", write],
            capture_output=True,
            check=False,
        )
        if tried.returncode == 0:
            raise CheckError("The website can change its own code.")
        print("  ok    cannot change its own code")
        began = time.monotonic()
        docker("stop", "--time", "30", name)
        seconds = time.monotonic() - began
        code = docker("inspect", "--format", "{{.State.ExitCode}}", name)
        if code != "0" or seconds > STOP_SECONDS:
            raise CheckError(f"It stopped with code {code} after {seconds:.0f} s.")
        print(f"  ok    stopped cleanly in {seconds:.1f} seconds")


def main(argv: Sequence[str] | None = None) -> int:
    """Run every check. Return 0 if the image passes them all."""
    parser = argparse.ArgumentParser(description="Check the hosted edition's image.")
    parser.add_argument("image", help="the image's name, such as name:tag")
    image = parser.parse_args(argv).image
    try:
        find_docker()
        for check in (check_description, check_files, check_refusal, check_running):
            check(image)
    except CheckError as error:
        print(f"FAILED: {error}", file=sys.stderr)
        return 1
    print("The image passed every check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
