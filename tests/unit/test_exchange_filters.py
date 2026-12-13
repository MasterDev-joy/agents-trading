"""Filtres d'une paire : lecture du format Binance, contrôles, arrondis (18.7 et P0)."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from agent_trading.common.errors import ConfigError
from agent_trading.exchange.errors import FilterError
from agent_trading.exchange.filters import (
    check_notional,
    check_price,
    check_quantity,
    load_symbol_info_file,
    round_price,
    round_quantity_down,
    symbol_info_from_exchange_info,
)
from exchange_helpers import eth_info, exchange_info_payload

INFO = eth_info()


def test_parse_the_binance_exchange_info_format() -> None:
    info = symbol_info_from_exchange_info(exchange_info_payload(), "BTCUSDT")
    assert (info.base_asset, info.quote_asset) == ("BTC", "USDT")
    assert info.tick_size == Decimal("0.01")
    assert (info.min_qty, info.step_size, info.max_qty) == (
        Decimal("0.00001"),
        Decimal("0.00001"),
        Decimal(9000),
    )
    assert info.min_notional == Decimal(5)
    assert info.apply_min_to_market is True
    assert info.max_algo_orders == 5
    assert "STOP_LOSS" in info.order_types


def test_the_legacy_min_notional_filter_is_understood() -> None:
    info = symbol_info_from_exchange_info(exchange_info_payload(old_notional=True), "BTCUSDT")
    assert info.min_notional == Decimal(5)
    assert info.apply_min_to_market is False


@pytest.mark.parametrize("missing", ["PRICE_FILTER", "LOT_SIZE", "NOTIONAL"])
def test_a_missing_filter_is_refused(missing: str) -> None:
    payload = exchange_info_payload()
    filters = payload["symbols"][0]["filters"]
    payload["symbols"][0]["filters"] = [f for f in filters if f["filterType"] != missing]
    with pytest.raises(ConfigError, match="absent"):
        symbol_info_from_exchange_info(payload, "BTCUSDT")


def test_an_unknown_symbol_is_refused() -> None:
    with pytest.raises(ConfigError, match="absente"):
        symbol_info_from_exchange_info(exchange_info_payload(), "DOGEUSDT")


def test_load_from_a_saved_file(tmp_path: Path) -> None:
    path = tmp_path / "BTCUSDT.json"
    path.write_text(json.dumps(exchange_info_payload()), encoding="utf-8")
    assert load_symbol_info_file(path, "BTCUSDT").symbol == "BTCUSDT"
    with pytest.raises(ConfigError, match="illisible"):
        load_symbol_info_file(tmp_path / "absent.json", "BTCUSDT")


@pytest.mark.parametrize(
    "quantity",
    ["0", "-1", "0.00009", "0.00015", "9000.0001"],  # nulle, négative, sous min, hors pas, sur max
)
def test_invalid_quantities_are_refused(quantity: str) -> None:
    with pytest.raises(FilterError) as error:
        check_quantity(INFO, Decimal(quantity))
    assert error.value.filter_name == "LOT_SIZE"


def test_valid_quantities() -> None:
    for quantity in ("0.0001", "0.0060", "1.2345", "9000"):
        check_quantity(INFO, Decimal(quantity))


def test_price_filter() -> None:
    check_price(INFO, Decimal("1877.18"))
    with pytest.raises(FilterError, match="pas"):
        check_price(INFO, Decimal("1877.185"))
    with pytest.raises(FilterError, match="bornes"):
        check_price(INFO, Decimal("0.001"))


def test_notional_applies_to_market_orders_only_when_configured() -> None:
    with pytest.raises(FilterError, match="NOTIONAL"):
        check_notional(INFO, Decimal(2000), Decimal("0.0020"), market=True)  # 4 < 5
    lenient = eth_info(apply_min_to_market=False)
    check_notional(lenient, Decimal(2000), Decimal("0.0020"), market=True)  # ignoré au marché
    with pytest.raises(FilterError):
        check_notional(
            lenient, Decimal(2000), Decimal("0.0020"), market=False
        )  # mais pas pour un stop


def test_price_rounding_goes_in_the_requested_direction() -> None:
    assert round_price(INFO, Decimal("2001.001"), up=True) == Decimal("2001.01")
    assert round_price(INFO, Decimal("2001.009"), up=False) == Decimal("2001.00")
    assert round_price(INFO, Decimal("2001.00"), up=True) == Decimal("2001.00")


def test_quantity_rounding_goes_down_on_the_step_grid() -> None:
    assert round_quantity_down(INFO, Decimal("0.005994")) == Decimal("0.0059")
    assert round_quantity_down(INFO, Decimal("0.0060")) == Decimal("0.0060")
    assert round_quantity_down(INFO, Decimal("0.00009")) == Decimal(0)  # sous le minimum
