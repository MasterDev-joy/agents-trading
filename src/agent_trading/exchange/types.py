"""Types de l'interface d'exchange (spécification 18.7)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from agent_trading.common.types import Side


class OrderType(StrEnum):
    """Types d'ordres utilisés : marché, et stop déclenchant un ordre au marché (STOP_LOSS)."""

    MARKET = "MARKET"
    STOP_LOSS = "STOP_LOSS"


class OrderStatus(StrEnum):
    """États côté exchange. EXPIRED : reste d'un ordre au marché non exécuté."""

    NEW = "NEW"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELED = "CANCELED"
    EXPIRED = "EXPIRED"


@dataclass(frozen=True, slots=True)
class Bar:
    """Prix d'une période (bougie journalière ou d'une minute)."""

    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True, slots=True)
class Balance:
    """Solde d'un actif : libre et verrouillé (un stop verrouille sa quantité)."""

    asset: str
    free: Decimal
    locked: Decimal

    @property
    def total(self) -> Decimal:
        return self.free + self.locked


@dataclass(frozen=True, slots=True)
class OrderInfo:
    """Instantané d'un ordre vu de l'exchange."""

    order_id: int
    client_order_id: str
    symbol: str
    side: Side
    type: OrderType
    status: OrderStatus
    quantity: Decimal
    executed_quantity: Decimal
    quote_executed: Decimal
    stop_price: Decimal | None
    created_at: datetime
    updated_at: datetime

    @property
    def average_price(self) -> Decimal | None:
        if self.executed_quantity == 0:
            return None
        return self.quote_executed / self.executed_quantity


@dataclass(frozen=True, slots=True)
class CancelReplaceResult:
    """Résultat d'une annulation suivie d'un remplacement.

    Réussite partielle possible : l'ancien ordre est annulé mais le nouveau refusé. La
    position est alors sans protection : la règle de la section 6 s'applique.
    """

    cancelled: OrderInfo | None
    new_order: OrderInfo | None
    new_order_error: str | None

    @property
    def fully_replaced(self) -> bool:
        return self.cancelled is not None and self.new_order is not None
