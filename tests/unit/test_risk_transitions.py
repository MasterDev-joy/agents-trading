"""Transitions du risque : disjoncteur, plafond, pauses, reprise, levée (18.4 à 18.6)."""

from datetime import timedelta
from decimal import Decimal

import pytest

from agent_trading.risk.engine import Verdict
from agent_trading.risk.states import RiskState, SystemMode, SystemState
from agent_trading.risk.transitions import (
    TransitionRefusedError,
    confirm_capital_movement,
    confirm_floor_lift,
    detect_capital_movement,
    end_of_day,
    expire_pause,
    register_closed_trade,
    request_floor_lift,
    resume,
)
from risk_helpers import NOW, RISK, active, fresh_risk, make_context, make_engine, make_signal

D = Decimal


def _day(equity: str, *, risk: RiskState | None = None, system: SystemState | None = None):  # noqa: ANN202, E501
    return end_of_day(RISK, risk or fresh_risk(), system or active(), D(equity), NOW)


# --- clôture quotidienne --------------------------------------------------------------------------


def test_the_peak_follows_the_equity_upwards_only() -> None:
    up = _day("33")
    assert up.risk.peak == D(33) and up.system.mode is SystemMode.ACTIVE and up.events == ()
    down = _day("31", risk=up.risk)
    assert down.risk.peak == D(33)


def test_circuit_breaker_triggers_exactly_at_twenty_percent() -> None:
    at = _day("24", risk=fresh_risk())  # pic 30 -> drawdown 20,00 %
    assert at.system.mode is SystemMode.HALTED
    assert [e.code for e in at.events] == ["disjoncteur"] and at.events[0].alert == "critique"
    assert _day("24.01").system.mode is SystemMode.ACTIVE


def test_circuit_breaker_also_stops_a_paused_system_but_never_repeats() -> None:
    paused = _day("24", system=SystemState(mode=SystemMode.PAUSED))
    assert paused.system.mode is SystemMode.HALTED
    again = _day("23", risk=paused.risk, system=paused.system)
    assert again.events == () and again.system.mode is SystemMode.HALTED


def test_cumulative_floor_gives_a_final_halt_with_priority_over_the_breaker() -> None:
    hit = _day("14.99")  # 50 % de 30 = 15 : strictement en dessous
    assert hit.system.mode is SystemMode.HALTED_FINAL
    assert [e.code for e in hit.events] == ["plafond_cumulatif"]
    assert _day("15").system.mode is SystemMode.HALTED  # exactement 15 : seul le disjoncteur joue


def test_a_final_halt_is_left_untouched_by_the_daily_close() -> None:
    final = SystemState(mode=SystemMode.HALTED_FINAL, reason="x")
    result = _day("40", system=final)
    assert result.system is final and result.events == ()


# --- série de pertes et pause ---------------------------------------------------------------------


def test_pause_only_after_the_third_consecutive_loss() -> None:
    """Cas 17.9 : gain, perte, perte, perte -> pause seulement après la 3e perte consécutive."""
    risk = fresh_risk()
    for pnl, losses, pause in [
        ("1", 0, False),
        ("-1", 1, False),
        ("-1", 2, False),
        ("-1", 3, True),
    ]:
        risk, events = register_closed_trade(RISK, risk, D(pnl), NOW)
        assert risk.consecutive_losses == losses
        assert (risk.pause_until is not None) is pause
        if losses == 2:
            assert [e.code for e in events] == ["serie_de_pertes"]  # alerte d'attention
    assert risk.pause_until == NOW + timedelta(days=7)


def test_a_zero_result_is_not_a_loss_and_resets_the_streak() -> None:
    risk, _ = register_closed_trade(RISK, fresh_risk(), D("-1"), NOW)
    risk, _ = register_closed_trade(RISK, risk, D(0), NOW)
    assert risk.consecutive_losses == 0


def test_a_loss_during_a_pause_extends_it_from_the_last_exit() -> None:
    risk = fresh_risk(consecutive_losses=3, pause_until=NOW + timedelta(days=1))
    later = NOW + timedelta(hours=12)
    risk, _ = register_closed_trade(RISK, risk, D("-1"), later)
    assert risk.consecutive_losses == 4
    assert risk.pause_until == later + timedelta(days=7)


