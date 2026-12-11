"""Argent, prix et quantités en décimal exact (spécification 20.4 et 17.7).

Règle : prix et quantités sont des Decimal. Les flottants sont refusés partout, sauf
à la frontière explicite des indicateurs (to_float / indicator_to_decimal), avec un
arrondi à 8 décimales pour garantir un résultat identique d'une machine à l'autre.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation

INDICATOR_QUANTUM = Decimal("0.00000001")


def to_decimal(value: str | int | Decimal) -> Decimal:
    """Convertit en Decimal fini. Les flottants et les booléens sont refusés."""
    if isinstance(value, bool | float):
        raise TypeError("les flottants et les booléens sont refusés : utiliser str, int ou Decimal")
    try:
        result = Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"nombre décimal invalide : {value!r}") from error
    if not result.is_finite():
        raise ValueError(f"nombre décimal non fini : {value!r}")
    return result


def quantize_down(value: Decimal, step: Decimal) -> Decimal:
    """Arrondit une valeur positive vers le bas, au multiple du pas (pas de quantité ou de prix)."""
    if step <= 0:
        raise ValueError("le pas doit être strictement positif")
    if value < 0:
        raise ValueError("la valeur doit être positive ou nulle")
    return (value // step) * step


def to_float(value: Decimal) -> float:
    """Conversion explicite vers un flottant, réservée au calcul des indicateurs."""
    return float(value)


def indicator_to_decimal(value: float) -> Decimal:
    """Repasse un résultat d'indicateur en Decimal, arrondi à 8 décimales (17.7)."""
    if not math.isfinite(value):
        raise ValueError(f"résultat d'indicateur non fini : {value!r}")
    return Decimal(value).quantize(INDICATOR_QUANTUM, rounding=ROUND_HALF_EVEN)


def quantize_indicator(value: Decimal) -> Decimal:
    """Arrondit un indicateur calculé en Decimal à 8 décimales (17.7), de façon déterministe."""
    if not value.is_finite():
        raise ValueError(f"résultat d'indicateur non fini : {value!r}")
    return value.quantize(INDICATOR_QUANTUM, rounding=ROUND_HALF_EVEN)
