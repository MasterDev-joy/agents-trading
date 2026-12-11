"""Stratégie : signaux d'entrée, choix du symbole, stop suiveur (spécification 17.2 à 17.4)."""

import random
from datetime import date
from decimal import Decimal

import pytest

from agent_trading.common.config import StrategyParams, load_config
from agent_trading.common.errors import BusinessError
from agent_trading.indicators.features import FeatureSet
from agent_trading.strategy.position import initial_stop_plan, manage_position
from agent_trading.strategy.signals import (
    Signal,
    SignalKind,
    choose_entry,
    evaluate_symbol,
    is_chasing,
    select_entry,
)
from data_helpers import SHIPPED_CONFIG

PARAMS: StrategyParams = load_config(SHIPPED_CONFIG).settings.strategy
PRIORITY = ("BTCUSDT", "ETHUSDT")
DAY = date(2026, 1, 10)


def _features(symbol: str = "BTCUSDT", **overrides: Decimal | None) -> FeatureSet:
    values: dict[str, Decimal | None] = {
        "close": Decimal(110),
        "sma": Decimal(100),
        "entry_level": Decimal(105),
        "exit_level": Decimal(95),
        "atr": Decimal(3),
        "performance": Decimal("0.10"),
    }
    values.update(overrides)
    return FeatureSet(symbol=symbol, day=DAY, **values)  # type: ignore[arg-type]


# --- évaluation d'un symbole ---------------------------------------------------------------------


def test_entry_when_filter_is_active_and_breakout_occurs() -> None:
    signal = evaluate_symbol(_features(), PARAMS)
    assert signal.kind is SignalKind.ENTRY
    assert signal.entry_level == Decimal(105)
    assert signal.chase_limit == Decimal("108.15")  # 105 x 1,03
    assert signal.stop_distance == Decimal(6)  # 2 x ATR
    assert signal.features.close == Decimal(110)


def test_close_equal_to_the_entry_level_gives_no_signal() -> None:
    signal = evaluate_symbol(_features(close=Decimal(105)), PARAMS)
    assert signal.kind is SignalKind.NONE
    assert "pas de cassure" in signal.reason


def test_close_equal_to_or_just_below_the_average_disables_the_filter() -> None:
    for close in (Decimal(100), Decimal("99.99999999")):
        signal = evaluate_symbol(_features(close=close, entry_level=Decimal(90)), PARAMS)
        assert signal.kind is SignalKind.NONE
        assert "filtre de régime inactif" in signal.reason


@pytest.mark.parametrize("missing", ["sma", "entry_level", "atr"])
def test_an_incomplete_window_means_no_decision(missing: str) -> None:
    signal = evaluate_symbol(_features(**{missing: None}), PARAMS)
    assert signal.kind is SignalKind.NONE
    assert "fenêtre incomplète" in signal.reason


def test_exit_level_or_performance_unavailable_does_not_block_an_entry() -> None:
    signal = evaluate_symbol(_features(exit_level=None, performance=None), PARAMS)
    assert signal.kind is SignalKind.ENTRY


# --- choix du symbole (une seule position) --------------------------------------------------------


def _entry(symbol: str, performance: str | None) -> Signal:
    perf = None if performance is None else Decimal(performance)
    return evaluate_symbol(_features(symbol, performance=perf), PARAMS)


def _none(symbol: str) -> Signal:
    return evaluate_symbol(_features(symbol, close=Decimal(90)), PARAMS)


def test_single_signal_is_taken_and_no_signal_gives_nothing() -> None:
    assert select_entry([_entry("ETHUSDT", "0.1"), _none("BTCUSDT")], PRIORITY).symbol == "ETHUSDT"  # type: ignore[union-attr]
    assert select_entry([_none("BTCUSDT"), _none("ETHUSDT")], PRIORITY) is None


def test_best_ninety_day_performance_wins() -> None:
    chosen = select_entry([_entry("BTCUSDT", "0.10"), _entry("ETHUSDT", "0.20")], PRIORITY)
    assert chosen is not None and chosen.symbol == "ETHUSDT"
    assert "performance 90 j" in chosen.reason


def test_exact_tie_goes_to_btc_whatever_the_input_order() -> None:
    for order in (("BTCUSDT", "ETHUSDT"), ("ETHUSDT", "BTCUSDT")):
        chosen = select_entry([_entry(s, "0.15") for s in order], PRIORITY)
        assert chosen is not None and chosen.symbol == "BTCUSDT"


def test_the_available_performance_beats_the_unavailable_one() -> None:
    chosen = select_entry([_entry("BTCUSDT", None), _entry("ETHUSDT", "-0.05")], PRIORITY)
    assert chosen is not None and chosen.symbol == "ETHUSDT"


