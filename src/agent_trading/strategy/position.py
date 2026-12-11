"""Gestion du stop d'une position ouverte (spécification 17.3).

Un seul mécanisme de sortie : le stop suiveur posé sur Binance, qui vaut
max(stop initial, niveau de sortie), remonté chaque jour et jamais abaissé. Un filet
d'urgence existe si le prix clôture sous le stop alors que la position est encore ouverte.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from agent_trading.common.config import StrategyParams
from agent_trading.common.errors import BusinessError
from agent_trading.indicators.features import FeatureSet


@dataclass(frozen=True, slots=True)
class StopPlan:
    """Premier stop d'une position, calculé après l'exécution de l'entrée."""

    level: Decimal
    immediate_exit: bool
    reason: str


def initial_stop_plan(
    fill_price: Decimal, features: FeatureSet, params: StrategyParams
) -> StopPlan:
    """Stop = max(prix obtenu - multiplicateur x ATR, niveau de sortie du jour de décision).

    Si ce stop n'est pas strictement sous le prix obtenu, Binance le refuserait (il se
    déclencherait aussitôt) : le scénario est invalidé, sortie d'urgence au marché.
    """
    if features.atr is None:
        raise BusinessError("ATR indisponible : stop initial impossible")
    initial = fill_price - params.atr_stop_multiplier * features.atr
    level = initial if features.exit_level is None else max(initial, features.exit_level)
    if level <= 0:
        raise BusinessError("stop initial non positif : distance supérieure au prix")
    if level >= fill_price:
        return StopPlan(level, True, "stop non inférieur au prix obtenu : sortie d'urgence")
    return StopPlan(level, False, "stop valide")


@dataclass(frozen=True, slots=True)
class StopDecision:
    """Décision quotidienne sur le stop d'une position ouverte."""

    symbol: str
    day: date
    previous_stop: Decimal
    new_stop: Decimal
    raised: bool
    emergency_exit: bool
    reason: str


def manage_position(symbol: str, previous_stop: Decimal, features: FeatureSet) -> StopDecision:
    """Remonte le stop (jamais l'abaisse) et détecte le cas d'urgence.

    Niveau de sortie indisponible (donnée manquante) : le stop reste à son ancien niveau.
    Urgence : la clôture est sous le stop actif alors que la position est encore ouverte.
    """
    emergency = features.close < previous_stop
    if features.exit_level is None:
        new_stop, note = previous_stop, "niveau de sortie indisponible : stop inchangé"
    else:
        new_stop = max(previous_stop, features.exit_level)
        note = "stop remonté au niveau de sortie" if new_stop > previous_stop else "stop inchangé"
    if emergency:
        note = "clôture sous le stop actif, position encore ouverte : sortie d'urgence"
    return StopDecision(
        symbol=symbol,
        day=features.day,
        previous_stop=previous_stop,
        new_stop=new_stop,
        raised=new_stop > previous_stop,
        emergency_exit=emergency,
        reason=note,
    )
