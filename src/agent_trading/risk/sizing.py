"""Dimensionnement d'une entrée et pré-validation du stop (spécification 17.5 et 18.3).

Quantité = min( risque autorisé / (multiplicateur x ATR) ; plafond de taille / prix ), arrondie
vers le bas au pas de quantité. La quantité fondée sur le risque ne dépend que de la distance
du stop en dollars.

Règle validée : le stop est vérifié AVANT d'envoyer l'entrée. Les frais étant prélevés sur
l'actif reçu, le stop porte sur la quantité NETTE arrondie vers le bas, et sa valeur minimale
se calcule au PRIX DU STOP. Si le stop n'est pas plaçable, pas d'entrée.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_UP, Decimal

from agent_trading.common.config import RiskParams
from agent_trading.common.trading_rules import SymbolInfo, round_price, round_quantity_down

FEE_QUANTUM = Decimal("0.00000001")
ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class SizingResult:
    """Taille proposée et contrôles du stop."""

    ok: bool
    reason: str
    quantity: Decimal = ZERO
    risk_quantity: Decimal = ZERO
    cap_quantity: Decimal = ZERO
    notional: Decimal = ZERO
    stop_reference: Decimal = ZERO
    stop_quantity: Decimal = ZERO
    risk_amount: Decimal = ZERO


def _refused(reason: str, **values: Decimal) -> SizingResult:
    return SizingResult(ok=False, reason=reason, **values)


def size_entry(  # noqa: PLR0911
    *,
    equity: Decimal,
    reference_price: Decimal,
    stop_distance: Decimal,
    info: SymbolInfo,
    risk: RiskParams,
    fee_rate: Decimal,
) -> SizingResult:
    """Calcule la quantité d'une entrée et vérifie qu'elle est exécutable avec son stop."""
    if equity <= 0 or reference_price <= 0 or stop_distance <= 0:
        return _refused("capital, prix ou distance du stop non positifs")
    risk_quantity = risk.risk_per_trade * equity / stop_distance
    cap_quantity = risk.max_position_fraction * equity / reference_price
    quantity = round_quantity_down(info, min(risk_quantity, cap_quantity, info.max_qty))
    values = {"risk_quantity": risk_quantity, "cap_quantity": cap_quantity}
    if quantity <= 0:
        return _refused("quantité nulle après arrondi au pas", **values)
    notional = quantity * reference_price
    if info.apply_min_to_market and notional < info.min_notional:
        return _refused(
            f"valeur {notional} inférieure à la valeur minimale {info.min_notional}",
            quantity=quantity,
            notional=notional,
            **values,
        )
    stop_reference = round_price(info, reference_price - stop_distance, up=False)
    if stop_reference <= 0:
        return _refused(
            "stop non positif : distance supérieure au prix", quantity=quantity, **values
        )
    fee_base = (quantity * fee_rate).quantize(FEE_QUANTUM, rounding=ROUND_UP)
    stop_quantity = round_quantity_down(info, quantity - fee_base)  # quantité nette
    if stop_quantity <= 0:
        return _refused(
            "stop non plaçable : quantité nette sous le minimum", quantity=quantity, **values
        )
    if stop_quantity * stop_reference < info.min_notional:
        return _refused(
            f"stop non plaçable : valeur {stop_quantity * stop_reference} au prix du stop "
            f"inférieure à {info.min_notional}",
            quantity=quantity,
            notional=notional,
            stop_reference=stop_reference,
            stop_quantity=stop_quantity,
            **values,
        )
    return SizingResult(
        ok=True,
        reason="taille valide, stop plaçable",
        quantity=quantity,
        risk_quantity=risk_quantity,
        cap_quantity=cap_quantity,
        notional=notional,
        stop_reference=stop_reference,
        stop_quantity=stop_quantity,
        risk_amount=quantity * stop_distance,
    )
