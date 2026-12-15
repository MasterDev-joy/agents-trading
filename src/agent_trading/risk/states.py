"""États du système et du risque (spécification 5 et 18.4).

Objets immuables : chaque transition retourne de nouveaux objets (voir transitions.py).
Un mode d'arrêt n'est jamais levé sans décision humaine explicite.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class SystemMode(StrEnum):
    """Mode du système : ce que les entrées ont le droit de faire."""

    ACTIVE = "ACTIF"
    PAUSED = "PAUSE"  # plus aucune nouvelle entrée ; les positions restent gérées
    HALTED = "ARRET"  # disjoncteur ou arrêt manuel ; reprise après revue humaine
    HALTED_FINAL = "ARRET_DEFINITIF"  # plafond cumulatif ; levée par décision motivée + délai


@dataclass(frozen=True, slots=True)
class SystemState:
    """État du système (entité SystemState, spécification 5)."""

    mode: SystemMode = SystemMode.ACTIVE
    reason: str | None = None
    since: datetime | None = None
    lift_requested_at: datetime | None = None  # demande de levée du plafond (délai de 24 h)
    lift_reason: str | None = None
    pending_capital_movement: Decimal | None = None  # mouvement externe à confirmer


@dataclass(frozen=True, slots=True)
class RiskState:
    """État du risque (entité RiskState, spécification 5 et 18.4)."""

    initial_capital: Decimal  # base du plafond cumulatif, ajustée des apports et retraits
    peak: Decimal  # plus haut du capital depuis le point de référence
    consecutive_losses: int = 0
    pause_until: datetime | None = None

    @classmethod
    def start(cls, initial_capital: Decimal) -> RiskState:
        return cls(initial_capital=initial_capital, peak=initial_capital)


@dataclass(frozen=True, slots=True)
class RiskEvent:
    """Événement de risque à journaliser ; `alert` suit les niveaux d'alerte (20.6)."""

    code: str
    message: str
    alert: str  # "info", "attention" ou "critique"
