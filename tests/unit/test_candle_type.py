"""Type Candle (spécification 5 et 16.3)."""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_trading.common.clock import from_epoch_ms, to_epoch_ms
from agent_trading.common.types import Candle

OPEN = datetime(2026, 1, 1, tzinfo=UTC)


def _candle(**overrides: object) -> Candle:
    values: dict[str, object] = {
        "symbol": "BTCUSDT",
        "open_time": OPEN,
        "open": Decimal("1"),
        "high": Decimal("2"),
        "low": Decimal("1"),
        "close": Decimal("2"),
        "volume": Decimal("3"),
        "close_time": OPEN + timedelta(days=1, milliseconds=-1),
        "quote_volume": Decimal("4"),
        "trade_count": 5,
        "source": "archive",
        "batch_id": "archive:x",
    }
    values.update(overrides)
    return Candle(**values)  # type: ignore[arg-type]


def test_candle_is_immutable() -> None:
    candle = _candle()
    with pytest.raises(FrozenInstanceError):
        candle.close = Decimal("9")  # type: ignore[misc]


def test_defaults() -> None:
    candle = _candle()
    assert candle.is_final is True
    assert candle.interval == "1d"


def test_non_utc_and_naive_times_are_refused() -> None:
    with pytest.raises(ValueError, match="UTC"):
        _candle(open_time=datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=3))))
    with pytest.raises(ValueError, match="UTC"):
        _candle(close_time=datetime(2026, 1, 2))  # noqa: DTZ001


def test_floats_are_refused() -> None:
    with pytest.raises(TypeError, match="Decimal"):
        _candle(close=2.0)
    with pytest.raises(TypeError, match="entier"):
        _candle(trade_count=5.0)
    with pytest.raises(TypeError, match="entier"):
        _candle(trade_count=True)


def test_unknown_source_is_refused() -> None:
    with pytest.raises(ValueError, match="source"):
        _candle(source="manuel")


def test_epoch_ms_round_trip() -> None:
    assert to_epoch_ms(OPEN) == 1_767_225_600_000
    assert from_epoch_ms(1_767_225_600_000) == OPEN
    assert from_epoch_ms(to_epoch_ms(OPEN + timedelta(milliseconds=7))) == OPEN + timedelta(
        milliseconds=7
    )