def test_the_streak_restarts_at_zero_when_the_pause_ends() -> None:
    risk = fresh_risk(consecutive_losses=3, pause_until=NOW + timedelta(days=7))
    unchanged, events = expire_pause(risk, NOW + timedelta(days=7) - timedelta(seconds=1))
    assert unchanged == risk and events == ()
    ended, events = expire_pause(risk, NOW + timedelta(days=7))  # fin atteinte
    assert (ended.consecutive_losses, ended.pause_until) == (0, None)
    assert [e.code for e in events] == ["pause_terminee"]
    after_loss, loss_events = register_closed_trade(RISK, ended, D("-1"), NOW + timedelta(days=8))
    assert after_loss.consecutive_losses == 1 and after_loss.pause_until is None
    assert loss_events == ()  # une seule perte après la pause ne relance pas une pause


# --- reprise après arrêt --------------------------------------------------------------------------


def _halted() -> tuple[RiskState, SystemState]:
    result = _day("24", risk=fresh_risk(consecutive_losses=2))
    return result.risk, result.system


def test_resume_after_the_breaker_sets_a_new_reference_and_clears_the_streak() -> None:
    risk, system = _halted()
    result = resume(risk, system, D("24"), reconciliation_clean=True, confirmed=True, now=NOW)
    assert result.system.mode is SystemMode.ACTIVE
    assert (result.risk.peak, result.risk.consecutive_losses) == (D(24), 0)
    assert result.risk.initial_capital == D(30)  # le plafond cumulatif reste lié au capital initial
    assert [e.code for e in result.events] == ["reprise"]
    assert (
        _day("24", risk=result.risk).system.mode is SystemMode.ACTIVE
    )  # pas de re-blocage immédiat


def test_resume_is_refused_without_a_clean_reconciliation_or_confirmation() -> None:
    risk, system = _halted()
    with pytest.raises(TransitionRefusedError, match="réconciliation"):
        resume(risk, system, D(24), reconciliation_clean=False, confirmed=True, now=NOW)
    with pytest.raises(TransitionRefusedError, match="confirmation"):
        resume(risk, system, D(24), reconciliation_clean=True, confirmed=False, now=NOW)


def test_resume_refuses_an_active_system_and_a_final_halt() -> None:
    with pytest.raises(TransitionRefusedError, match="déjà actif"):
        resume(fresh_risk(), active(), D(30), reconciliation_clean=True, confirmed=True, now=NOW)
    final = SystemState(mode=SystemMode.HALTED_FINAL)
    with pytest.raises(TransitionRefusedError, match="arrêt définitif"):
        resume(fresh_risk(), final, D(20), reconciliation_clean=True, confirmed=True, now=NOW)


def test_resuming_a_manual_pause_keeps_the_references() -> None:
    risk = fresh_risk(peak=D(33), consecutive_losses=1)
    paused = SystemState(mode=SystemMode.PAUSED, reason="/pause")
    result = resume(risk, paused, D(31), reconciliation_clean=True, confirmed=True, now=NOW)
    assert result.risk == risk and result.system.mode is SystemMode.ACTIVE


# --- verrou du plafond cumulatif ------------------------------------------------------------------


def _final() -> tuple[RiskState, SystemState]:
    result = _day("14")
    return result.risk, result.system


def test_lifting_the_cumulative_floor_needs_a_written_reason_and_a_24h_cooldown() -> None:
    risk, system = _final()
    with pytest.raises(TransitionRefusedError, match="motif"):
        request_floor_lift(risk, system, "   ", NOW)
    requested = request_floor_lift(risk, system, "capital réapprovisionné, stratégie revue", NOW)
    assert requested.system.lift_reason == "capital réapprovisionné, stratégie revue"
    too_early = NOW + timedelta(hours=23, minutes=59)
    with pytest.raises(TransitionRefusedError, match="délai"):
        confirm_floor_lift(
            risk, requested.system, D(14), confirmed=True, cooldown_hours=24, now=too_early
        )
    with pytest.raises(TransitionRefusedError, match="confirmation"):
        confirm_floor_lift(risk, requested.system, D(14), confirmed=False, cooldown_hours=24,
                           now=NOW + timedelta(hours=24))  # fmt: skip
    lifted = confirm_floor_lift(
        risk,
        requested.system,
        D(14),
        confirmed=True,
        cooldown_hours=24,
        now=NOW + timedelta(hours=24),
    )
    assert lifted.system.mode is SystemMode.ACTIVE
    assert (lifted.risk.initial_capital, lifted.risk.peak) == (D(14), D(14))  # nouveau cycle
    assert [e.code for e in lifted.events] == ["plafond_leve"]


