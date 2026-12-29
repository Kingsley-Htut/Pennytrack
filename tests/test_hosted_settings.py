"""The hosted edition refuses to start with missing or weak settings (FR-47)."""

import pytest

from pennytrack_hosted.settings import (
    ADDRESS,
    DATABASE_URL,
    PORT,
    SECRET_KEY,
    SettingsError,
    read_port,
    read_settings,
)

GOOD = {
    ADDRESS: "pennytrack.example",
    SECRET_KEY: "0123456789abcdefghijklmnopqrstuv",
    DATABASE_URL: "postgresql://app:made-up-password@db.example/pennytrack",
}


def test_good_settings_are_read() -> None:
    settings = read_settings({**GOOD, ADDRESS: " PennyTrack.Example ", "OTHER": "x"})
    assert settings.address == "pennytrack.example"
    assert settings.secret_key == GOOD[SECRET_KEY]
    assert settings.database_url == GOOD[DATABASE_URL]


@pytest.mark.parametrize("name", [ADDRESS, SECRET_KEY, DATABASE_URL])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_a_missing_setting_is_named(name: str, value: str | None) -> None:
    environment = {key: text for key, text in GOOD.items() if key != name}
    if value is not None:
        environment[name] = value
    with pytest.raises(SettingsError, match=f"{name} is missing"):
        read_settings(environment)


def test_every_problem_is_named_at_once() -> None:
    with pytest.raises(SettingsError) as caught:
        read_settings({})
    for name in GOOD:
        assert name in str(caught.value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        (ADDRESS, "https://pennytrack.example"),
        (ADDRESS, "pennytrack.example/path"),
        (ADDRESS, "penny track.example"),
        (ADDRESS, "*"),
        (ADDRESS, ".example"),
        (SECRET_KEY, "0123456789abcdefghijklmnopqrstu"),
        (SECRET_KEY, "a" * 64),
        (DATABASE_URL, "sqlite:///secret-place.db"),
        (DATABASE_URL, "secret-place"),
    ],
)
def test_a_wrong_value_is_refused_and_never_shown(name: str, value: str) -> None:
    with pytest.raises(SettingsError) as caught:
        read_settings({**GOOD, name: value})
    message = str(caught.value)
    assert name in message
    assert value not in message


def test_secrets_stay_out_of_the_settings_text() -> None:
    text = repr(read_settings(GOOD))
    assert "pennytrack.example" in text
    assert GOOD[SECRET_KEY] not in text
    assert "made-up-password" not in text


@pytest.mark.parametrize(
    ("given", "expected"), [(None, 8000), ("", 8000), ("1", 1), (" 65535 ", 65535)]
)
def test_the_host_chooses_the_port(given: str | None, expected: int) -> None:
    assert read_port({} if given is None else {PORT: given}) == expected


@pytest.mark.parametrize("value", ["0", "65536", "-1", "80.5", "http", "\u0661"])
def test_a_wrong_port_is_refused(value: str) -> None:
    with pytest.raises(SettingsError, match="PORT must be a number"):
        read_port({PORT: value})
