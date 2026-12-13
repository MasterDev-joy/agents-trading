"""Types de domaine partagés (spécification 5 et 16.3).

La bougie vit dans common pour que la stratégie et les indicateurs n'aient jamais à
importer le paquet data, qui utilise le réseau (spécification 20.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

SOURCE_ARCHIVE = "archive"
SOURCE_API = "api"
ONE_DAY = timedelta(days=1)
DAY_MS = 86_400_000
_SOURCES = {SOURCE_ARCHIVE, SOURCE_API}
_DECIMAL_FIELDS = ("open", "high", "low", "close", "volume", "quote_volume")


@dataclass(frozen=True, slots=True)
class Candle:
    """Bougie journalière : ouverture à 00:00 UTC, clôture 23:59:59.999 UTC."""

    symbol: str
    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    close_time: datetime
    quote_volume: Decimal
    trade_count: int
    source: str
    batch_id: str
    is_final: bool = True
    interval: str = "1d"

    def __post_init__(self) -> None:
        for name in ("open_time", "close_time"):
            moment = getattr(self, name)
            if moment.tzinfo is None or moment.utcoffset() != timedelta(0):
                raise ValueError(f"{name} doit être en UTC avec fuseau explicite")
        for name in _DECIMAL_FIELDS:
            if not isinstance(getattr(self, name), Decimal):
                raise TypeError(f"{name} doit être un Decimal")
        if isinstance(self.trade_count, bool) or not isinstance(self.trade_count, int):
            raise TypeError("trade_count doit être un entier")
        if self.source not in _SOURCES:
            raise ValueError(f"source inconnue : {self.source!r}")


class Side(StrEnum):
    """Sens d'un ordre."""

    BUY = "BUY"
    SELL = "SELL"


@dataclass(frozen=True, slots=True)
class Fill:
    """Exécution unitaire (entité Fill, spécification 5). Frais dans l'actif indiqué."""

    trade_id: int
    order_id: int
    client_order_id: str
    symbol: str
    side: Side
    price: Decimal
    quantity: Decimal  # en actif de base
    quote_quantity: Decimal  # prix x quantité, en actif de cotation (USDT)
    fee: Decimal
    fee_asset: str  # actif reçu : de base à l'achat, de cotation à la vente (18.3)
    time: datetime
