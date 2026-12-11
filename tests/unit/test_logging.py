"""Logs techniques structurés, corrélés et masqués (spécification 20.6)."""

import json
import logging
import logging.handlers
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agent_trading.common.environment import Environment
from agent_trading.common.logging_setup import (
    LOGGER_NAME,
    alert_level_for,
    configure_logging,
    reset_run_id,
    set_run_id,
)
from agent_trading.common.redaction import MASK, clear_registered_secrets
from agent_trading.common.secrets import Secret


@pytest.fixture(autouse=True)
def _clean_logging() -> Iterator[None]:
    clear_registered_secrets()
    yield
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    clear_registered_secrets()


def _read_lines(log_dir: Path) -> list[dict[str, Any]]:
    for handler in logging.getLogger(LOGGER_NAME).handlers:
        handler.flush()
    text = (log_dir / "agent-trading.log").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_line_is_structured_json(tmp_path: Path) -> None:
    logger = configure_logging(Environment.PAPER, log_dir=tmp_path)
    logger.getChild("risk").warning("entrée refusée", extra={"symbol": "BTCUSDT"})
    (line,) = _read_lines(tmp_path)
    assert line["level"] == "WARNING"
    assert line["component"] == "agent_trading.risk"
    assert line["env"] == "[PAPER]"
    assert line["message"] == "entrée refusée"
    assert line["fields"] == {"symbol": "BTCUSDT"}
    assert line["ts"].endswith("+00:00")
    assert line["run_id"] is None


def test_run_id_is_attached_then_restored(tmp_path: Path) -> None:
    logger = configure_logging(Environment.BACKTEST, log_dir=tmp_path)
    token = set_run_id("2026-12-10-BTCUSDT")
    logger.info("dans le cycle")
    reset_run_id(token)
    logger.info("hors du cycle")
    inside, outside = _read_lines(tmp_path)
    assert inside["run_id"] == "2026-12-10-BTCUSDT"
    assert outside["run_id"] is None


def test_secrets_never_reach_the_log(tmp_path: Path) -> None:
    secret = Secret("abcd1234efgh5678")
    logger = configure_logging(Environment.LIVE, log_dir=tmp_path)
    logger.info("clé %s utilisée", secret.reveal(), extra={"api_key": "x", "note": secret.reveal()})
    try:
        raise RuntimeError(f"échec avec {secret.reveal()}")
    except RuntimeError:
        logger.exception("erreur")
    raw = (tmp_path / "agent-trading.log").read_text(encoding="utf-8")
    assert "abcd1234efgh5678" not in raw
    first, second = _read_lines(tmp_path)
    assert first["message"] == f"clé {MASK} utilisée"
    assert first["fields"] == {"api_key": MASK, "note": MASK}
    assert MASK in second["exception"]
    assert first["env"] == "[RÉEL]"


def test_configuration_is_idempotent(tmp_path: Path) -> None:
    configure_logging(Environment.PAPER, log_dir=tmp_path)
    logger = configure_logging(Environment.PAPER, log_dir=tmp_path)
    assert len(logger.handlers) == 2  # console + fichier, pas de doublons


def test_daily_rotation_with_retention(tmp_path: Path) -> None:
    logger = configure_logging(Environment.PAPER, log_dir=tmp_path, retention_days=14)
    rotating = [
        handler
        for handler in logger.handlers
        if isinstance(handler, logging.handlers.TimedRotatingFileHandler)
    ]
    assert len(rotating) == 1
    assert rotating[0].backupCount == 14
    assert rotating[0].when == "MIDNIGHT"
    assert rotating[0].utc is True


def test_alert_level_mapping() -> None:
    assert alert_level_for(logging.INFO) is None
    assert alert_level_for(logging.WARNING) == "attention"
    assert alert_level_for(logging.ERROR) == "critique"
    assert alert_level_for(logging.CRITICAL) == "critique"
