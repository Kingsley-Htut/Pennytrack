"""Journey: the real "pennytrack serve" saves what a browser sends.

The other journeys use Flask's test client, which calls the app directly.
This one starts the real command in its own process, as in Terminal, and
talks to it over real HTTP with cookies, as a browser does: through
Waitress, its threads and the session cookie that carries the CSRF token
(ADR 0013, ADR 0019, ADR 0020). It also checks that a request sent to another
website's name is refused through the real server (ADR 0021). It stops the
server with SIGINT, as Ctrl+C does, and then reads the database file. macOS
and Linux only.
"""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlencode

import pytest
from helpers import stored

from pennytrack.web.server import HOST

POSIX_ONLY = pytest.mark.skipif(
    not os.name == "posix", reason="sends SIGINT, which needs macOS or Linux"
)
EXPENSE = {
    "date": "2026-12-15",
    "amount": "45.90",
    "category": "Food",
    "description": "Weekly groceries",
}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        return probe.getsockname()[1]


def form_token(page: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', page)
    assert match is not None
    return match.group(1)


@POSIX_ONLY
def test_the_real_server_saves_what_a_browser_sends(tmp_path: Path) -> None:
    port = free_port()
    database = tmp_path / "web.db"
    command = [sys.executable, "-m", "pennytrack", "serve"]
    process = subprocess.Popen(
        [*command, "--db-file", str(database), "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "HOME": str(tmp_path)},
        # Python only turns Ctrl+C into KeyboardInterrupt when SIGINT has not
        # been switched off, which some shells do for background jobs.
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    # Keeps cookies like a browser, and ignores any proxy set on the computer.
    cookies = CookieJar()
    browser = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(cookies),
    )
    address = f"http://{HOST}:{port}"

    def read(path: str) -> str:
        with browser.open(f"{address}{path}", timeout=5) as reply:
            return reply.read().decode("utf-8")

    try:
        ready = False
        deadline = time.monotonic() + 20
        while not ready and time.monotonic() < deadline:
            try:
                ready = json.loads(read("/api/health")) == {"status": "ok"}
            except OSError:
                time.sleep(0.1)

        # A script: ask for the token, then send it with the change.
        token = json.loads(read("/api/csrf-token"))["csrf_token"]
        request = urllib.request.Request(
            f"{address}/api/expenses",
            data=json.dumps(EXPENSE).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-CSRFToken": token},
            method="POST",
        )
        with browser.open(request, timeout=5) as reply:
            added = (reply.status, reply.headers["Location"], json.load(reply))

        # A person: open the form, fill it in, send it, land on the list.
        form = read("/expenses/new")
        fields = {
            "date": "2026-12-16",
            "amount": "4.50",
            "category": "Food",
            "description": "Coffee",
            "csrf_token": form_token(form),
        }
        with browser.open(
            f"{address}/expenses/new", data=urlencode(fields).encode(), timeout=5
        ) as reply:
            landed = (reply.url, reply.read().decode("utf-8"))

        # A change without the token is refused.
        refused = urllib.request.Request(
            f"{address}/api/expenses",
            data=json.dumps(EXPENSE).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as error:
            browser.open(refused, timeout=5)
        refused_status = error.value.code
        error.value.close()

        # A page from another website after DNS rebinding is refused, even
        # though it reaches the right port (ADR 0021).
        rebound = urllib.request.Request(
            f"{address}/api/export", headers={"Host": f"evil.example:{port}"}
        )
        with pytest.raises(urllib.error.HTTPError) as error:
            browser.open(rebound, timeout=5)
        rebound_reply = (error.value.code, json.load(error.value))
        error.value.close()

        exported = read("/api/export")
        process.send_signal(signal.SIGINT)
        out, err = process.communicate(timeout=20)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()

    assert ready
    assert added == (201, "/api/expenses/EXP-0001", {"id": "EXP-0001", **EXPENSE})
    assert landed[0] == f"{address}/expenses"
    assert "Expense EXP-0002 added." in landed[1]
    assert "Weekly groceries" in landed[1]
    assert refused_status == 400
    assert rebound_reply[0] == 400
    assert rebound_reply[1]["error"]["title"] == "Wrong address"
    assert [cookie.name for cookie in cookies] == [f"pennytrack_{port}"]
    assert exported.splitlines()[1:] == [
        "EXP-0001,2026-12-15,45.90,Food,Weekly groceries",
        "EXP-0002,2026-12-16,4.50,Food,Coffee",
    ]
    assert process.returncode == 0
    assert out.splitlines()[-1] == "PennyTrack stopped."
    assert err == ""
    assert stored(database) == [
        ("EXP-0001", "2026-12-15", "45.90", "Food", "Weekly groceries"),
        ("EXP-0002", "2026-12-16", "4.50", "Food", "Coffee"),
    ]
