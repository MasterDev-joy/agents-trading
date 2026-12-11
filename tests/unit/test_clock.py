"""Horloge et temps UTC explicite (spécification 20.4)."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from agent_trading.common.clock import ManualClock, SystemClock, ensure_utc, parse_utc_iso

START = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)


def test_manual_clock_advances() -> None:
    clock = ManualClock(START)
    clock.advance(timedelta(minutes=5))
    assert clock.now() == START + timedelta(minutes=5)


def test_manual_clock_cannot_go_back() -> None:
    clock = ManualClock(START)
    with pytest.raises(ValueError, match="reculer"):
        clock.advance(timedelta(seconds=-1))
    with pytest.raises(ValueError, match="reculer"):
        clock.set(START - timedelta(days=1))


def test_manual_clock_set_forward() -> None:
    clock = ManualClock(START)
    clock.set(START + timedelta(days=1))
    assert clock.now() == START + timedelta(days=1)


def test_naive_datetime_is_rejected() -> None:
    naive = datetime(2026, 12, 10, 0, 0)  # noqa: DTZ001 (cas de test volontaire)
    with pytest.raises(ValueError, match="fuseau"):
        ensure_utc(naive)
    with pytest.raises(ValueError, match="fuseau"):
        ManualClock(naive)


def test_ensure_utc_converts_other_timezones() -> None:
    madagascar = timezone(timedelta(hours=3))
    local = datetime(2026, 12, 10, 3, 0, tzinfo=madagascar)
    assert ensure_utc(local) == START
    assert ensure_utc(local).utcoffset() == timedelta(0)


def test_parse_utc_iso_handles_z_and_offsets() -> None:
    assert parse_utc_iso("2026-12-10T00:00:00Z") == START
    assert parse_utc_iso("2026-12-10T03:00:00+03:00") == START


def test_parse_utc_iso_rejects_naive_text() -> None:
    with pytest.raises(ValueError, match="fuseau"):
        parse_utc_iso("2026-12-10T00:00:00")


def test_system_clock_is_utc_aware() -> None:
    moment = SystemClock().now()
    assert moment.utcoffset() == timedelta(0)
