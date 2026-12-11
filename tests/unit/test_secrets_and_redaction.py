"""Secrets jamais affichés, jamais dans le dépôt, masqués dans les logs (spécification 20.5)."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent_trading.common.errors import ConfigError
from agent_trading.common.redaction import (
    MASK,
    clear_registered_secrets,
    redact_mapping,
    redact_text,
    register_secret_value,
)
from agent_trading.common.secrets import Secret, load_secrets_file, secret_from_environment

LONG_VALUE = "abcd1234efgh5678"


@pytest.fixture(autouse=True)
def _clean_registry() -> Iterator[None]:
    clear_registered_secrets()
    yield
    clear_registered_secrets()


def test_secret_never_shows_its_value() -> None:
    secret = Secret(LONG_VALUE)
    assert LONG_VALUE not in repr(secret)
    assert LONG_VALUE not in str(secret)
    assert LONG_VALUE not in f"{secret}"
    assert secret.reveal() == LONG_VALUE


def test_secret_registers_itself_for_masking() -> None:
    Secret(LONG_VALUE)
    assert redact_text(f"clé={LONG_VALUE} fin") == f"clé={MASK} fin"


def test_too_short_secret_is_refused() -> None:
    with pytest.raises(ValueError, match="trop court"):
        Secret("abc")
    with pytest.raises(ValueError, match="trop court"):
        register_secret_value("1234567")


def test_longest_secret_is_masked_first() -> None:
    register_secret_value("abcdefgh")
    register_secret_value("abcdefgh-extended")
    assert redact_text("abcdefgh-extended") == MASK


def test_sensitive_keys_are_masked_whatever_the_value() -> None:
    masked = redact_mapping(
        {
            "symbol": "BTCUSDT",
            "api_key": "anything",
            "Authorization": "Bearer xyz",
            "discord_token": "t",
            "nested": {"client_secret": "s", "price": "10"},
        }
    )
    assert masked["symbol"] == "BTCUSDT"
    assert masked["api_key"] == MASK
    assert masked["Authorization"] == MASK
    assert masked["discord_token"] == MASK
    assert masked["nested"] == {"client_secret": MASK, "price": "10"}


def test_registered_values_are_masked_inside_nested_values() -> None:
    register_secret_value(LONG_VALUE)
    masked = redact_mapping({"detail": [f"a {LONG_VALUE} b", {"x": LONG_VALUE}]})
    assert masked == {"detail": [f"a {MASK} b", {"x": MASK}]}


def test_secret_from_environment() -> None:
    assert secret_from_environment("MY_SECRET", {"MY_SECRET": LONG_VALUE}).reveal() == LONG_VALUE
    with pytest.raises(ConfigError, match="absent"):
        secret_from_environment("MY_SECRET", {})


def _write_secrets(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    return path


def test_load_secrets_file(tmp_path: Path) -> None:
    file = _write_secrets(
        tmp_path / "secrets.env",
        "# commentaire\n\n"
        "BINANCE_API_KEY=fake-key-1234567890\n"
        'DISCORD_BOT_TOKEN="fake-tok-1234567890"\n',
    )
    loaded = load_secrets_file(file, repo_root=tmp_path / "repo")
    assert set(loaded) == {"BINANCE_API_KEY", "DISCORD_BOT_TOKEN"}
    assert loaded["DISCORD_BOT_TOKEN"].reveal() == "fake-tok-1234567890"
    assert "fake-tok-1234567890" not in repr(loaded)


def test_secrets_file_inside_repo_is_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    file = _write_secrets(repo / "secrets.env", "A_KEY=value-1234567890\n")
    with pytest.raises(ConfigError, match="dépôt"):
        load_secrets_file(file, repo_root=repo)


def test_missing_secrets_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="introuvable"):
        load_secrets_file(tmp_path / "absent.env")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("not a pair\n", "invalide"),
        ("lower=value-1234567890\n", "invalide"),
        ("EMPTY=\n", "vide"),
        ("A_KEY=value-1234567890\nA_KEY=other-1234567890\n", "double"),
    ],
)
def test_invalid_secrets_file_content(tmp_path: Path, content: str, message: str) -> None:
    file = _write_secrets(tmp_path / "secrets.env", content)
    with pytest.raises(ConfigError, match=message):
        load_secrets_file(file)


@pytest.mark.skipif(os.name != "posix", reason="permissions POSIX uniquement")
def test_world_readable_secrets_file_is_refused(tmp_path: Path) -> None:
    file = _write_secrets(tmp_path / "secrets.env", "A_KEY=value-1234567890\n")
    file.chmod(0o644)
    with pytest.raises(ConfigError, match="permissions"):
        load_secrets_file(file)
