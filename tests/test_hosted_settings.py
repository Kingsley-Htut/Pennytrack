"""The hosted edition refuses to start with missing or weak settings (FR-47)."""

import pytest
from made_up_google import CLIENT_ID, CLIENT_SECRET

from pennytrack_hosted.settings import (
    ADDRESS,
    DATABASE_URL,
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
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
    GOOGLE_CLIENT_ID: CLIENT_ID,
    GOOGLE_CLIENT_SECRET: CLIENT_SECRET,
}


def test_good_settings_are_read() -> None:
    settings = read_settings({**GOOD, ADDRESS: " PennyTrack.Example ", "OTHER": "x"})
    assert settings.address == "pennytrack.example"
    assert settings.secret_key == GOOD[SECRET_KEY]
    assert settings.database_url == GOOD[DATABASE_URL]
    assert settings.google_client_id == CLIENT_ID
    assert settings.google_client_secret == CLIENT_SECRET


@pytest.mark.parametrize("name", GOOD)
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
        (GOOGLE_CLIENT_ID, "123456789-madeup"),
        (GOOGLE_CLIENT_ID, "123-x.apps.googleusercontent.com.evil.example"),
        (GOOGLE_CLIENT_SECRET, "cut-off"),
        (GOOGLE_CLIENT_SECRET, "two made-up words with spaces"),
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
    assert CLIENT_SECRET not in text


@pytest.mark.parametrize(
    ("given", "expected"), [(None, 8000), ("", 8000), ("1", 1), (" 65535 ", 65535)]
)
def test_the_host_chooses_the_port(given: str | None, expected: int) -> None:
    assert read_port({} if given is None else {PORT: given}) == expected


@pytest.mark.parametrize("value", ["0", "65536", "-1", "80.5", "http", "\u0661"])
def test_a_wrong_port_is_refused(value: str) -> None:
    with pytest.raises(SettingsError, match="PORT must be a number"):
        read_port({PORT: value})


@pytest.mark.parametrize("mode", ["require", "verify-ca", "verify-full"])
def test_an_encrypted_database_is_accepted(mode: str) -> None:
    url = f"{GOOD[DATABASE_URL]}?sslmode={mode}"
    assert read_settings({**GOOD, DATABASE_URL: url}).database_url == url


@pytest.mark.parametrize("mode", ["disable", "allow", "prefer"])
def test_encryption_cannot_be_turned_off_for_a_database_elsewhere(mode: str) -> None:
    for host in ("db.example", "203.0.113.5", "[2001:db8::5]"):
        url = f"postgresql://app:made-up-password@{host}/pennytrack?sslmode={mode}"
        with pytest.raises(SettingsError, match="must not turn off") as caught:
            read_settings({**GOOD, DATABASE_URL: url})
        assert "made-up-password" not in str(caught.value)


def test_an_address_that_cannot_be_read_is_refused() -> None:
    url = "postgresql://app:made-up-password@db.example/x?nonsense=1"
    with pytest.raises(SettingsError, match="cannot be read") as caught:
        read_settings({**GOOD, DATABASE_URL: url})
    assert "made-up-password" not in str(caught.value)
