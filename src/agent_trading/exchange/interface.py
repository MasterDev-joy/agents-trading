"""Interface d'exchange neutre (spécification 18.7).

Trois implémentations partageront ce contrat : le simulateur (backtest, rejeu, paper), le
Testnet Binance et Binance réel. Le cœur de décision ne connaît que cette interface.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Protocol

from agent_trading.common.types import Fill, Side
from agent_trading.exchange.filters import SymbolInfo
from agent_trading.exchange.types import Balance, CancelReplaceResult, OrderInfo


class Exchange(Protocol):
    """Opérations d'exchange. Les erreurs sont typées (voir exchange.errors)."""

    def symbol_info(self, symbol: str) -> SymbolInfo: ...

    def balances(self) -> dict[str, Balance]: ...

    def place_market_order(
        self, client_order_id: str, symbol: str, side: Side, quantity: Decimal
    ) -> OrderInfo: ...

    def place_stop_order(
        self, client_order_id: str, symbol: str, quantity: Decimal, stop_price: Decimal
    ) -> OrderInfo: ...

    def cancel_order(self, symbol: str, client_order_id: str) -> OrderInfo: ...

    def cancel_replace_stop(
        self,
        symbol: str,
        cancel_client_order_id: str,
        new_client_order_id: str,
        quantity: Decimal,
        stop_price: Decimal,
    ) -> CancelReplaceResult: ...

    def get_order(self, symbol: str, client_order_id: str) -> OrderInfo: ...

    def open_orders(self, symbol: str | None = None) -> list[OrderInfo]: ...

    def fills(self, symbol: str | None = None) -> list[Fill]: ...

    def server_time(self) -> datetime: ...
