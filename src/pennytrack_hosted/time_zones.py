"""Time zones, so that "today" is the member's own day (FR-51).

The names and the rules come from the pinned ``tzdata`` package, never from the
computer, so the website and the tests always agree. Browsers may send an
older name for a place, such as Asia/Calcutta for Asia/Kolkata. The package
lists those too, and ``find()`` returns today's name for them.
"""

import datetime
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from zoneinfo import ZoneInfo

UTC = "UTC"
# Browsers may use any of these for UTC. The package links them to Etc/UTC or
# Etc/GMT, which are no places and so are not in its list.
_UTC_NAMES = frozenset({"Etc/UTC", "Etc/GMT"})


@dataclass(frozen=True)
class TimeZone:
    """A time zone to choose. ``older_names`` are separated by spaces."""

    name: str
    label: str
    older_names: str


def _read(file_name: str) -> list[str]:
    """Return the lines of one of the package's lists, without comments."""
    text = resources.files("tzdata.zoneinfo").joinpath(file_name).read_text("utf-8")
    return [line for line in text.splitlines() if line and not line.startswith("#")]


def _label(name: str, country: str) -> str:
    """Return words such as "Melbourne (Australia)" for Australia/Melbourne."""
    parts = [part.replace("_", " ") for part in name.split("/")[1:]]
    place = ", ".join(reversed([part for part in parts if part != country]))
    # "Britain (UK)" would put brackets inside brackets.
    country = country.replace(" (", ", ").replace(")", "")
    return f"{place} ({country})" if place else country


@lru_cache(maxsize=1)
def _older_names() -> dict[str, str]:
    """Return today's name for every older one."""
    links = dict(
        (older, newer)
        for kind, newer, older in (
            line.split() for line in _read("tzdata.zi") if line.startswith("L ")
        )
    )
    places = {line.split("\t")[2] for line in _read("zone.tab")}
    found = {}
    for older, newer in links.items():
        # A place of its own stays, even where its clocks match another place.
        if older in places:
            continue
        while newer not in places and newer in links:
            newer = links[newer]
        if newer in places:
            found[older] = newer
        elif newer in _UTC_NAMES and older != UTC:
            found[older] = UTC
    return found | dict.fromkeys(_UTC_NAMES, UTC)


@lru_cache(maxsize=1)
def time_zones() -> tuple[TimeZone, ...]:
    """Return every time zone that can be chosen, sorted by its words."""
    countries = dict(line.split("\t") for line in _read("iso3166.tab"))
    older: dict[str, list[str]] = {}
    for name, newer in _older_names().items():
        older.setdefault(newer, []).append(name)
    labels = {UTC: UTC}
    for line in _read("zone.tab"):
        code, _, name = line.split("\t")[:3]
        labels[name] = _label(name, countries[code])
    return tuple(
        TimeZone(name, label, " ".join(sorted(older.get(name, []))))
        for name, label in sorted(labels.items(), key=lambda item: item[1])
    )


@lru_cache(maxsize=1)
def _names() -> frozenset[str]:
    return frozenset(zone.name for zone in time_zones())


def find(name: str | None) -> str | None:
    """Return today's name of a time zone, or None if there is no such zone."""
    if name is None:
        return None
    name = _older_names().get(name, name)
    return name if name in _names() else None


@lru_cache(maxsize=64)
def _rules(name: str) -> ZoneInfo:
    file = resources.files("tzdata.zoneinfo").joinpath(*name.split("/"))
    with file.open("rb") as opened:
        return ZoneInfo.from_file(opened, key=name)


def time_in(name: str, moment: datetime.datetime) -> datetime.datetime:
    """Return ``moment`` as clocks show it in a zone that ``find()`` returned."""
    return moment.astimezone(_rules(name))


def day_in(name: str, moment: datetime.datetime) -> datetime.date:
    """Return the date at ``moment`` in a time zone that ``find()`` returned."""
    return time_in(name, moment).date()
