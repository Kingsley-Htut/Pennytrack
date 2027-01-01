"""The hosted edition refuses to start with missing or weak settings (FR-47)."""

import pytest
from made_up_google import CLIENT_ID, CLIENT_SECRET, LIST_URL
from made_up_google import HEALTH_KEY as KEY

from pennytrack_hosted.settings import (
    ADDRESS,
    DATABASE_URL,
    DELETED_LIST_URL,
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    HEALTH_KEY,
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
    DELETED_LIST_URL: LIST_URL,
    HEALTH_KEY: KEY,
    GOOGLE_CLIENT_ID: CLIENT_ID,
    GOOGLE_CLIENT_SECRET: CLIENT_SECRET,
}


def test_good_settings_are_read() -> None:
    settings = read_settings({**GOOD, ADDRESS: " PennyTrack.Example ", "OTHER": "x"})
    assert settings.address == "pennytrack.example"
    assert settings.secret_key == GOOD[SECRET_KEY]
    assert settings.database_url == GOOD[DATABASE_URL]
    assert settings.deleted_list_url == LIST_URL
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
    assert "made-up-words" not in text
    assert KEY not in text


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


@pytest.mark.parametrize("host", ["db.example", "DB.example", "db-pooler.example"])
def test_the_list_of_deleted_accounts_needs_a_server_of_its_own(host: str) -> None:
    """Restoring the main database would take the list back in time as well."""
    url = f"postgresql://recorder:made-up-words@{host}/deleted"
    with pytest.raises(SettingsError, match=f"{DELETED_LIST_URL} must not be") as error:
        read_settings({**GOOD, DELETED_LIST_URL: url})
    assert "made-up-words" not in str(error.value)


def test_the_list_is_reached_encrypted() -> None:
    url = f"{LIST_URL}?sslmode=disable"
    with pytest.raises(SettingsError, match=f"{DELETED_LIST_URL} must not turn off"):
        read_settings({**GOOD, DELETED_LIST_URL: url})


def test_a_pool_of_the_same_server_is_noticed_the_other_way_round() -> None:
    main = "postgresql://app:made-up-password@db-pooler.example/pennytrack"
    url = "postgresql://recorder:made-up-words@db.example/deleted"
    with pytest.raises(SettingsError, match="must not be the main database"):
        read_settings({**GOOD, DATABASE_URL: main, DELETED_LIST_URL: url})


def test_the_health_key_is_strong_and_its_own() -> None:
    with pytest.raises(SettingsError, match=f"{HEALTH_KEY} must have at least"):
        read_settings({**GOOD, HEALTH_KEY: "short"})
    with pytest.raises(SettingsError, match=f"{HEALTH_KEY} must not be the same"):
        read_settings({**GOOD, HEALTH_KEY: GOOD[SECRET_KEY]})
