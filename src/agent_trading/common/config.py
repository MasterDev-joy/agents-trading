"""Configuration figée, validée strictement, avec empreinte (spécification 20.5 et 5).

Le fichier TOML est la source unique des paramètres de la stratégie et du risque.
Règles : aucune clé inconnue, aucune clé manquante, aucun flottant pour les valeurs
décimales (elles s'écrivent entre guillemets), bornes vérifiées. L'empreinte (SHA-256
d'une forme canonique) est enregistrée dans chaque run : toute modification de
paramètre change l'empreinte.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from decimal import Decimal
from pathlib import Path
from typing import Any

from agent_trading.common.errors import ConfigError
from agent_trading.common.money import to_decimal

SECTION_NAMES = ("strategy", "risk", "costs", "data", "operations")
_SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{5,20}$")
_ZERO = Decimal(0)
_ONE = Decimal(1)


@dataclass(frozen=True, slots=True)
class StrategyParams:
    """Paramètres de la stratégie 1 (sections 17.2 à 17.5)."""

    sma_period: int
    breakout_period: int
    exit_period: int
    atr_period: int
    atr_stop_multiplier: Decimal
    performance_lookback: int
    chase_tolerance: Decimal


@dataclass(frozen=True, slots=True)
class RiskParams:
    """Paramètres du risk engine (sections 17.5, 17.6 et 18)."""

    risk_per_trade: Decimal
    max_position_fraction: Decimal
    circuit_breaker_drawdown: Decimal
    cumulative_floor_fraction: Decimal
    loss_streak_pause_count: int
    pause_days: int
    approval_drift_tolerance: Decimal


@dataclass(frozen=True, slots=True)
class CostParams:
    """Coûts et contraintes du simulateur (sections 18.3, 18.8 et 19.7)."""

    fee_rate: Decimal
    market_slippage: Decimal
    stop_slippage: Decimal
    stress_multiplier: Decimal
    min_notional_usdt: Decimal
    initial_capital_usdt: Decimal


@dataclass(frozen=True, slots=True)
class DataParams:
    """Paramètres du module de données (section 16)."""

    trading_symbols: tuple[str, ...]
    generalization_symbols: tuple[str, ...]
    interval: str
    holdout_months: int
    warmup_days: int
    max_gaps_trading: int
    max_gaps_generalization: int
    variation_alert_trading: Decimal
    variation_alert_generalization: Decimal
    finalization_delay_min_minutes: int
    finalization_delay_max_minutes: int


@dataclass(frozen=True, slots=True)
class OperationsParams:
    """Paramètres d'exploitation (sections 7, 9, 18 et 20.6)."""

    approval_expiry_hours: int
    reminder_hours: tuple[int, ...]
    watchdog_minutes: int
    veto_minutes: int
    confirmation_window_seconds: int
    floor_lift_cooldown_hours: int
    log_retention_days: int


@dataclass(frozen=True, slots=True)
class Settings:
    """Ensemble des paramètres figés."""

    strategy: StrategyParams
    risk: RiskParams
    costs: CostParams
    data: DataParams
    operations: OperationsParams


@dataclass(frozen=True, slots=True)
class ConfigSnapshot:
    """Paramètres figés et leur empreinte (entité ConfigSnapshot, section 5)."""

    settings: Settings
    fingerprint: str
    source: str

    @property
    def short_fingerprint(self) -> str:
        """Empreinte abrégée pour l'affichage."""
        return self.fingerprint[:12]


# --- validations élémentaires -------------------------------------------------------------


def _check_keys(section: str, table: Mapping[str, Any], params: type) -> None:
    expected = {field.name for field in fields(params)}
    present = set(table)
    missing = sorted(expected - present)
    unknown = sorted(present - expected)
    if missing:
        raise ConfigError(f"[{section}] clés manquantes : {', '.join(missing)}")
    if unknown:
        raise ConfigError(f"[{section}] clés inconnues : {', '.join(unknown)}")


def _int(
    section: str, name: str, value: Any, *, minimum: int = 1, maximum: int | None = None
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"[{section}] {name} : entier attendu")
    if value < minimum or (maximum is not None and value > maximum):
        upper = "" if maximum is None else f" et {maximum}"
        raise ConfigError(f"[{section}] {name} : doit être compris entre {minimum}{upper}")
    return value


def _decimal(
    section: str,
    name: str,
    value: Any,
    *,
    minimum: Decimal,
    minimum_inclusive: bool,
    maximum: Decimal | None = None,
    maximum_inclusive: bool = False,
) -> Decimal:
    if not isinstance(value, str):
        raise ConfigError(
            f'[{section}] {name} : écrire la valeur décimale entre guillemets ("0.03")'
        )
    try:
        number = to_decimal(value)
    except ValueError as error:
        raise ConfigError(f"[{section}] {name} : {error}") from error
    too_low = number < minimum or (number == minimum and not minimum_inclusive)
    too_high = maximum is not None and (
        number > maximum or (number == maximum and not maximum_inclusive)
    )
    if too_low or too_high:
        raise ConfigError(f"[{section}] {name} : valeur hors bornes ({value})")
    return number


