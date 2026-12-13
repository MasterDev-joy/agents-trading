"""Commande « exchange-info » : lit les filtres réels des paires (vérification P0).

Interroge la réponse publique exchangeInfo (sans clé), enregistre le JSON original et affiche
les valeurs qui comptent : pas de prix et de quantité, valeur minimale, et surtout si le type
d'ordre STOP_LOSS est autorisé sur la paire.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from agent_trading.common.errors import DataError
from agent_trading.data.sources import API_BASE, Downloader
from agent_trading.exchange.filters import symbol_info_from_exchange_info
from agent_trading.exchange.types import OrderType

DEFAULT_DIR = Path("data") / "exchange_info"


def run_exchange_info(
    symbols: Sequence[str], downloader: Downloader, out_dir: Path, out: TextIO
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for symbol in symbols:
        content = downloader.get(f"{API_BASE}/api/v3/exchangeInfo?symbol={symbol}")
        if content is None:
            raise DataError(f"exchangeInfo introuvable pour {symbol}")
        (out_dir / f"{symbol}.json").write_bytes(content)
        info = symbol_info_from_exchange_info(json.loads(content), symbol)
        stop_allowed = OrderType.STOP_LOSS.value in info.order_types
        market_allowed = OrderType.MARKET.value in info.order_types
        print(f"{symbol}  ({info.base_asset}/{info.quote_asset})", file=out)
        print(f"  pas de prix (tickSize)        : {info.tick_size}", file=out)
        print(
            f"  quantité min / pas / max      : {info.min_qty} / {info.step_size} / {info.max_qty}",
            file=out,
        )
        print(f"  valeur minimale d'ordre       : {info.min_notional}", file=out)
        print(
            f"  minimum appliqué au marché    : {'oui' if info.apply_min_to_market else 'non'}",
            file=out,
        )
        print(f"  ordres stop ouverts max       : {info.max_algo_orders}", file=out)
        print(f"  ordre MARKET autorisé         : {'oui' if market_allowed else 'NON'}", file=out)
        print(f"  ordre STOP_LOSS autorisé      : {'oui' if stop_allowed else 'NON'}", file=out)
        print(f"  fichier enregistré            : {out_dir / (symbol + '.json')}", file=out)
