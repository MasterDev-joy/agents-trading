"""Environnement d'exécution et garde du réel (spécification 20.5 et 9.1).

Aucune valeur par défaut : si l'environnement n'est pas déclaré, le programme refuse
de démarrer. Le mode LIVE (réel) exige en plus une confirmation explicite.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from agent_trading.common.errors import EnvironmentGuardError

ENV_VAR = "AGENT_TRADING_ENV"
CONFIRM_LIVE_VAR = "AGENT_TRADING_CONFIRM_LIVE"
CONFIRM_LIVE_VALUE = "I-CONFIRM-LIVE-TRADING"


class Environment(StrEnum):
    """Environnements possibles ; chacun a une étiquette affichée dans tous les messages."""

    BACKTEST = "BACKTEST"
    TESTNET = "TESTNET"
    PAPER = "PAPER"
    LIVE = "LIVE"

    @property
    def label(self) -> str:
        """Étiquette de message : [BACKTEST], [TESTNET], [PAPER] ou [RÉEL]."""
        return "[RÉEL]" if self is Environment.LIVE else f"[{self.value}]"


def resolve_environment(environ: Mapping[str, str]) -> Environment:
    """Lit l'environnement déclaré, sans valeur par défaut, et applique la garde du réel."""
    raw = environ.get(ENV_VAR, "").strip()
    if not raw:
        raise EnvironmentGuardError(
            f"environnement non déclaré : définir {ENV_VAR} "
            f"({', '.join(member.value for member in Environment)})"
        )
    try:
        environment = Environment(raw.upper())
    except ValueError as error:
        raise EnvironmentGuardError(f"environnement inconnu : {raw!r}") from error
    if environment is Environment.LIVE and environ.get(CONFIRM_LIVE_VAR) != CONFIRM_LIVE_VALUE:
        raise EnvironmentGuardError(
            f"le mode LIVE exige {CONFIRM_LIVE_VAR}={CONFIRM_LIVE_VALUE} : démarrage refusé"
        )
    return environment
