"""Contrôles de série : trous, aberrations, chauffe, statut d'un symbole (16.4 et 16.5)."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from agent_trading.data.findings import Finding, Severity
from agent_trading.data.quality import (
    ROLE_GENERALIZATION,
    ROLE_TRADING,
    STATUS_INVALID,
    STATUS_OK,
    STATUS_UNUSABLE,
    GapRun,
    assess_symbol,
    find_aberrations,
    find_gaps,
    gaps_acceptable,
)
from data_helpers import make_candles

START = date(2025, 1, 1)


def _times(days: list[int]) -> list[datetime]:
    base = datetime(2025, 1, 1, tzinfo=UTC)
    return [base + timedelta(days=d) for d in days]


def test_no_gap_in_a_contiguous_series() -> None:
    assert find_gaps(_times([0, 1, 2, 3])) == []


def test_single_and_multi_day_gaps() -> None:
    assert find_gaps(_times([0, 1, 3, 4])) == [GapRun(date(2025, 1, 3), 1)]
    assert find_gaps(_times([0, 4, 5, 7])) == [
        GapRun(date(2025, 1, 2), 3),
        GapRun(date(2025, 1, 7), 1),
    ]


def test_gap_tolerance_rules() -> None:
    assert gaps_acceptable([], 0)
    assert not gaps_acceptable([GapRun(date(2025, 1, 3), 1)], 0)  # BTC et ETH : zéro trou
    assert gaps_acceptable([GapRun(date(2025, 1, 3), 1), GapRun(date(2025, 2, 3), 1)], 2)
    assert not gaps_acceptable([GapRun(date(2025, 1, 3), 2)], 2)  # deux jours consécutifs
    assert not gaps_acceptable([GapRun(date(2025, 1, d), 1) for d in (3, 5, 7)], 2)


def _with_closes(closes: list[str]):  # noqa: ANN202
    candles = make_candles("BTCUSDT", START, len(closes))
    return [
        replace(candle, close=Decimal(close), high=max(candle.high, Decimal(close)))
        for candle, close in zip(candles, closes, strict=True)
    ]


def test_variation_threshold_is_strict() -> None:
    exactly = _with_closes(["100", "125"])  # +25 % exactement : pas d'alerte
    assert find_aberrations(exactly, Decimal("0.25")) == []
    beyond = _with_closes(["100", "125.01"])
    (alert,) = find_aberrations(beyond, Decimal("0.25"))
    assert alert.severity is Severity.ALERT
    assert alert.code == "aberration_variation"


def test_stricter_threshold_for_trading_symbols() -> None:
    thirty_percent = _with_closes(["100", "130"])
    assert find_aberrations(thirty_percent, Decimal("0.25"))  # BTC, ETH : alerte
    assert not find_aberrations(thirty_percent, Decimal("0.40"))  # autres actifs : pas d'alerte


def test_drops_are_also_flagged() -> None:
    assert find_aberrations(_with_closes(["100", "74"]), Decimal("0.25"))


def test_zero_volume_is_flagged() -> None:
    candles = make_candles("BTCUSDT", START, 3)
    candles[1] = replace(candles[1], volume=Decimal(0))
    (alert,) = [a for a in find_aberrations(candles, Decimal("0.25")) if a.code == "volume_nul"]
    assert alert.severity is Severity.ALERT


def test_variation_over_a_gap_is_not_double_counted() -> None:
    candles = make_candles("BTCUSDT", START, 4)
    gapped = [candles[0], replace(candles[2], close=candles[0].close * 2)]  # jour 2 absent
    assert not [
        a for a in find_aberrations(gapped, Decimal("0.25")) if a.code == "aberration_variation"
    ]


def _assess(role: str, candles, **overrides):  # noqa: ANN001, ANN202
    options = {
        "max_gaps": 0 if role == ROLE_TRADING else 2,
        "variation_threshold": Decimal("0.25") if role == ROLE_TRADING else Decimal("0.40"),
        "warmup_days": 200,
        "rejected_rows": 0,
        "file_rejections": 0,
        "suspended": False,
    }
    options.update(overrides)
    return assess_symbol("BTCUSDT", role, candles, **options)


def test_clean_symbol_is_ok_with_first_decision_date() -> None:
    quality, _ = _assess(ROLE_TRADING, make_candles("BTCUSDT", START, 300))
    assert quality.status == STATUS_OK
    assert quality.received_days == quality.expected_days == 300
    assert quality.first_decision_date == START + timedelta(days=199)
    assert quality.blocking_reasons == ()


def test_trading_symbol_with_a_gap_is_invalid() -> None:
    candles = make_candles("BTCUSDT", START, 300)
    del candles[50]
    quality, findings = _assess(ROLE_TRADING, candles)
    assert quality.status == STATUS_INVALID
    assert quality.expected_days == 300
    assert quality.received_days == 299
    assert "trous au-delà de la tolérance" in quality.blocking_reasons
    assert any(f.code == "trou" and f.severity is Severity.CRITICAL for f in findings)


def test_generalization_symbol_tolerates_two_isolated_days() -> None:
    candles = make_candles("SOLUSDT", START, 300)
    del candles[100], candles[50]
    quality, _ = _assess(ROLE_GENERALIZATION, candles)
    assert quality.status == STATUS_OK
    assert len(quality.gap_runs) == 2


def test_generalization_symbol_beyond_tolerance_is_unusable_not_invalid() -> None:
    candles = make_candles("SOLUSDT", START, 300)
    del candles[100], candles[50], candles[10]
    quality, _ = _assess(ROLE_GENERALIZATION, candles)
    assert quality.status == STATUS_UNUSABLE


def test_insufficient_history_blocks() -> None:
    quality, findings = _assess(ROLE_TRADING, make_candles("BTCUSDT", START, 150))
    assert quality.status == STATUS_INVALID
    assert quality.first_decision_date is None
    assert any(f.code == "historique_insuffisant" for f in findings)


def test_empty_symbol_is_blocking() -> None:
    quality, _ = _assess(ROLE_TRADING, [])
    assert quality.status == STATUS_INVALID
    assert quality.received_days == 0


def test_rejected_files_and_suspension_block() -> None:
    candles = make_candles("BTCUSDT", START, 300)
    quality, _ = _assess(ROLE_TRADING, candles, file_rejections=1, suspended=True)
    assert quality.status == STATUS_INVALID
    assert len(quality.blocking_reasons) == 2


def test_alerts_do_not_block_and_are_counted() -> None:
    candles = _with_closes(["100", "135", *[str(135 + i) for i in range(1, 299)]])
    prior = [Finding(Severity.ALERT, "recoupement_divergent", "x", "BTCUSDT")]
    quality, _ = _assess(ROLE_TRADING, candles, prior_findings=prior)
    assert quality.status == STATUS_OK
    assert quality.alerts == 2  # une alerte d'import + une variation de 35 %
