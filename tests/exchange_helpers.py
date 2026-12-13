"""Paires et simulateur de test. Valeurs de TEST (proches de Binance), pas des valeurs réelles."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from agent_trading.common.clock import ManualClock
from agent_trading.exchange.costs import ExecutionCosts
from agent_trading.exchange.filters import SymbolInfo
from agent_trading.exchange.sim import SimExchange

NOW = datetime(2026, 12, 13, 0, 3, tzinfo=UTC)
COSTS = ExecutionCosts(
    fee_rate=Decimal("0.001"), market_slippage=Decimal("0.0005"), stop_slippage=Decimal("0.0015")
)
ORDER_TYPES = frozenset({"LIMIT", "MARKET", "STOP_LOSS", "STOP_LOSS_LIMIT"})


def eth_info(**overrides: Any) -> SymbolInfo:
    values: dict[str, Any] = {
        "symbol": "ETHUSDT",
        "base_asset": "ETH",
        "quote_asset": "USDT",
        "tick_size": Decimal("0.01"),
        "min_price": Decimal("0.01"),
        "max_price": Decimal("1000000"),
        "step_size": Decimal("0.0001"),
        "min_qty": Decimal("0.0001"),
        "max_qty": Decimal("9000"),
        "min_notional": Decimal("5"),
        "apply_min_to_market": True,
        "max_algo_orders": 5,
        "order_types": ORDER_TYPES,
    }
    values.update(overrides)
    return SymbolInfo(**values)


def btc_info() -> SymbolInfo:
    return eth_info(
        symbol="BTCUSDT",
        base_asset="BTC",
        step_size=Decimal("0.00001"),
        min_qty=Decimal("0.00001"),
    )


def make_sim(
    usdt: str = "30", *, costs: ExecutionCosts = COSTS, reference: str | None = "2000.00"
) -> SimExchange:
    sim = SimExchange(
        ManualClock(NOW),
        costs,
        {"ETHUSDT": eth_info(), "BTCUSDT": btc_info()},
        {"USDT": Decimal(usdt)},
    )
    if reference is not None:
        sim.set_reference_price("ETHUSDT", Decimal(reference))
    return sim


def exchange_info_payload(*, old_notional: bool = False) -> dict[str, Any]:
    notional = (
        {"filterType": "MIN_NOTIONAL", "minNotional": "5.00000000", "applyToMarket": False}
        if old_notional
        else {
            "filterType": "NOTIONAL",
            "minNotional": "5.00000000",
            "applyMinToMarket": True,
            "maxNotional": "9000000.00000000",
            "applyMaxToMarket": False,
            "avgPriceMins": 5,
        }
    )
    return {
        "timezone": "UTC",
        "symbols": [
            {
                "symbol": "BTCUSDT",
                "baseAsset": "BTC",
                "quoteAsset": "USDT",
                "orderTypes": ["LIMIT", "MARKET", "STOP_LOSS", "STOP_LOSS_LIMIT"],
                "filters": [
                    {
                        "filterType": "PRICE_FILTER",
                        "minPrice": "0.01000000",
                        "maxPrice": "1000000.00000000",
                        "tickSize": "0.01000000",
                    },
                    {
                        "filterType": "LOT_SIZE",
                        "minQty": "0.00001000",
                        "maxQty": "9000.00000000",
                        "stepSize": "0.00001000",
                    },
                    notional,
                    {"filterType": "MAX_NUM_ALGO_ORDERS", "maxNumAlgoOrders": 5},
                ],
            }
        ],
    }
