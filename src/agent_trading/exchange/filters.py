"""Filtres d'une paire et lecture du format réel de Binance (spécification 8.4 et 18.7).

Les valeurs viennent de la réponse « exchangeInfo » de la paire : jamais codées en dur.
Pour un ordre stop, la valeur minimale se calcule au PRIX DU STOP (découverte P0).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from agent_trading.common.errors import ConfigError
from agent_trading.common.money import to_decimal
from agent_trading.common.trading_rules import (
    FilterError,
    SymbolInfo,
    check_notional,
    check_price,
    check_quantity,
    round_price,
    round_quantity_down,
)

DEFAULT_MAX_ALGO_ORDERS = 5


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


__all__ = [
    "FilterError",
    "SymbolInfo",
    "check_notional",
    "check_price",
    "check_quantity",
    "load_symbol_info_file",
    "round_price",
    "round_quantity_down",
    "symbol_info_from_exchange_info",
]
