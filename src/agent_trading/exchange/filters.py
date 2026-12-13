"""Filtres d'une paire et lecture du format réel de Binance (spécification 8.4 et 18.7).

Les valeurs viennent de la réponse « exchangeInfo » de la paire : jamais codées en dur.
Pour un ordre stop, la valeur minimale se calcule au PRIX DU STOP (découverte P0).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Any

from agent_trading.common.errors import ConfigError
from agent_trading.common.money import to_decimal
from agent_trading.exchange.errors import FilterError

DEFAULT_MAX_ALGO_ORDERS = 5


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


def _filters(symbol_payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {f["filterType"]: f for f in symbol_payload.get("filters", [])}


def _required(filters: Mapping[str, Mapping[str, Any]], name: str) -> Mapping[str, Any]:
    if name not in filters:
        raise ConfigError(f"filtre {name} absent de la réponse exchangeInfo")
    return filters[name]


def symbol_info_from_exchange_info(payload: Mapping[str, Any], symbol: str) -> SymbolInfo:
    """Construit les filtres d'une paire depuis une réponse « exchangeInfo » de Binance."""
    entries: Sequence[Mapping[str, Any]] = payload.get("symbols", [])
    matches = [entry for entry in entries if entry.get("symbol") == symbol]
    if len(matches) != 1:
        raise ConfigError(f"paire {symbol} absente de la réponse exchangeInfo")
    entry = matches[0]
    filters = _filters(entry)
    price = _required(filters, "PRICE_FILTER")
    lot = _required(filters, "LOT_SIZE")
    if "NOTIONAL" in filters:
        notional = filters["NOTIONAL"]
        apply_to_market = bool(notional.get("applyMinToMarket", True))
    else:  # ancien nom du filtre
        notional = _required(filters, "MIN_NOTIONAL")
        apply_to_market = bool(notional.get("applyToMarket", True))
    algo = filters.get("MAX_NUM_ALGO_ORDERS", {})
    return SymbolInfo(
        symbol=symbol,
        base_asset=str(entry["baseAsset"]),
        quote_asset=str(entry["quoteAsset"]),
        tick_size=to_decimal(price["tickSize"]),
        min_price=to_decimal(price["minPrice"]),
        max_price=to_decimal(price["maxPrice"]),
        step_size=to_decimal(lot["stepSize"]),
        min_qty=to_decimal(lot["minQty"]),
        max_qty=to_decimal(lot["maxQty"]),
        min_notional=to_decimal(notional["minNotional"]),
        apply_min_to_market=apply_to_market,
        max_algo_orders=int(algo.get("maxNumAlgoOrders", DEFAULT_MAX_ALGO_ORDERS)),
        order_types=frozenset(entry.get("orderTypes", [])),
    )


def load_symbol_info_file(path: Path, symbol: str) -> SymbolInfo:
    """Lit un fichier exchangeInfo enregistré (commande « exchange-info »)."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ConfigError(f"fichier exchangeInfo illisible : {path} ({error})") from error
    return symbol_info_from_exchange_info(payload, symbol)
