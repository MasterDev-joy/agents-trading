"""Indicateurs : formules exactes calculées à la main (spécification 17.2, 17.7 et 17.9)."""

from decimal import Decimal

import pytest

from agent_trading.common.config import StrategyParams, load_config
from agent_trading.indicators.core import (
    atr_simple,
    highest_high_before,
    lowest_low_including,
    performance,
    sma_close,
    tail_window,
    true_range,
)
from agent_trading.indicators.features import compute_features
from data_helpers import SHIPPED_CONFIG
from indicator_helpers import make_series

PARAMS: StrategyParams = load_config(SHIPPED_CONFIG).settings.strategy


# --- fenêtres : jours consécutifs obligatoires ---------------------------------------------------


def test_tail_window_needs_enough_consecutive_days() -> None:
    series = make_series(range(1, 11))
    assert tail_window(series, 4) == series[-4:]
    assert tail_window(series, 11) is None  # trop courte
    assert tail_window(make_series(range(1, 11), skip=[8]), 4) is None  # trou dans la fenêtre
    assert tail_window(make_series(range(1, 11), skip=[2]), 4) is not None  # trou hors fenêtre


# --- moyenne simple ------------------------------------------------------------------------------


def test_sma_of_the_arithmetic_series_1_to_200() -> None:
    assert sma_close(make_series(range(1, 201)), 200) == Decimal("100.50000000")


def test_sma_includes_the_decision_day() -> None:
    assert sma_close(make_series([1, 1, 5]), 3) == Decimal("2.33333333")  # (1+1+5)/3


@pytest.mark.parametrize(
    ("closes", "expected"),
    [([1, 1, 2], "1.33333333"), ([1, 2, 2], "1.66666667")],
)
def test_sma_is_rounded_to_eight_places(closes: list[int], expected: str) -> None:
    assert sma_close(make_series(closes), 3) == Decimal(expected)


def test_sma_is_unavailable_when_the_window_is_incomplete() -> None:
    assert sma_close(make_series(range(1, 200)), 200) is None  # 199 bougies
    assert sma_close(make_series(range(1, 202), skip=[150]), 200) is None  # un trou dans la fenêtre


# --- niveau d'entrée : plus haut de D-20 à D-1 (D exclue) -----------------------------------------


def test_entry_level_excludes_the_decision_day() -> None:
    series = make_series([1, 1, 1, 1], highs=[10, 11, 12, 99])
    assert highest_high_before(series, 3) == Decimal(12)  # D (99) est exclue


def test_entry_level_uses_highs_not_closes() -> None:
    series = make_series([5, 5, 5, 5], highs=[7, 20, 8, 6])
    assert highest_high_before(series, 3) == Decimal(20)


def test_entry_level_needs_period_plus_one_consecutive_candles() -> None:
    assert highest_high_before(make_series([1, 1, 1]), 3) is None
    gapped = make_series([1] * 25, highs=list(range(25)), skip=[23])  # le jour D-1 manque
    assert highest_high_before(gapped, 20) is None  # la fenêtre D-20..D-1 n'est pas complète


# --- niveau de sortie : plus bas de D-9 à D (D incluse) -------------------------------------------


def test_exit_level_includes_the_decision_day() -> None:
    series = make_series([5, 5, 5, 5], lows=[9, 8, 7, 2])
    assert lowest_low_including(series, 3) == Decimal(2)  # D (2) est incluse


def test_exit_level_ignores_older_lows() -> None:
    series = make_series([5, 5, 5, 5], lows=[1, 8, 7, 6])
    assert lowest_low_including(series, 3) == Decimal(6)


def test_exit_level_is_unavailable_with_a_gap() -> None:
    assert lowest_low_including(make_series([5] * 10, skip=[8]), 3) is None