def test_lifting_without_a_final_halt_or_a_request_is_refused() -> None:
    with pytest.raises(TransitionRefusedError, match="aucun arrêt définitif"):
        request_floor_lift(fresh_risk(), active(), "motif", NOW)
    risk, system = _final()
    with pytest.raises(TransitionRefusedError, match="aucune demande"):
        confirm_floor_lift(risk, system, D(14), confirmed=True, cooldown_hours=24, now=NOW)


def test_the_final_halt_blocks_every_entry_until_lifted() -> None:
    risk, system = _final()
    decision = make_engine().evaluate_entry(
        make_signal(), risk, system, make_context(equity=D(14), usdt_free=D(14))
    )
    assert decision.verdict is Verdict.REFUSED
    assert {"R1", "R2"} <= {r.rule for r in decision.rules if not r.passed}


# --- mouvements de capital externes ---------------------------------------------------------------


def test_no_movement_means_no_change() -> None:
    result = detect_capital_movement(fresh_risk(), active(), D(0), NOW)
    assert result.system == active() and result.events == ()


def test_a_detected_movement_pauses_the_system_until_confirmed() -> None:
    risk = fresh_risk()
    paused = detect_capital_movement(risk, active(), D("-10"), NOW)
    assert paused.system.mode is SystemMode.PAUSED
    assert paused.system.pending_capital_movement == D("-10")
    assert paused.events[0].alert == "attention"
    decision = make_engine().evaluate_entry(make_signal(), risk, paused.system, make_context())
    assert decision.verdict is Verdict.REFUSED  # aucune entrée tant que non confirmé
    with pytest.raises(TransitionRefusedError, match="mouvement de capital"):
        resume(risk, paused.system, D(20), reconciliation_clean=True, confirmed=True, now=NOW)


def test_a_recognized_withdrawal_adjusts_the_references_and_avoids_a_false_breaker() -> None:
    risk = fresh_risk()  # capital initial 30, plus haut 30
    paused = detect_capital_movement(risk, active(), D(-10), NOW)
    confirmed = confirm_capital_movement(risk, paused.system, recognized=True, now=NOW)
    assert (confirmed.risk.initial_capital, confirmed.risk.peak) == (D(20), D(20))
    assert (
        confirmed.system.mode is SystemMode.ACTIVE
        and confirmed.system.pending_capital_movement is None
    )
    after = end_of_day(RISK, confirmed.risk, confirmed.system, D(20), NOW)
    assert after.system.mode is SystemMode.ACTIVE  # sans ajustement : faux disjoncteur à 33 %
    unadjusted = end_of_day(RISK, risk, active(), D(20), NOW)
    assert unadjusted.system.mode is SystemMode.HALTED  # le retrait ressemblait à une perte


def test_a_recognized_deposit_raises_the_references() -> None:
    risk = fresh_risk(peak=D(33))
    paused = detect_capital_movement(risk, active(), D(10), NOW)
    confirmed = confirm_capital_movement(risk, paused.system, recognized=True, now=NOW)
    assert (confirmed.risk.initial_capital, confirmed.risk.peak) == (D(40), D(43))


def test_an_unrecognized_movement_halts_the_system_with_a_critical_alert() -> None:
    risk = fresh_risk()
    paused = detect_capital_movement(risk, active(), D(-10), NOW)
    result = confirm_capital_movement(risk, paused.system, recognized=False, now=NOW)
    assert result.system.mode is SystemMode.HALTED
    assert result.events[0].code == "mouvement_non_reconnu" and result.events[0].alert == "critique"
    assert result.risk == risk  # références inchangées


def test_confirming_without_a_pending_movement_is_refused() -> None:
    with pytest.raises(TransitionRefusedError, match="aucun mouvement"):
        confirm_capital_movement(fresh_risk(), active(), recognized=True, now=NOW)


def test_a_withdrawal_that_empties_the_initial_capital_is_refused() -> None:
    risk = fresh_risk()
    paused = detect_capital_movement(risk, active(), D(-30), NOW)
    with pytest.raises(TransitionRefusedError, match="zéro"):
        confirm_capital_movement(risk, paused.system, recognized=True, now=NOW)


def test_a_movement_during_a_final_halt_changes_nothing() -> None:
    final = SystemState(mode=SystemMode.HALTED_FINAL)
    assert detect_capital_movement(fresh_risk(), final, D(5), NOW).system is final
