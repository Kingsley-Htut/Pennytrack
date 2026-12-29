"""The list of time zones and the day in each of them (FR-51)."""

import datetime
import subprocess
import sys
from importlib import resources
from pathlib import Path

import pytest

from pennytrack_hosted.time_zones import day_in, find, time_zones

ZONES = {zone.name: zone for zone in time_zones()}


def moment(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text)


def test_every_place_can_be_told_apart() -> None:
    labels = [zone.label for zone in time_zones()]
    assert len(labels) > 400
    assert all(labels) and len(set(labels)) == len(labels)
    assert labels == sorted(labels)


@pytest.mark.parametrize(
    ("name", "label"),
    [
        ("Australia/Melbourne", "Melbourne (Australia)"),
        ("Asia/Singapore", "Singapore"),
        ("Asia/Yangon", "Yangon (Myanmar, Burma)"),
        ("Asia/Ho_Chi_Minh", "Ho Chi Minh (Vietnam)"),
        ("America/Argentina/Ushuaia", "Ushuaia (Argentina)"),
        ("America/Indiana/Knox", "Knox, Indiana (United States)"),
        ("UTC", "UTC"),
    ],
)
def test_a_place_is_named_in_words(name: str, label: str) -> None:
    assert ZONES[name].label == label


@pytest.mark.parametrize(
    ("older", "newer"),
    [
        # What Chrome and other browsers really send.
        ("Asia/Calcutta", "Asia/Kolkata"),
        ("Asia/Rangoon", "Asia/Yangon"),
        ("Asia/Saigon", "Asia/Ho_Chi_Minh"),
        ("Asia/Katmandu", "Asia/Kathmandu"),
        ("Europe/Kiev", "Europe/Kyiv"),
        ("America/Buenos_Aires", "America/Argentina/Buenos_Aires"),
        ("America/Godthab", "America/Nuuk"),
        ("US/Eastern", "America/New_York"),
        ("Etc/UTC", "UTC"),
        ("Etc/GMT", "UTC"),
        ("GMT", "UTC"),
    ],
)
def test_an_older_name_means_the_same_place(older: str, newer: str) -> None:
    assert find(older) == find(newer) == newer
    assert older in ZONES[newer].older_names.split()


@pytest.mark.parametrize(
    "name",
    [None, "", " ", "Mars/Base", "../../etc/passwd", "/etc/passwd", "zone.tab", "utc"],
)
def test_anything_else_is_no_time_zone(name: str | None) -> None:
    assert find(name) is None


def test_every_time_zone_has_rules() -> None:
    now = moment("2026-12-29T12:00+00:00")
    for name in ZONES:
        assert abs((day_in(name, now) - now.date()).days) <= 1


@pytest.mark.parametrize(
    ("name", "at", "day"),
    [
        # Midnight in Melbourne is 13:00 UTC in summer and 14:00 in winter.
        ("Australia/Melbourne", "2026-12-31T12:59:59+00:00", "2026-12-31"),
        ("Australia/Melbourne", "2026-12-31T13:00+00:00", "2027-01-01"),
        ("Australia/Melbourne", "2026-06-30T13:59:59+00:00", "2026-06-30"),
        ("Australia/Melbourne", "2026-06-30T14:00+00:00", "2026-07-01"),
        ("Asia/Kolkata", "2026-12-31T18:30+00:00", "2027-01-01"),
        ("America/Los_Angeles", "2027-01-01T07:59+00:00", "2026-12-31"),
        ("Pacific/Kiritimati", "2026-12-31T10:00+00:00", "2027-01-01"),
        ("UTC", "2026-12-31T23:59+00:00", "2026-12-31"),
    ],
)
def test_the_day_is_the_one_on_the_wall_there(name: str, at: str, day: str) -> None:
    assert day_in(name, moment(at)).isoformat() == day


def test_the_computer_s_own_list_is_never_used(tmp_path: Path) -> None:
    """A computer can have an old list, which would give another day."""
    (tmp_path / "Asia").mkdir()
    utc = resources.files("tzdata.zoneinfo").joinpath("UTC").read_bytes()
    (tmp_path / "Asia" / "Kolkata").write_bytes(utc)
    code = (
        f"import zoneinfo; zoneinfo.reset_tzpath(to=[{str(tmp_path)!r}]);"
        "import datetime as d; from pennytrack_hosted.time_zones import day_in, find;"
        "night = d.datetime(2026, 12, 31, 19, tzinfo=d.UTC);"
        "assert night.astimezone(zoneinfo.ZoneInfo('Asia/Kolkata')).day == 31;"
        "print(day_in(find('Asia/Calcutta'), night))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == "2027-01-01"
