"""Jeu d'indicateurs d'un jour de décision (entité FeatureSet, spécification 5 et 17.8)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from agent_trading.common.config import StrategyParams
from agent_trading.common.types import Candle
from agent_trading.indicators.core import (
    atr_simple,
    highest_high_before,
    lowest_low_including,
    performance,
    sma_close,
)


@dataclass(frozen=True, slots=True)
class FeatureSet:
    """Indicateurs au jour D. Un indicateur à None est indisponible (fenêtre incomplète)."""

    symbol: str
    day: date
    close: Decimal
    sma: Decimal | None
    entry_level: Decimal | None
    exit_level: Decimal | None
    atr: Decimal | None
    performance: Decimal | None

    def missing_for_entry(self) -> list[str]:
        """Noms des indicateurs indisponibles qui empêchent d'évaluer une entrée."""
        needed = {"moyenne": self.sma, "niveau d'entrée": self.entry_level, "ATR": self.atr}
        return [name for name, value in needed.items() if value is None]


def compute_features(symbol: str, candles: Sequence[Candle], params: StrategyParams) -> FeatureSet:
    """Calcule tous les indicateurs au jour de la dernière bougie fournie (D)."""
    if not candles:
        raise ValueError("aucune bougie : impossible de calculer les indicateurs")
    last = candles[-1]
    return FeatureSet(
        symbol=symbol,
        day=last.open_time.date(),
        close=last.close,
        sma=sma_close(candles, params.sma_period),
        entry_level=highest_high_before(candles, params.breakout_period),
        exit_level=lowest_low_including(candles, params.exit_period),
        atr=atr_simple(candles, params.atr_period),
        performance=performance(candles, params.performance_lookback),
    )
