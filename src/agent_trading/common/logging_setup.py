"""Logs techniques structurés (spécification 20.6).

Une ligne JSON par événement : horodatage UTC, niveau, composant, environnement,
identifiant de corrélation (run_id) et message. Les secrets sont masqués.
Distinct du journal d'événements métier (SQLite, section 5).
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import sys
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_trading.common.environment import Environment
from agent_trading.common.redaction import redact_mapping, redact_text

LOGGER_NAME = "agent_trading"
LOG_FILE_NAME = "agent-trading.log"

_run_id: ContextVar[str | None] = ContextVar("run_id", default=None)

_STANDARD_ATTRIBUTES = frozenset(
    logging.LogRecord("x", logging.INFO, "x", 0, "x", None, None).__dict__
) | {"message", "asctime", "taskName"}


def set_run_id(run_id: str | None) -> Token[str | None]:
    """Fixe l'identifiant de corrélation du cycle en cours (retourne un jeton de restauration)."""
    return _run_id.set(run_id)


def reset_run_id(token: Token[str | None]) -> None:
    """Restaure l'identifiant de corrélation précédent."""
    _run_id.reset(token)


def alert_level_for(levelno: int) -> str | None:
    """Niveau d'alerte Discord correspondant (spécification 20.6) ; None si pas d'alerte."""
    if levelno >= logging.ERROR:
        return "critique"
    if levelno >= logging.WARNING:
        return "attention"
    return None


class JsonFormatter(logging.Formatter):
    """Formate chaque enregistrement en une ligne JSON, secrets masqués."""

    def __init__(self, environment: Environment) -> None:
        super().__init__()
        self._environment = environment

    def format(self, record: logging.LogRecord) -> str:
        moment = datetime.fromtimestamp(record.created, UTC)
        payload: dict[str, Any] = {
            "ts": moment.isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "component": record.name,
            "env": self._environment.label,
            "run_id": _run_id.get(),
            "message": redact_text(record.getMessage()),
        }
        extras = {
            key: value for key, value in record.__dict__.items() if key not in _STANDARD_ATTRIBUTES
        }
        if extras:
            payload["fields"] = redact_mapping(extras)
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(
    environment: Environment,
    *,
    log_dir: Path | None = None,
    level: int = logging.INFO,
    retention_days: int = 30,
) -> logging.Logger:
    """Configure le logger du projet (idempotent) : console JSON et fichier tournant."""
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(level)
    logger.propagate = False

    formatter = JsonFormatter(environment)
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    logger.addHandler(console)

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        rotating = logging.handlers.TimedRotatingFileHandler(
            log_dir / LOG_FILE_NAME,
            when="midnight",
            backupCount=retention_days,
            utc=True,
            encoding="utf-8",
        )
        rotating.setFormatter(formatter)
        logger.addHandler(rotating)
    return logger
