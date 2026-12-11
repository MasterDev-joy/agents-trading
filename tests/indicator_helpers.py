"""Séries de bougies synthétiques simples, dont les indicateurs se calculent à la main."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from agent_trading.common.types import Candle

DAY0 = date(2025, 1, 1)


def make_series(
    closes: Sequence[int | str],
    *,
    highs: Sequence[int | str] | None = None,
    lows: Sequence[int | str] | None = None,
    start: date = DAY0,
    symbol: str = "BTCUSDT",
    skip: Sequence[int] = (),
) -> list[Candle]:
    """Une bougie par jour consécutif ; `skip` retire des positions (crée des trous)."""
    candles: list[Candle] = []
    for index, close in enumerate(closes):
        opened = datetime(start.year, start.month, start.day, tzinfo=UTC) + timedelta(days=index)
        value = Decimal(str(close))
        high = Decimal(str(highs[index])) if highs is not None else value + 1
        low = Decimal(str(lows[index])) if lows is not None else value - 1
        candles.append(
            Candle(
                symbol=symbol,
                open_time=opened,
                open=value,
                high=high,
                low=low,
                close=value,
                volume=Decimal(1),
                close_time=opened + timedelta(days=1, milliseconds=-1),
                quote_volume=Decimal(1),
                trade_count=1,
                source="archive",
                batch_id="archive:test",
            )
        )
    return [c for i, c in enumerate(candles) if i not in set(skip)]
