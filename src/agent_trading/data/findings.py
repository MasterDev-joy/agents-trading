"""Constats de qualité et niveaux de gravité (spécification 16.4)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Severity(StrEnum):
    """Gravité d'un constat. Trois niveaux de rejet selon 16.4, plus information et alertes."""

    INFO = "info"
    ALERT = "alerte"
    CRITICAL = "alerte_critique"
    ROW_REJECTED = "ligne_rejetee"
    FILE_REJECTED = "fichier_rejete"


@dataclass(frozen=True, slots=True)
class Finding:
    """Un constat produit par un contrôle qualité."""

    severity: Severity
    code: str
    message: str
    symbol: str
    batch_id: str | None = None


@dataclass(frozen=True, slots=True)
class RejectedRow:
    """Ligne brute rejetée, conservée avec son motif (jamais corrigée en silence)."""

    line_number: int
    raw: str
    reason: str