def test_both_performances_unavailable_falls_back_on_priority() -> None:
    chosen = select_entry([_entry("ETHUSDT", None), _entry("BTCUSDT", None)], PRIORITY)
    assert chosen is not None and chosen.symbol == "BTCUSDT"


def test_no_entry_while_a_position_is_open() -> None:
    signals = [_entry("ETHUSDT", "0.2")]
    assert choose_entry(signals, open_position_symbol="BTCUSDT", priority=PRIORITY) is None
    assert choose_entry(signals, open_position_symbol=None, priority=PRIORITY) is not None


# --- anti-poursuite -------------------------------------------------------------------------------


def test_chase_limit_is_strict_and_based_on_the_breakout_level() -> None:
    signal = _entry("BTCUSDT", "0.1")  # niveau 105, limite 108,15
    assert not is_chasing(Decimal("108.15"), signal)
    assert is_chasing(Decimal("108.16"), signal)
    assert is_chasing(Decimal("108.675"), signal)  # 3,5 % au-dessus du niveau : abandon


def test_chase_check_needs_an_entry_signal() -> None:
    with pytest.raises(ValueError, match="pas une entrée"):
        is_chasing(Decimal(1), _none("BTCUSDT"))


# --- premier stop ---------------------------------------------------------------------------------


def test_initial_stop_uses_the_larger_of_the_atr_stop_and_the_exit_level() -> None:
    low_exit = initial_stop_plan(Decimal(100), _features(exit_level=Decimal(90)), PARAMS)
    assert (low_exit.level, low_exit.immediate_exit) == (Decimal(94), False)  # 100 - 2 x 3
    high_exit = initial_stop_plan(Decimal(100), _features(exit_level=Decimal(96)), PARAMS)
    assert high_exit.level == Decimal(96)
    no_exit = initial_stop_plan(Decimal(100), _features(exit_level=None), PARAMS)
    assert no_exit.level == Decimal(94)


def test_a_larger_atr_moves_the_stop_further_away() -> None:
    calm = initial_stop_plan(Decimal(100), _features(atr=Decimal(2), exit_level=None), PARAMS)
    wild = initial_stop_plan(Decimal(100), _features(atr=Decimal(8), exit_level=None), PARAMS)
    assert wild.level < calm.level


def test_stop_not_below_the_fill_price_triggers_an_emergency_exit() -> None:
    gap = initial_stop_plan(Decimal(95), _features(exit_level=Decimal(96)), PARAMS)
    assert gap.immediate_exit and "urgence" in gap.reason
    equal = initial_stop_plan(Decimal(96), _features(exit_level=Decimal(96)), PARAMS)
    assert equal.immediate_exit  # un stop égal au prix se déclencherait aussitôt


def test_initial_stop_refuses_missing_atr_and_non_positive_levels() -> None:
    with pytest.raises(BusinessError, match="ATR indisponible"):
        initial_stop_plan(Decimal(100), _features(atr=None), PARAMS)
    with pytest.raises(BusinessError, match="non positif"):
        initial_stop_plan(Decimal(100), _features(atr=Decimal(60), exit_level=None), PARAMS)


# --- stop suiveur ---------------------------------------------------------------------------------


def test_stop_is_raised_to_the_exit_level() -> None:
    decision = manage_position("BTCUSDT", Decimal(90), _features(exit_level=Decimal(95)))
    assert decision.new_stop == Decimal(95) and decision.raised
    assert not decision.emergency_exit


def test_stop_is_never_lowered() -> None:
    decision = manage_position("BTCUSDT", Decimal(90), _features(exit_level=Decimal(85)))
    assert decision.new_stop == Decimal(90) and not decision.raised


def test_missing_exit_level_keeps_the_previous_stop() -> None:
    decision = manage_position("BTCUSDT", Decimal(90), _features(exit_level=None))
    assert decision.new_stop == Decimal(90)
    assert "inchangé" in decision.reason


def test_emergency_exit_when_the_close_is_below_the_active_stop() -> None:
    below = manage_position("BTCUSDT", Decimal(90), _features(close=Decimal("89.99")))
    assert below.emergency_exit and "urgence" in below.reason
    equal = manage_position("BTCUSDT", Decimal(90), _features(close=Decimal(90)))
    assert not equal.emergency_exit  # strict


def test_the_stop_is_monotonic_over_any_sequence_of_exit_levels() -> None:
    rng = random.Random(7)
    stop = Decimal(50)
    for _ in range(500):
        level = None if rng.random() < 0.1 else Decimal(rng.randint(1, 200))
        decision = manage_position("BTCUSDT", stop, _features(exit_level=level))
        assert decision.new_stop >= stop
        stop = decision.new_stop
