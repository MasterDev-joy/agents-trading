"""Injection de pannes : enveloppe qui déforme les réponses d'un exchange (spécification 18.10).

Chaque panne est planifiée explicitement (opération, numéro d'appel) : les scénarios sont
rejouables à l'identique. Sert à vérifier les machines à états sans jamais risquer un centime.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from agent_trading.common.errors import BusinessError
from agent_trading.common.types import Fill, Side
from agent_trading.exchange.errors import (
    MaintenanceError,
    RateLimitError,
    RequestTimeoutError,
    ResponseLostError,
)
from agent_trading.exchange.filters import SymbolInfo
from agent_trading.exchange.interface import Exchange
from agent_trading.exchange.types import Balance, CancelReplaceResult, OrderInfo


class FaultKind(StrEnum):
    """Pannes disponibles."""

    TIMEOUT_BEFORE = "timeout_avant"  # l'ordre n'est pas parti
    TIMEOUT_AFTER = "timeout_apres"  # l'ordre est exécuté, la réponse est perdue
    REJECT = "rejet"
    RATE_LIMIT = "limite_de_debit"
    MAINTENANCE = "maintenance"  # `duration` appels consécutifs
    PARTIAL_FILL = "execution_partielle"  # ordre au marché exécuté en partie
    STALE_OPEN_ORDERS = "liste_retardee"  # open_orders renvoie l'ancien résultat


@dataclass(frozen=True, slots=True)
class Fault:
    """Une panne planifiée sur le n-ième appel (à partir de 1) d'une opération."""

    operation: str
    call: int
    kind: FaultKind
    fraction: Decimal = Decimal("0.5")
    duration: int = 1


class FaultInjectingExchange:
    """Enveloppe d'un exchange qui applique des pannes planifiées. Implémente Exchange."""

    def __init__(self, inner: Exchange, faults: Sequence[Fault]) -> None:
        self.inner = inner
        self._faults = list(faults)
        self._counts: dict[str, int] = {}
        self._last_open_orders: list[OrderInfo] | None = None
        self.triggered: list[tuple[str, int, FaultKind]] = []

    def __getattr__(self, name: str) -> Any:  # prix, barres... : transmis à l'exchange interne
        return getattr(self.inner, name)

    def _fault_for(self, operation: str, count: int) -> Fault | None:
        for fault in self._faults:
            if fault.operation != operation:
                continue
            last = fault.call + (fault.duration - 1 if fault.kind is FaultKind.MAINTENANCE else 0)
            if fault.call <= count <= last:
                return fault
        return None

    def _run(self, operation: str, call: Any) -> Any:
        count = self._counts.get(operation, 0) + 1
        self._counts[operation] = count
        fault = self._fault_for(operation, count)
        if fault is None:
            return call()
        self.triggered.append((operation, count, fault.kind))
        match fault.kind:
            case FaultKind.RATE_LIMIT:
                raise RateLimitError("limite de débit simulée")
            case FaultKind.MAINTENANCE:
                raise MaintenanceError("maintenance simulée")
            case FaultKind.TIMEOUT_BEFORE:
                raise RequestTimeoutError("délai dépassé avant exécution (simulé)")
            case FaultKind.TIMEOUT_AFTER:
                call()
                raise ResponseLostError("réponse perdue après exécution (simulé)")
            case FaultKind.REJECT:
                raise BusinessError("rejet simulé")
            case FaultKind.PARTIAL_FILL:
                setter = getattr(self.inner, "set_next_market_fill_fraction", None)
                if setter is None:
                    raise TypeError(
                        "l'exchange interne ne sait pas simuler une exécution partielle"
                    )
                setter(fault.fraction)
                return call()
            case FaultKind.STALE_OPEN_ORDERS:
                if self._last_open_orders is None:
                    return call()
                return list(self._last_open_orders)
        raise AssertionError(fault.kind)  # pragma: no cover

    # --- protocole Exchange -----------------------------------------------------------------------

    def symbol_info(self, symbol: str) -> SymbolInfo:
        return self._run("symbol_info", lambda: self.inner.symbol_info(symbol))  # type: ignore[no-any-return]

    def balances(self) -> dict[str, Balance]:
        return self._run("balances", self.inner.balances)  # type: ignore[no-any-return]

    def place_market_order(
        self, client_order_id: str, symbol: str, side: Side, quantity: Decimal
    ) -> OrderInfo:
        return self._run(  # type: ignore[no-any-return]
            "place_market_order",
            lambda: self.inner.place_market_order(client_order_id, symbol, side, quantity),
        )

    def place_stop_order(
        self, client_order_id: str, symbol: str, quantity: Decimal, stop_price: Decimal
    ) -> OrderInfo:
        return self._run(  # type: ignore[no-any-return]
            "place_stop_order",
            lambda: self.inner.place_stop_order(client_order_id, symbol, quantity, stop_price),
        )

    def cancel_order(self, symbol: str, client_order_id: str) -> OrderInfo:
        return self._run(  # type: ignore[no-any-return]
            "cancel_order", lambda: self.inner.cancel_order(symbol, client_order_id)
        )

    def cancel_replace_stop(
        self,
        symbol: str,
        cancel_client_order_id: str,
        new_client_order_id: str,
        quantity: Decimal,
        stop_price: Decimal,
    ) -> CancelReplaceResult:
        return self._run(  # type: ignore[no-any-return]
            "cancel_replace_stop",
            lambda: self.inner.cancel_replace_stop(
                symbol, cancel_client_order_id, new_client_order_id, quantity, stop_price
            ),
        )

    def get_order(self, symbol: str, client_order_id: str) -> OrderInfo:
        return self._run(  # type: ignore[no-any-return]
            "get_order", lambda: self.inner.get_order(symbol, client_order_id)
        )

    def open_orders(self, symbol: str | None = None) -> list[OrderInfo]:
        upcoming = self._counts.get("open_orders", 0) + 1
        fault = self._fault_for("open_orders", upcoming)
        result: list[OrderInfo] = self._run("open_orders", lambda: self.inner.open_orders(symbol))
        if fault is None or fault.kind is not FaultKind.STALE_OPEN_ORDERS:
            self._last_open_orders = list(result)  # dernier résultat réel, rejoué en cas de panne
        return result

    def fills(self, symbol: str | None = None) -> list[Fill]:
        return self._run("fills", lambda: self.inner.fills(symbol))  # type: ignore[no-any-return]

    def server_time(self) -> datetime:
        return self._run("server_time", self.inner.server_time)  # type: ignore[no-any-return]