def _fraction(section: str, name: str, value: Any, *, maximum_inclusive: bool = False) -> Decimal:
    return _decimal(
        section,
        name,
        value,
        minimum=_ZERO,
        minimum_inclusive=False,
        maximum=_ONE,
        maximum_inclusive=maximum_inclusive,
    )


def _rate(section: str, name: str, value: Any) -> Decimal:
    return _decimal(section, name, value, minimum=_ZERO, minimum_inclusive=True, maximum=_ONE)


def _symbols(section: str, name: str, value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"[{section}] {name} : liste non vide attendue")
    for symbol in value:
        if not isinstance(symbol, str) or not _SYMBOL_PATTERN.match(symbol):
            raise ConfigError(f"[{section}] {name} : symbole invalide {symbol!r}")
    if len(set(value)) != len(value):
        raise ConfigError(f"[{section}] {name} : symboles en double")
    return tuple(value)


def _int_list(section: str, name: str, value: Any) -> tuple[int, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"[{section}] {name} : liste non vide attendue")
    return tuple(_int(section, name, item) for item in value)


# --- lecture des sections -----------------------------------------------------------------


def _parse_strategy(table: Mapping[str, Any]) -> StrategyParams:
    _check_keys("strategy", table, StrategyParams)
    return StrategyParams(
        sma_period=_int("strategy", "sma_period", table["sma_period"], minimum=2),
        breakout_period=_int("strategy", "breakout_period", table["breakout_period"], minimum=2),
        exit_period=_int("strategy", "exit_period", table["exit_period"], minimum=2),
        atr_period=_int("strategy", "atr_period", table["atr_period"], minimum=2),
        atr_stop_multiplier=_decimal(
            "strategy",
            "atr_stop_multiplier",
            table["atr_stop_multiplier"],
            minimum=_ZERO,
            minimum_inclusive=False,
            maximum=Decimal(10),
            maximum_inclusive=True,
        ),
        performance_lookback=_int(
            "strategy", "performance_lookback", table["performance_lookback"], minimum=2
        ),
        chase_tolerance=_fraction("strategy", "chase_tolerance", table["chase_tolerance"]),
    )


def _parse_risk(table: Mapping[str, Any]) -> RiskParams:
    _check_keys("risk", table, RiskParams)
    return RiskParams(
        risk_per_trade=_fraction("risk", "risk_per_trade", table["risk_per_trade"]),
        max_position_fraction=_fraction(
            "risk", "max_position_fraction", table["max_position_fraction"], maximum_inclusive=True
        ),
        circuit_breaker_drawdown=_fraction(
            "risk", "circuit_breaker_drawdown", table["circuit_breaker_drawdown"]
        ),
        cumulative_floor_fraction=_fraction(
            "risk", "cumulative_floor_fraction", table["cumulative_floor_fraction"]
        ),
        loss_streak_pause_count=_int(
            "risk", "loss_streak_pause_count", table["loss_streak_pause_count"]
        ),
        pause_days=_int("risk", "pause_days", table["pause_days"]),
        approval_drift_tolerance=_fraction(
            "risk", "approval_drift_tolerance", table["approval_drift_tolerance"]
        ),
    )


def _parse_costs(table: Mapping[str, Any]) -> CostParams:
    _check_keys("costs", table, CostParams)
    return CostParams(
        fee_rate=_rate("costs", "fee_rate", table["fee_rate"]),
        market_slippage=_rate("costs", "market_slippage", table["market_slippage"]),
        stop_slippage=_rate("costs", "stop_slippage", table["stop_slippage"]),
        stress_multiplier=_decimal(
            "costs",
            "stress_multiplier",
            table["stress_multiplier"],
            minimum=_ONE,
            minimum_inclusive=True,
            maximum=Decimal(100),
            maximum_inclusive=True,
        ),
        min_notional_usdt=_decimal(
            "costs",
            "min_notional_usdt",
            table["min_notional_usdt"],
            minimum=_ZERO,
            minimum_inclusive=False,
        ),
        initial_capital_usdt=_decimal(
            "costs",
            "initial_capital_usdt",
            table["initial_capital_usdt"],
            minimum=_ZERO,
            minimum_inclusive=False,
        ),
    )


