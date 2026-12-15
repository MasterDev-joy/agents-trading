"""Transitions d'état du risque (spécification 17.6, 18.4, 18.5 et 18.6).

Fonctions pures : elles reçoivent l'état et retournent le nouvel état avec les événements.
Évaluation à la CLÔTURE QUOTIDIENNE (comme dans le backtest) : les positions ouvertes sont
protégées par leur stop sur Binance, ce qui évite de couper un trade sur une mèche.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal

from agent_trading.common.config import RiskParams
from agent_trading.common.errors import BusinessError
from agent_trading.risk.states import RiskEvent, RiskState, SystemMode, SystemState


class TransitionRefusedError(BusinessError):
    """Transition interdite (reprise sans confirmation, levée avant le délai...)."""


@dataclass(frozen=True, slots=True)
class Transition:
    """Nouvel état du risque et du système, avec les événements produits."""

    risk: RiskState
    system: SystemState
    events: tuple[RiskEvent, ...] = ()


def end_of_day(
    params: RiskParams, risk: RiskState, system: SystemState, equity: Decimal, now: datetime
) -> Transition:
    """Clôture quotidienne : plus haut, plafond cumulatif, disjoncteur.

    - Plafond cumulatif : capital strictement inférieur à 50 % du capital initial -> ARRÊT
      DÉFINITIF.
    - Disjoncteur : drawdown supérieur ou égal à 20 % (se déclenche AU seuil) -> ARRÊT.
    """
    if system.mode is SystemMode.HALTED_FINAL:
        return Transition(risk, system)
    risk = replace(risk, peak=max(risk.peak, equity))
    floor = risk.initial_capital * params.cumulative_floor_fraction
    if equity < floor:
        halted = SystemState(
            SystemMode.HALTED_FINAL, f"plafond cumulatif : capital {equity} < {floor}", now
        )
        event = RiskEvent("plafond_cumulatif", halted.reason or "", "critique")
        return Transition(risk, halted, (event,))
    drawdown = 1 - equity / risk.peak
    if drawdown >= params.circuit_breaker_drawdown and system.mode in (
        SystemMode.ACTIVE,
        SystemMode.PAUSED,
    ):
        reason = f"disjoncteur : drawdown de {drawdown * 100:.2f} %"
        event = RiskEvent("disjoncteur", reason, "critique")
        return Transition(risk, SystemState(SystemMode.HALTED, reason, now), (event,))
    return Transition(risk, system)


def register_closed_trade(
    params: RiskParams, risk: RiskState, pnl_net: Decimal, closed_at: datetime
) -> tuple[RiskState, tuple[RiskEvent, ...]]:
    """Met à jour la série de pertes : perte = résultat net négatif après frais (17.6)."""
    losses = risk.consecutive_losses + 1 if pnl_net < 0 else 0
    risk = replace(risk, consecutive_losses=losses)
    events: list[RiskEvent] = []
    if losses >= params.loss_streak_pause_count:
        until = closed_at + timedelta(days=params.pause_days)
        risk = replace(risk, pause_until=until)
        events.append(
            RiskEvent(
                "pause", f"{losses} pertes consécutives : pause jusqu'au {until}", "attention"
            )
        )
    elif losses == params.loss_streak_pause_count - 1:
        events.append(RiskEvent("serie_de_pertes", f"{losses} pertes consécutives", "attention"))
    return risk, tuple(events)


def expire_pause(risk: RiskState, now: datetime) -> tuple[RiskState, tuple[RiskEvent, ...]]:
    """Fin de pause : le compteur de pertes repart à zéro (décision validée)."""
    if risk.pause_until is None or now < risk.pause_until:
        return risk, ()
    event = RiskEvent("pause_terminee", "fin de pause : compteur de pertes remis à zéro", "info")
    return replace(risk, pause_until=None, consecutive_losses=0), (event,)


def resume(
    risk: RiskState,
    system: SystemState,
    equity: Decimal,
    *,
    reconciliation_clean: bool,
    confirmed: bool,
    now: datetime,
) -> Transition:
    """Reprise manuelle (/reprendre) : réconciliation propre ET confirmation explicite.

    Après un disjoncteur : nouveau point de référence = capital à la reprise, compteur de
    pertes remis à zéro (revue humaine faite). L'arrêt définitif ne se lève pas ainsi.
    """
    if system.mode is SystemMode.HALTED_FINAL:
        raise TransitionRefusedError("arrêt définitif : utiliser la levée du plafond cumulatif")
    if system.mode is SystemMode.ACTIVE:
        raise TransitionRefusedError("le système est déjà actif")
    if system.pending_capital_movement is not None:
        raise TransitionRefusedError("un mouvement de capital externe attend sa confirmation")
    if not reconciliation_clean:
        raise TransitionRefusedError("reprise interdite : la réconciliation n'est pas propre")
    if not confirmed:
        raise TransitionRefusedError("confirmation explicite requise")
    if system.mode is SystemMode.HALTED:
        risk = replace(risk, peak=equity, consecutive_losses=0, pause_until=None)
        note = f"reprise après arrêt : nouveau point de référence {equity}"
    else:
        note = "reprise après pause"
    return Transition(risk, SystemState(), (RiskEvent("reprise", note, "attention"),))


def request_floor_lift(
    risk: RiskState, system: SystemState, reason: str, now: datetime
) -> Transition:
    """Demande de levée du plafond cumulatif : motif écrit obligatoire, délai de réflexion."""
    if system.mode is not SystemMode.HALTED_FINAL:
        raise TransitionRefusedError("aucun arrêt définitif à lever")
    if not reason.strip():
        raise TransitionRefusedError("un motif écrit est obligatoire")
    requested = replace(system, lift_requested_at=now, lift_reason=reason.strip())
    event = RiskEvent("levee_demandee", f"levée du plafond demandée : {reason.strip()}", "critique")
    return Transition(risk, requested, (event,))


def confirm_floor_lift(
    risk: RiskState,
    system: SystemState,
    equity: Decimal,
    *,
    confirmed: bool,
    cooldown_hours: int,
    now: datetime,
) -> Transition:
    """Levée effective après le délai de réflexion (24 h) et confirmation explicite.

    Elle ouvre un nouveau cycle : capital initial et point de référence = capital actuel.
    """
    if system.mode is not SystemMode.HALTED_FINAL or system.lift_requested_at is None:
        raise TransitionRefusedError("aucune demande de levée en cours")
    if now < system.lift_requested_at + timedelta(hours=cooldown_hours):
        raise TransitionRefusedError(f"délai de réflexion de {cooldown_hours} h non écoulé")
    if not confirmed:
        raise TransitionRefusedError("confirmation explicite requise")
    if equity <= 0:
        raise TransitionRefusedError("capital nul : rien à relancer")
    fresh = RiskState(initial_capital=equity, peak=equity)
    event = RiskEvent(
        "plafond_leve", f"plafond levé : nouveau capital initial {equity}", "critique"
    )
    return Transition(fresh, SystemState(), (event,))


def detect_capital_movement(
    risk: RiskState, system: SystemState, amount: Decimal, now: datetime
) -> Transition:
    """Mouvement de capital externe détecté : PAUSE en attente de confirmation (18.5)."""
    if amount == 0 or system.mode is SystemMode.HALTED_FINAL:
        return Transition(risk, system)
    reason = f"mouvement de capital externe de {amount} en attente de confirmation"
    paused = SystemState(SystemMode.PAUSED, reason, now, pending_capital_movement=amount)
    return Transition(risk, paused, (RiskEvent("mouvement_capital", reason, "attention"),))


def confirm_capital_movement(
    risk: RiskState, system: SystemState, *, recognized: bool, now: datetime
) -> Transition:
    """Confirmation humaine : si reconnu, on ajuste les références ; sinon alerte critique."""
    amount = system.pending_capital_movement
    if amount is None:
        raise TransitionRefusedError("aucun mouvement de capital à confirmer")
    if not recognized:
        reason = f"mouvement de capital non reconnu ({amount}) : arrêt"
        halted = SystemState(SystemMode.HALTED, reason, now)
        return Transition(risk, halted, (RiskEvent("mouvement_non_reconnu", reason, "critique"),))
    adjusted = replace(risk, initial_capital=risk.initial_capital + amount, peak=risk.peak + amount)
    if adjusted.initial_capital <= 0:
        raise TransitionRefusedError("le retrait ramènerait le capital initial à zéro ou moins")
    event = RiskEvent(
        "mouvement_confirme", f"mouvement de {amount} confirmé : références ajustées", "info"
    )
    return Transition(adjusted, SystemState(), (event,))
