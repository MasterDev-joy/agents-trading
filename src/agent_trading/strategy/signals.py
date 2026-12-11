"""Signaux d'entrée de la stratégie 1 (spécification 17.2 et 17.4).

Fonctions pures. Toutes les comparaisons sont strictes : une égalité ne déclenche rien.
La taille de la position n'est pas décidée ici : c'est le rôle du risk engine (18.1).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from agent_trading.common.config import StrategyParams
from agent_trading.indicators.features import FeatureSet


class SignalKind(StrEnum):
    """Type de signal du jour pour un symbole."""

    ENTRY = "entry"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Signal:
    """Signal d'un symbole pour un jour, avec toutes les valeurs vues (journalisable, 17.8)."""

    symbol: str
    day: date
    kind: SignalKind
    reason: str
    features: FeatureSet
    entry_level: Decimal | None = None
    chase_limit: Decimal | None = None
    stop_distance: Decimal | None = None


def evaluate_symbol(features: FeatureSet, params: StrategyParams) -> Signal:
    """Évalue un symbole : fenêtres complètes, filtre de régime, puis cassure (strictes)."""

    def none(reason: str) -> Signal:
        return Signal(features.symbol, features.day, SignalKind.NONE, reason, features)

    missing = features.missing_for_entry()
    if missing:
        return none(f"fenêtre incomplète : {', '.join(missing)} indisponible(s)")
    assert features.sma is not None and features.entry_level is not None  # noqa: S101
    assert features.atr is not None  # noqa: S101
    if not features.close > features.sma:
        return none("filtre de régime inactif : clôture non supérieure à la moyenne")
    if not features.close > features.entry_level:
        return none("pas de cassure : clôture non supérieure au niveau d'entrée")
    return Signal(
        symbol=features.symbol,
        day=features.day,
        kind=SignalKind.ENTRY,
        reason="filtre actif et cassure du niveau d'entrée",
        features=features,
        entry_level=features.entry_level,
        chase_limit=features.entry_level * (1 + params.chase_tolerance),
        stop_distance=params.atr_stop_multiplier * features.atr,
    )


def select_entry(signals: Sequence[Signal], priority: Sequence[str]) -> Signal | None:
    """Choisit l'entrée du jour (une seule position à la fois, 17.4).

    Un seul signal : on le prend. Plusieurs : meilleure performance sur 90 jours ; si l'une
    est indisponible, on prend l'autre ; égalité exacte : ordre de priorité (BTC d'abord).
    """
    entries = [s for s in signals if s.kind is SignalKind.ENTRY]
    if not entries:
        return None
    if len(entries) == 1:
        return entries[0]

    def rank(signal: Signal) -> tuple[bool, Decimal, int]:
        performance = signal.features.performance
        order = priority.index(signal.symbol) if signal.symbol in priority else len(priority)
        return (performance is not None, performance or Decimal(0), -order)

    best = max(entries, key=rank)
    return replace(
        best, reason=f"{best.reason} ; choisi parmi {len(entries)} signaux (performance 90 j)"
    )


def choose_entry(
    signals: Sequence[Signal], *, open_position_symbol: str | None, priority: Sequence[str]
) -> Signal | None:
    """Aucune entrée si une position est déjà ouverte (une seule position à la fois)."""
    if open_position_symbol is not None:
        return None
    return select_entry(signals, priority)


def is_chasing(execution_price: Decimal, signal: Signal) -> bool:
    """Anti-poursuite : prix d'exécution strictement au-dessus de 1,03 x le niveau d'entrée."""
    if signal.chase_limit is None:
        raise ValueError("pas de limite anti-poursuite : le signal n'est pas une entrée")
    return execution_price > signal.chase_limit
