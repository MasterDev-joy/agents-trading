"""Risk engine : règles R1 à R11 seules, en combinaison, et protections (18.1, 18.2, 18.6)."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from agent_trading.risk.engine import AutonomyMode, Verdict, check_protective_order
from agent_trading.risk.states import SystemMode, SystemState
from agent_trading.strategy.signals import SignalKind, evaluate_symbol
from risk_helpers import (
    NOW,
    active,
    fresh_risk,
    make_context,
    make_engine,
    make_features,
    make_signal,
)

D = Decimal


def _decide(*, signal=None, risk=None, system=None, autonomy=AutonomyMode.APPROVAL, **context):  # noqa: ANN001, ANN003, ANN202
    engine = make_engine(autonomy)
    return engine.evaluate_entry(
        signal or make_signal(), risk or fresh_risk(), system or active(), make_context(**context)
    )


def _failed(decision) -> set[str]:  # noqa: ANN001
    return {rule.rule for rule in decision.rules if not rule.passed}


# --- cas nominal et modes d'autonomie -------------------------------------------------------------


def test_nominal_entry_needs_human_approval_and_carries_the_sized_intent() -> None:
    decision = _decide()
    assert decision.verdict is Verdict.HUMAN_APPROVAL_REQUIRED
    assert [r.rule for r in decision.rules] == [f"R{n}" for n in range(1, 12)]
    assert all(rule.passed for rule in decision.rules)
    assert decision.blocking is None
    intent = decision.intent
    assert intent is not None
    assert (intent.symbol, intent.quantity) == ("ETHUSDT", D("0.0060"))
    assert intent.stop_reference == D("1880.00") and intent.stop_quantity == D("0.0059")
    assert intent.risk_amount == D("0.7200") and intent.notional == D("12.0000")


def test_autonomy_mode_decides_how_an_approved_entry_proceeds() -> None:
    assert _decide(autonomy=AutonomyMode.VETO).verdict is Verdict.VETO_WINDOW
    assert _decide(autonomy=AutonomyMode.AUTO).verdict is Verdict.APPROVED_AUTOMATIC
    assert _decide(autonomy=AutonomyMode.APPROVAL).verdict is Verdict.HUMAN_APPROVAL_REQUIRED


# --- R1 à R11, une par une ------------------------------------------------------------------------


@pytest.mark.parametrize("mode", [SystemMode.PAUSED, SystemMode.HALTED, SystemMode.HALTED_FINAL])
def test_r1_only_the_active_mode_allows_entries(mode: SystemMode) -> None:
    decision = _decide(system=SystemState(mode=mode))
    assert decision.verdict is Verdict.REFUSED and decision.blocking.rule == "R1"  # type: ignore[union-attr]


def test_r2_cumulative_floor_is_inclusive_at_fifty_percent() -> None:
    assert "R2" not in _failed(_decide(equity=D(15), usdt_free=D(15)))  # exactement 50 %
    refused = _decide(equity=D("14.99"), usdt_free=D("14.99"))
    assert refused.verdict is Verdict.REFUSED and "R2" in _failed(refused)


def test_r3_the_circuit_breaker_triggers_exactly_at_twenty_percent() -> None:
    risk = fresh_risk(peak=D(30))
    at_threshold = _decide(risk=risk, equity=D(24), usdt_free=D(24))  # drawdown 20,00 %
    assert "R3" in _failed(at_threshold)
    just_below = _decide(risk=risk, equity=D("24.01"), usdt_free=D("24.01"))
    assert "R3" not in _failed(just_below)


def test_r3_uses_the_best_of_the_reference_peak_and_the_current_equity() -> None:
    assert "R3" not in _failed(
        _decide(risk=fresh_risk(peak=D(20)))
    )  # capital au-dessus du plus haut


def test_r4_pause_blocks_until_its_end_inclusive() -> None:
    until = NOW + timedelta(days=2)
    assert "R4" in _failed(_decide(risk=fresh_risk(pause_until=until)))
    assert "R4" not in _failed(_decide(risk=fresh_risk(pause_until=NOW)))  # fin atteinte
    assert "R4" not in _failed(_decide(risk=fresh_risk(pause_until=None)))


def test_r5_single_position_and_no_pending_entry() -> None:
    assert "R5" in _failed(_decide(open_position_symbol="BTCUSDT"))
    assert "R5" in _failed(_decide(pending_entry=True))
    assert "R5" not in _failed(_decide())


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({"dataset_validated": False}, "non validé"),
        ({"candle_final": False}, "non finalisée"),
    ],
)
def test_r6_data_quality(override: dict[str, bool], expected: str) -> None:
    decision = _decide(**override)
    assert "R6" in _failed(decision)
    assert expected in next(r for r in decision.rules if r.rule == "R6").measured


def test_r6_incomplete_window() -> None:
    incomplete = replace(make_signal(), features=make_features(sma=None))
    decision = _decide(signal=incomplete)
    assert "R6" in _failed(decision)
    assert "fenêtre incomplète" in next(r for r in decision.rules if r.rule == "R6").measured


def test_r7_sizing_failure_blocks_and_gives_no_intent() -> None:
    decision = _decide(signal=make_signal(atr=D(300)))  # distance 600 : valeur 3 < 5
    assert "R7" in _failed(decision) and decision.intent is None
    assert "valeur minimale" in next(r for r in decision.rules if r.rule == "R7").measured


def test_r7_refuses_an_entry_whose_stop_could_not_be_placed() -> None:
    decision = _decide(signal=make_signal(atr=D(150)), equity=D(30))  # distance 300
    assert "R7" in _failed(decision)
    assert "stop non plaçable" in next(r for r in decision.rules if r.rule == "R7").measured


def test_r8_is_not_evaluated_while_the_price_is_unknown() -> None:
    rule = next(r for r in _decide().rules if r.rule == "R8")
    assert rule.passed and "non évaluée" in rule.measured


def test_r8_anti_chase_is_strict() -> None:
    limit = make_signal().chase_limit  # 1950 x 1,03
    assert limit == D("2008.50")
    assert "R8" not in _failed(_decide(execution_price=limit))
    assert "R8" in _failed(_decide(execution_price=limit + D("0.01")))


def test_r8_drift_since_the_request_uses_the_absolute_value() -> None:
    request = D(2000)
    signal = make_signal(entry_level=D(1990))  # limite anti-poursuite 2049,70 : hors du chemin
    ok_up = _decide(signal=signal, execution_price=D(2030), request_price=request)  # +1,5 %
    assert "R8" not in _failed(ok_up)
    too_far = _decide(signal=signal, execution_price=D("2030.01"), request_price=request)
    assert "R8" in _failed(too_far)
    # une chute de plus de 1,5 % compte aussi : le prix a trop bougé depuis la demande
    assert "R8" in _failed(_decide(signal=signal, execution_price=D(1968), request_price=request))
    assert "R8" not in _failed(
        _decide(signal=signal, execution_price=D(1970), request_price=request)
    )


def test_r9_enough_usdt_for_the_order_with_slippage() -> None:
    assert "R9" not in _failed(_decide(usdt_free=D("12.006")))  # 12 x 1,0005
    assert "R9" in _failed(_decide(usdt_free=D("12.0059")))


def test_r10_the_configuration_must_be_the_validated_one() -> None:
    decision = _decide(validated_config_fingerprint="0" * 64)
    assert "R10" in _failed(decision) and decision.verdict is Verdict.REFUSED


def test_r11_never_blocks() -> None:
    for autonomy in AutonomyMode:
        assert "R11" not in _failed(_decide(autonomy=autonomy))


# --- combinaisons et propriétés -------------------------------------------------------------------


def test_several_failures_are_all_recorded_and_the_first_one_gives_the_reason() -> None:
    decision = _decide(
        system=SystemState(mode=SystemMode.PAUSED),
        open_position_symbol="BTCUSDT",
        validated_config_fingerprint="0" * 64,
    )
    assert _failed(decision) == {"R1", "R5", "R10"}
    assert decision.blocking.rule == "R1"  # type: ignore[union-attr]
    assert decision.verdict is Verdict.REFUSED


def test_a_none_signal_is_a_programming_error() -> None:
    none_signal = evaluate_symbol(make_features(close=D(1000)), signal_params())
    assert none_signal.kind is SignalKind.NONE
    with pytest.raises(ValueError, match="signaux d'entrée"):
        _decide(signal=none_signal)


def signal_params():  # noqa: ANN201
    from risk_helpers import STRATEGY

    return STRATEGY


def test_the_decision_is_reproducible() -> None:
    assert _decide() == _decide()


def test_all_rules_are_evaluated_even_after_the_first_failure() -> None:
    decision = _decide(system=SystemState(mode=SystemMode.HALTED))
    assert len(decision.rules) == 11 and decision.intent is None


# --- protections : jamais bloquées ----------------------------------------------------------------


@pytest.mark.parametrize("mode", list(SystemMode))
def test_protective_orders_do_not_depend_on_the_system_mode(mode: SystemMode) -> None:
    # la fonction ne lit aucun état : arrêt définitif, pause ou disjoncteur n'y changent rien
    assert SystemState(mode=mode).mode is mode
    assert check_protective_order(D("0.0059"), D("0.0059")).verdict is Verdict.APPROVED_AUTOMATIC


def test_a_protective_order_cannot_exceed_the_held_quantity() -> None:
    assert check_protective_order(D("0.0059"), D("0.0059")).verdict is Verdict.APPROVED_AUTOMATIC
    assert check_protective_order(D("0.0060"), D("0.0059")).verdict is Verdict.REFUSED
    assert check_protective_order(D(0), D("0.0059")).verdict is Verdict.REFUSED
    assert check_protective_order(D("-1"), D("0.0059")).verdict is Verdict.REFUSED