# --- vraie amplitude et ATR simple ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("high", "low", "previous", "expected"),
    [
        (12, 9, 7, 5),  # |haut - clôture précédente| domine : gap haussier
        (12, 9, 10, 3),  # haut - bas domine
        (12, 9, 14, 5),  # |bas - clôture précédente| domine : gap baissier
    ],
)
def test_true_range(high: int, low: int, previous: int, expected: int) -> None:
    assert true_range(Decimal(high), Decimal(low), Decimal(previous)) == Decimal(expected)


def test_atr_is_the_simple_mean_of_the_last_14_true_ranges() -> None:
    # clôtures à 100 et bas à 100 : la TR du jour vaut exactement (haut - 100)
    ranges = list(range(1, 15))  # TR = 1, 2, ..., 14
    closes = [100] * 15
    highs = [100, *[100 + r for r in ranges]]
    lows = [100] * 15
    atr = atr_simple(make_series(closes, highs=highs, lows=lows), 14)
    assert atr == Decimal("7.50000000")  # moyenne de 1 à 14, pas un lissage de Wilder


def test_atr_with_an_exceptional_true_range() -> None:
    closes = [100] * 15
    calm = make_series(closes, highs=[101] * 15, lows=[99] * 15)
    assert atr_simple(calm, 14) == Decimal("2.00000000")
    highs = [101] * 14 + [111]  # une TR de 12 le jour D
    spike = make_series(closes, highs=highs, lows=[99] * 15)
    assert atr_simple(spike, 14) == Decimal("2.71428571")  # (13 x 2 + 12) / 14


def test_atr_needs_period_plus_one_consecutive_candles() -> None:
    assert atr_simple(make_series([100] * 14), 14) is None
    assert atr_simple(make_series([100] * 20, skip=[15]), 14) is None


# --- performance sur 90 jours ---------------------------------------------------------------------


def test_performance_is_a_simple_return_over_the_lookback() -> None:
    closes = [100, *[120] * 89, 150]  # jour 0 puis jour 90
    assert performance(make_series(closes), 90) == Decimal("0.50000000")
    assert performance(make_series([100, *[90] * 89, 75]), 90) == Decimal("-0.25000000")


def test_performance_needs_the_past_point_but_not_the_days_between() -> None:
    closes = [100, *[120] * 89, 150]
    assert performance(make_series(closes, skip=[45]), 90) == Decimal("0.50000000")
    assert performance(make_series(closes[1:]), 90) is None  # le point D-90 n'existe pas
    assert performance(make_series(closes, skip=[0]), 90) is None


# --- jeu d'indicateurs complet --------------------------------------------------------------------


def test_compute_features_with_the_frozen_parameters() -> None:
    series = make_series(range(1, 301))  # clôtures 1..300, haut = clôture + 1, bas = clôture - 1
    features = compute_features("BTCUSDT", series, PARAMS)
    assert features.day == series[-1].open_time.date()
    assert features.close == Decimal(300)
    assert features.sma == Decimal("200.50000000")  # moyenne de 101 à 300
    assert features.entry_level == Decimal(300)  # plus haut de 280..299 : 299 + 1
    assert features.exit_level == Decimal(290)  # plus bas de 291..300 : 291 - 1 = 290
    assert features.atr == Decimal("2.00000000")  # TR = (c+1) - (c-1) = 2 ; gap de la veille : 2
    assert features.performance == Decimal("0.42857143")  # 300 / 210 - 1
    assert features.missing_for_entry() == []


def test_compute_features_reports_what_is_missing() -> None:
    features = compute_features("BTCUSDT", make_series(range(1, 51)), PARAMS)
    assert features.sma is None
    assert features.missing_for_entry() == ["moyenne"]
    assert features.entry_level is not None and features.atr is not None


def test_compute_features_needs_candles() -> None:
    with pytest.raises(ValueError, match="aucune bougie"):
        compute_features("BTCUSDT", [], PARAMS)


def test_indicators_are_reproducible() -> None:
    series = make_series([100 + (i * 7) % 13 for i in range(300)])
    assert compute_features("BTCUSDT", series, PARAMS) == compute_features(
        "BTCUSDT", series, PARAMS
    )