def _parse_data(table: Mapping[str, Any]) -> DataParams:
    _check_keys("data", table, DataParams)
    interval = table["interval"]
    if interval != "1d":
        raise ConfigError('[data] interval : seul "1d" est pris en charge')
    params = DataParams(
        trading_symbols=_symbols("data", "trading_symbols", table["trading_symbols"]),
        generalization_symbols=_symbols(
            "data", "generalization_symbols", table["generalization_symbols"]
        ),
        interval=interval,
        holdout_months=_int("data", "holdout_months", table["holdout_months"]),
        warmup_days=_int("data", "warmup_days", table["warmup_days"]),
        max_gaps_trading=_int("data", "max_gaps_trading", table["max_gaps_trading"], minimum=0),
        max_gaps_generalization=_int(
            "data", "max_gaps_generalization", table["max_gaps_generalization"], minimum=0
        ),
        variation_alert_trading=_fraction(
            "data",
            "variation_alert_trading",
            table["variation_alert_trading"],
            maximum_inclusive=True,
        ),
        variation_alert_generalization=_fraction(
            "data",
            "variation_alert_generalization",
            table["variation_alert_generalization"],
            maximum_inclusive=True,
        ),
        finalization_delay_min_minutes=_int(
            "data", "finalization_delay_min_minutes", table["finalization_delay_min_minutes"]
        ),
        finalization_delay_max_minutes=_int(
            "data", "finalization_delay_max_minutes", table["finalization_delay_max_minutes"]
        ),
    )
    if set(params.trading_symbols) & set(params.generalization_symbols):
        raise ConfigError("[data] un symbole ne peut pas être à la fois tradé et de généralisation")
    if params.finalization_delay_min_minutes > params.finalization_delay_max_minutes:
        raise ConfigError("[data] finalization_delay_min_minutes dépasse le maximum")
    return params


def _parse_operations(table: Mapping[str, Any]) -> OperationsParams:
    _check_keys("operations", table, OperationsParams)
    params = OperationsParams(
        approval_expiry_hours=_int(
            "operations", "approval_expiry_hours", table["approval_expiry_hours"]
        ),
        reminder_hours=_int_list("operations", "reminder_hours", table["reminder_hours"]),
        watchdog_minutes=_int("operations", "watchdog_minutes", table["watchdog_minutes"]),
        veto_minutes=_int("operations", "veto_minutes", table["veto_minutes"]),
        confirmation_window_seconds=_int(
            "operations", "confirmation_window_seconds", table["confirmation_window_seconds"]
        ),
        floor_lift_cooldown_hours=_int(
            "operations", "floor_lift_cooldown_hours", table["floor_lift_cooldown_hours"]
        ),
        log_retention_days=_int(
            "operations", "log_retention_days", table["log_retention_days"], maximum=365
        ),
    )
    reminders = params.reminder_hours
    if list(reminders) != sorted(set(reminders)):
        raise ConfigError("[operations] reminder_hours : valeurs strictement croissantes attendues")
    if reminders[-1] >= params.approval_expiry_hours:
        raise ConfigError("[operations] reminder_hours : un rappel doit précéder l'expiration")
    return params


def _validate_cross(settings: Settings) -> None:
    strategy, data = settings.strategy, settings.data
    needed = max(
        strategy.sma_period,
        strategy.performance_lookback + 1,
        strategy.breakout_period + 1,
        strategy.atr_period + 1,
    )
    if data.warmup_days < needed:
        raise ConfigError(f"[data] warmup_days doit être au moins {needed} (fenêtres de calcul)")


def settings_from_mapping(document: Mapping[str, Any]) -> Settings:
    """Construit et valide les paramètres depuis un dictionnaire (déjà lu depuis le TOML)."""
    present = set(document)
    missing = [name for name in SECTION_NAMES if name not in present]
    unknown = sorted(present - set(SECTION_NAMES))
    if missing:
        raise ConfigError(f"sections manquantes : {', '.join(missing)}")
    if unknown:
        raise ConfigError(f"sections inconnues : {', '.join(unknown)}")
    for name in SECTION_NAMES:
        if not isinstance(document[name], Mapping):
            raise ConfigError(f"[{name}] : section attendue")
    settings = Settings(
        strategy=_parse_strategy(document["strategy"]),
        risk=_parse_risk(document["risk"]),
        costs=_parse_costs(document["costs"]),
        data=_parse_data(document["data"]),
        operations=_parse_operations(document["operations"]),
    )
    _validate_cross(settings)
    return settings


# --- empreinte ----------------------------------------------------------------------------


def _canonical(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, tuple | list):
        return [_canonical(item) for item in value]
    if isinstance(value, dict):
        return {key: _canonical(item) for key, item in value.items()}
    return value


def compute_fingerprint(settings: Settings) -> str:
    """SHA-256 d'une forme canonique : indépendante de la mise en forme du fichier."""
    canonical = json.dumps(
        _canonical(asdict(settings)), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def snapshot_from_mapping(
    document: Mapping[str, Any], *, source: str = "<mapping>"
) -> ConfigSnapshot:
    """Valide un dictionnaire de configuration et calcule son empreinte."""
    settings = settings_from_mapping(document)
    return ConfigSnapshot(
        settings=settings, fingerprint=compute_fingerprint(settings), source=source
    )


def load_config(path: Path) -> ConfigSnapshot:
    """Charge un fichier TOML, le valide strictement et calcule son empreinte."""
    try:
        text = path.read_bytes().decode("utf-8")
    except OSError as error:
        raise ConfigError(f"configuration illisible : {path} ({error})") from error
    except UnicodeDecodeError as error:
        raise ConfigError(f"configuration non UTF-8 : {path}") from error
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"configuration TOML invalide : {error}") from error
    return snapshot_from_mapping(document, source=str(path))
