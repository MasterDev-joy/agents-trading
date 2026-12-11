"""Configuration figée : validation stricte et empreinte (spécification 20.5)."""

import copy
import re
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from agent_trading.common.config import load_config, snapshot_from_mapping
from agent_trading.common.errors import ConfigError

REPO_ROOT = Path(__file__).resolve().parents[2]
SHIPPED = REPO_ROOT / "config" / "strategy.toml"


def _document() -> dict[str, Any]:
    return tomllib.loads(SHIPPED.read_text(encoding="utf-8"))


def _modified(section: str, key: str, value: Any) -> dict[str, Any]:
    document = copy.deepcopy(_document())
    document[section][key] = value
    return document


def test_shipped_config_matches_the_validated_specification() -> None:
    settings = load_config(SHIPPED).settings
    assert (settings.strategy.sma_period, settings.strategy.breakout_period) == (200, 20)
    assert (settings.strategy.exit_period, settings.strategy.atr_period) == (10, 14)
    assert settings.strategy.atr_stop_multiplier == Decimal("2")
    assert settings.strategy.performance_lookback == 90
    assert settings.strategy.chase_tolerance == Decimal("0.03")
    assert settings.risk.risk_per_trade == Decimal("0.03")
    assert settings.risk.max_position_fraction == Decimal("0.40")
    assert settings.risk.circuit_breaker_drawdown == Decimal("0.20")
    assert settings.risk.cumulative_floor_fraction == Decimal("0.50")
    assert (settings.risk.loss_streak_pause_count, settings.risk.pause_days) == (3, 7)
    assert settings.risk.approval_drift_tolerance == Decimal("0.015")
    assert settings.costs.fee_rate == Decimal("0.001")
    assert settings.costs.market_slippage == Decimal("0.0005")
    assert settings.costs.stop_slippage == Decimal("0.0015")
    assert settings.costs.stress_multiplier == Decimal("2")
    assert settings.costs.min_notional_usdt == Decimal("5")
    assert settings.costs.initial_capital_usdt == Decimal("30")
    assert settings.data.trading_symbols == ("BTCUSDT", "ETHUSDT")
    assert settings.data.generalization_symbols == ("SOLUSDT", "BNBUSDT", "ADAUSDT", "XRPUSDT")
    assert settings.data.holdout_months == 24
    assert (settings.data.max_gaps_trading, settings.data.max_gaps_generalization) == (0, 2)
    assert settings.data.variation_alert_trading == Decimal("0.25")
    assert settings.data.variation_alert_generalization == Decimal("0.40")
    assert settings.operations.approval_expiry_hours == 12
    assert settings.operations.reminder_hours == (6, 11)
    assert settings.operations.watchdog_minutes == 15
    assert settings.operations.veto_minutes == 30
    assert settings.operations.floor_lift_cooldown_hours == 24


def test_fingerprint_is_stable_and_well_formed() -> None:
    first, second = load_config(SHIPPED), load_config(SHIPPED)
    assert first.fingerprint == second.fingerprint
    assert re.fullmatch(r"[0-9a-f]{64}", first.fingerprint)
    assert first.short_fingerprint == first.fingerprint[:12]


def test_fingerprint_changes_when_a_parameter_changes() -> None:
    base = snapshot_from_mapping(_document())
    changed = snapshot_from_mapping(_modified("strategy", "breakout_period", 21))
    assert base.fingerprint != changed.fingerprint


def test_fingerprint_ignores_formatting_of_decimals() -> None:
    base = snapshot_from_mapping(_document())
    reformatted = snapshot_from_mapping(_modified("risk", "risk_per_trade", "0.030"))
    assert base.fingerprint == reformatted.fingerprint


def test_unknown_and_missing_keys_are_refused() -> None:
    document = _document()
    document["strategy"]["surprise"] = 1
    with pytest.raises(ConfigError, match="inconnues"):
        snapshot_from_mapping(document)
    document = _document()
    del document["risk"]["pause_days"]
    with pytest.raises(ConfigError, match="manquantes"):
        snapshot_from_mapping(document)


def test_unknown_and_missing_sections_are_refused() -> None:
    document = _document()
    document["extra"] = {}
    with pytest.raises(ConfigError, match="sections inconnues"):
        snapshot_from_mapping(document)
    document = _document()
    del document["costs"]
    with pytest.raises(ConfigError, match="sections manquantes"):
        snapshot_from_mapping(document)


def test_float_decimals_are_refused() -> None:
    with pytest.raises(ConfigError, match="guillemets"):
        snapshot_from_mapping(_modified("risk", "risk_per_trade", 0.03))


def test_bool_and_float_are_not_integers() -> None:
    with pytest.raises(ConfigError, match="entier"):
        snapshot_from_mapping(_modified("strategy", "sma_period", True))
    with pytest.raises(ConfigError, match="entier"):
        snapshot_from_mapping(_modified("strategy", "sma_period", 200.0))


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("risk", "risk_per_trade", "0"),
        ("risk", "risk_per_trade", "1"),
        ("risk", "circuit_breaker_drawdown", "1.5"),
        ("risk", "max_position_fraction", "1.01"),
        ("costs", "fee_rate", "-0.001"),
        ("costs", "stress_multiplier", "0.5"),
        ("costs", "min_notional_usdt", "0"),
        ("strategy", "sma_period", 1),
        ("strategy", "atr_stop_multiplier", "0"),
        ("data", "interval", "1h"),
        ("data", "holdout_months", 0),
        ("operations", "log_retention_days", 400),
    ],
)
def test_out_of_range_values_are_refused(section: str, key: str, value: Any) -> None:
    with pytest.raises(ConfigError):
        snapshot_from_mapping(_modified(section, key, value))


def test_invalid_symbols_are_refused() -> None:
    with pytest.raises(ConfigError, match="symbole invalide"):
        snapshot_from_mapping(_modified("data", "trading_symbols", ["btcusdt"]))
    with pytest.raises(ConfigError, match="en double"):
        snapshot_from_mapping(_modified("data", "trading_symbols", ["BTCUSDT", "BTCUSDT"]))
    with pytest.raises(ConfigError, match="liste non vide"):
        snapshot_from_mapping(_modified("data", "trading_symbols", []))


def test_symbol_cannot_be_traded_and_generalization() -> None:
    with pytest.raises(ConfigError, match="à la fois"):
        snapshot_from_mapping(_modified("data", "generalization_symbols", ["BTCUSDT"]))


def test_reminders_must_be_increasing_and_before_expiry() -> None:
    with pytest.raises(ConfigError, match="croissantes"):
        snapshot_from_mapping(_modified("operations", "reminder_hours", [11, 6]))
    with pytest.raises(ConfigError, match="précéder"):
        snapshot_from_mapping(_modified("operations", "reminder_hours", [6, 12]))


def test_finalization_delay_bounds_are_ordered() -> None:
    with pytest.raises(ConfigError, match="dépasse"):
        snapshot_from_mapping(_modified("data", "finalization_delay_min_minutes", 9))


def test_warmup_must_cover_the_longest_window() -> None:
    with pytest.raises(ConfigError, match="warmup_days"):
        snapshot_from_mapping(_modified("data", "warmup_days", 150))


def test_missing_and_invalid_files(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="illisible"):
        load_config(tmp_path / "absent.toml")
    broken = tmp_path / "broken.toml"
    broken.write_text("ceci = n'est pas du toml [", encoding="utf-8")
    with pytest.raises(ConfigError, match="TOML invalide"):
        load_config(broken)
    binary = tmp_path / "binary.toml"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ConfigError, match="UTF-8"):
        load_config(binary)
