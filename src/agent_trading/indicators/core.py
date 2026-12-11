"""Indicateurs purs de la stratégie 1 (spécification 17.2).

Toutes les fonctions reçoivent des bougies triées par ouverture croissante, la dernière
étant la bougie D de décision. Une fenêtre n'est valide que si ses bougies sont des jours
consécutifs : sinon l'indicateur est « indisponible » (None) et aucune décision n'est
prise (règle « fenêtre incomplète = aucune décision », 16.1).

Les calculs se font en Decimal exact puis sont arrondis à 8 décimales (17.7) : le résultat
est identique d'une machine à l'autre. Aucun réseau, aucun flottant, aucune horloge.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from itertools import pairwise

from agent_trading.common.money import quantize_indicator
from agent_trading.common.types import ONE_DAY, Candle


def tail_window(candles: Sequence[Candle], size: int) -> Sequence[Candle] | None:
    """Les `size` dernières bougies si ce sont des jours consécutifs, sinon None."""
    if size < 1 or len(candles) < size:
        return None
    window = candles[-size:]
    if any(
        current.open_time - previous.open_time != ONE_DAY for previous, current in pairwise(window)
    ):
        return None
    return window


def sma_close(candles: Sequence[Candle], period: int) -> Decimal | None:
    """Moyenne simple des `period` dernières clôtures, D incluse (D-period+1 à D)."""
    window = tail_window(candles, period)
    if window is None:
        return None
    return quantize_indicator(sum((c.close for c in window), Decimal(0)) / period)


def highest_high_before(candles: Sequence[Candle], period: int) -> Decimal | None:
    """Plus haut (High) des `period` bougies D-period à D-1 : D est EXCLUE."""
    window = tail_window(candles, period + 1)
    if window is None:
        return None
    return max(c.high for c in window[:-1])


def lowest_low_including(candles: Sequence[Candle], period: int) -> Decimal | None:
    """Plus bas (Low) des `period` bougies D-period+1 à D : D est INCLUSE (niveau de stop)."""
    window = tail_window(candles, period)
    if window is None:
        return None
    return min(c.low for c in window)


def true_range(high: Decimal, low: Decimal, previous_close: Decimal) -> Decimal:
    """Vraie amplitude : max(High-Low ; |High-ClôturePrécédente| ; |Low-ClôturePrécédente|)."""
    return max(high - low, abs(high - previous_close), abs(low - previous_close))


def atr_simple(candles: Sequence[Candle], period: int) -> Decimal | None:
    """ATR simple : moyenne des `period` dernières TR (D-period+1 à D).

    Il faut `period + 1` bougies consécutives (la TR la plus ancienne a besoin de la
    clôture de la veille). Pas de lissage de Wilder : fenêtre finie, sans mémoire.
    """
    window = tail_window(candles, period + 1)
    if window is None:
        return None
    ranges = [true_range(cur.high, cur.low, prev.close) for prev, cur in pairwise(window)]
    return quantize_indicator(sum(ranges, Decimal(0)) / period)


def performance(candles: Sequence[Candle], lookback: int) -> Decimal | None:
    """Rendement simple Clôture(D) / Clôture(D-lookback) - 1 ; None si D-lookback manque.

    Seuls les deux points comptent : un trou entre les deux n'a pas d'effet (17.2). La bougie
    passée est cherchée par sa date, pas par sa position.
    """
    if lookback < 1 or not candles:
        return None
    last = candles[-1]
    target = last.open_time - ONE_DAY * lookback
    for candle in reversed(candles):
        if candle.open_time == target:
            return quantize_indicator(last.close / candle.close - 1)
        if candle.open_time < target:
            return None
    return None
