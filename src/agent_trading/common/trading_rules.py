"""Règles de trading d'une paire : filtres, arrondis, contrôles (spécification 8.4 et 18.7).

Vit dans common pour que le risk engine puisse dimensionner un ordre et pré-valider son stop
sans dépendre du paquet exchange. Les valeurs viennent de la réponse « exchangeInfo » de la
paire : jamais codées en dur. Pour un ordre stop, la valeur minimale se calcule au PRIX DU STOP.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from agent_trading.common.errors import BusinessError


class FilterError(BusinessError):
    """Filtre de la paire violé (pas de quantité, de prix, valeur minimale...)."""

    def __init__(self, filter_name: str, message: str) -> None:
        super().__init__(f"{filter_name} : {message}")
        self.filter_name = filter_name


@dataclass(frozen=True, slots=True)
class SymbolInfo:
    """Filtres et types d'ordres autorisés d'une paire."""

    symbol: str
    base_asset: str
    quote_asset: str
    tick_size: Decimal
    min_price: Decimal
    max_price: Decimal
    step_size: Decimal
    min_qty: Decimal
    max_qty: Decimal
    min_notional: Decimal
    apply_min_to_market: bool
    max_algo_orders: int
    order_types: frozenset[str]


def round_price(info: SymbolInfo, price: Decimal, *, up: bool) -> Decimal:
    """Ramène un prix sur la grille du pas de prix (vers le haut ou vers le bas)."""
    rounding = ROUND_CEILING if up else ROUND_FLOOR
    return (price / info.tick_size).to_integral_value(rounding=rounding) * info.tick_size


def round_quantity_down(info: SymbolInfo, quantity: Decimal) -> Decimal:
    """Arrondit une quantité vers le bas selon la règle Binance : minQty + k x stepSize."""
    if quantity < info.min_qty:
        return Decimal(0)
    steps = ((quantity - info.min_qty) / info.step_size).to_integral_value(rounding=ROUND_FLOOR)
    return info.min_qty + steps * info.step_size


def check_quantity(info: SymbolInfo, quantity: Decimal) -> None:
    """Filtre de quantité : strictement positive, bornes, multiple du pas (à partir de minQty)."""
    if quantity <= 0:
        raise FilterError("LOT_SIZE", "quantité nulle ou négative")
    if quantity < info.min_qty:
        raise FilterError("LOT_SIZE", f"quantité {quantity} inférieure au minimum {info.min_qty}")
    if quantity > info.max_qty:
        raise FilterError("LOT_SIZE", f"quantité {quantity} supérieure au maximum {info.max_qty}")
    if (quantity - info.min_qty) % info.step_size != 0:
        raise FilterError("LOT_SIZE", f"quantité {quantity} non multiple du pas {info.step_size}")


def check_price(info: SymbolInfo, price: Decimal) -> None:
    """Filtre de prix : bornes et multiple du pas de prix."""
    if price < info.min_price or price > info.max_price:
        raise FilterError("PRICE_FILTER", f"prix {price} hors des bornes")
    if (price - info.min_price) % info.tick_size != 0:
        raise FilterError("PRICE_FILTER", f"prix {price} non multiple du pas {info.tick_size}")


def check_notional(info: SymbolInfo, price: Decimal, quantity: Decimal, *, market: bool) -> None:
    """Valeur minimale (prix x quantité). Au marché, selon le réglage applyMinToMarket."""
    if market and not info.apply_min_to_market:
        return
    if price * quantity < info.min_notional:
        raise FilterError(
            "NOTIONAL", f"valeur {price * quantity} inférieure au minimum {info.min_notional}"
        )
