"""Horloge injectable et temps UTC explicite (spécification 20.4).

La logique métier ne lit jamais l'horloge système directement : elle reçoit une
horloge. Ce module est le seul endroit autorisé à appeler l'heure du système
(vérifié par tests/architecture/test_layers.py).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol


def ensure_utc(moment: datetime) -> datetime:
    """Retourne le moment en UTC ; refuse tout datetime sans fuseau."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("datetime sans fuseau refusé : le temps doit être en UTC explicite")
    return moment.astimezone(UTC)


def parse_utc_iso(text: str) -> datetime:
    """Lit une date ISO 8601 avec fuseau (« Z » accepté) et la convertit en UTC."""
    return ensure_utc(datetime.fromisoformat(text))


class Clock(Protocol):
    """Source de temps injectée dans la logique métier."""

    def now(self) -> datetime:
        """Moment courant, en UTC avec fuseau."""
        ...


class SystemClock:
    """Horloge réelle (réel, paper, Testnet)."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class ManualClock:
    """Horloge pilotée à la main (tests, backtest, rejeu accéléré)."""

    def __init__(self, start: datetime) -> None:
        self._now = ensure_utc(start)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        """Avance le temps ; refuse de revenir en arrière."""
        if delta < timedelta(0):
            raise ValueError("l'horloge ne peut pas reculer")
        self._now += delta

    def set(self, moment: datetime) -> None:
        """Place l'horloge sur un moment donné ; refuse de revenir en arrière."""
        target = ensure_utc(moment)
        if target < self._now:
            raise ValueError("l'horloge ne peut pas reculer")
        self._now = target


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def from_epoch_ms(milliseconds: int) -> datetime:
    """Convertit des millisecondes epoch en datetime UTC (sans flottant)."""
    return _EPOCH + timedelta(milliseconds=milliseconds)


def to_epoch_ms(moment: datetime) -> int:
    """Convertit un datetime avec fuseau en millisecondes epoch (sans flottant)."""
    delta = ensure_utc(moment) - _EPOCH
    return (delta.days * 86_400 + delta.seconds) * 1000 + delta.microseconds // 1000
