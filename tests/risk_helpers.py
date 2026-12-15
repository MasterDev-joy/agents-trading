"""Signaux, contexte et états de test du risk engine (valeurs de test, ETH autour de 2000)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from agent_trading.common.config import ConfigSnapshot, load_config
from agent_trading.indicators.features import FeatureSet
from agent_trading.risk.engine import AutonomyMode, RiskContext, RiskEngine
from agent_trading.risk.states import RiskState, SystemState
from agent_trading.strategy.signals import Signal, evaluate_symbol
from data_helpers import SHIPPED_CONFIG
from exchange_helpers import eth_info

D = Decimal
CONFIG: ConfigSnapshot = load_config(SHIPPED_CONFIG)
STRATEGY = CONFIG.settings.strategy
RISK = CONFIG.settings.risk
COSTS = CONFIG.settings.costs
NOW = datetime(2026, 12, 13, 0, 3, tzinfo=UTC)
FINGERPRINT = CONFIG.fingerprint


def make_features(**overrides: Decimal | None) -> FeatureSet:
    values: dict[str, Decimal | None] = {
        "close": D(2000),
        "sma": D(1800),
        "entry_level": D(1950),
        "exit_level": D(1900),
        "atr": D(60),
        "performance": D("0.10"),
    }
    values.update(overrides)
    return FeatureSet("ETHUSDT", date(2026, 12, 12), **values)  # type: ignore[arg-type]


def make_signal(**overrides: Decimal | None) -> Signal:
    signal = evaluate_symbol(make_features(**overrides), STRATEGY)
    assert signal.kind.value == "entry", signal.reason
    return signal


def make_context(**overrides: Any) -> RiskContext:
    values: dict[str, Any] = {
        "now": NOW,
        "equity": D(30),
        "usdt_free": D(30),
        "open_position_symbol": None,
        "pending_entry": False,
        "symbol_info": eth_info(),
        "dataset_validated": True,
        "candle_final": True,
        "config_fingerprint": FINGERPRINT,
        "validated_config_fingerprint": FINGERPRINT,
    }
    values.update(overrides)
    return RiskContext(**values)


def make_engine(autonomy: AutonomyMode = AutonomyMode.APPROVAL) -> RiskEngine:
    return RiskEngine(
        RISK, fee_rate=COSTS.fee_rate, market_slippage=COSTS.market_slippage, autonomy=autonomy
    )


def fresh_risk(initial: str = "30", **overrides: Any) -> RiskState:
    return replace(RiskState.start(D(initial)), **overrides)


def active() -> SystemState:
    return SystemState()
