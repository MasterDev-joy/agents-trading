"""Dimensionnement et pré-validation du stop (spécification 17.5 et 18.3), calculs à la main."""

import random
from decimal import Decimal

import pytest

from agent_trading.common.types import Side
from agent_trading.risk.sizing import size_entry
from exchange_helpers import make_sim
from risk_helpers import COSTS, RISK, eth_info

D = Decimal


def _size(equity: str = "30", price: str = "2000", distance: str = "120", **info: object):  # noqa: ANN202
    return size_entry(
        equity=D(equity),
        reference_price=D(price),
        stop_distance=D(distance),
        info=eth_info(**info),
        risk=RISK,
        fee_rate=COSTS.fee_rate,
    )


def test_specification_example_the_position_cap_binds() -> None:
    result = _size()  # capital 30, prix 2000, ATR 60 -> distance 120
    assert result.ok
    assert result.risk_quantity == D("0.0075")  # 0,90 $ / 120
    assert result.cap_quantity == D("0.006")  # 12 $ / 2000
    assert result.quantity == D("0.0060")
    assert result.notional == D("12.0000")
    assert result.stop_reference == D("1880.00")
    assert result.stop_quantity == D("0.0059")  # 0,005994 net, arrondi au pas
    assert result.risk_amount == D("0.7200")


def test_when_the_risk_binds_the_quantity_follows_the_stop_distance() -> None:
    result = _size(distance="240")  # ATR 120 : risque 0,90 / 240 = 0,00375 -> 0,0037
    assert result.ok
    assert result.quantity == D("0.0037")
    assert result.risk_amount == D("0.8880")
    assert result.stop_reference == D("1760.00")
    assert result.stop_quantity == D("0.0036")


def test_a_quantity_below_the_minimum_value_is_refused() -> None:
    result = _size(distance="600")  # 0,0015 x 2000 = 3 < 5
    assert not result.ok and "valeur minimale" in result.reason


def test_the_stop_is_prevalidated_at_the_stop_price_before_the_entry() -> None:
    # entrée valide (0,0026 x 2000 = 5,2) mais net 0,0025 x 1940 = 4,85 < 5 au prix du stop
    result = _size(equity="13", distance="60")
    assert not result.ok
    assert "stop non plaçable" in result.reason
    assert result.stop_quantity == D("0.0025")


def test_a_valid_entry_notional_does_not_guarantee_a_valid_stop() -> None:
    # 0,0030 x 2000 = 6 >= 5, mais net 0,0029 x 1700 = 4,93 < 5 au prix du stop
    result = _size(distance="300")
    assert not result.ok and "stop non plaçable" in result.reason


def test_zero_quantity_after_rounding() -> None:
    result = _size(equity="0.1")  # plafond 0,00002 : sous le minimum de 0,0001
    assert not result.ok and "nulle" in result.reason


def test_a_stop_distance_larger_than_the_price_is_refused() -> None:
    result = _size(equity="3000", distance="2500")
    assert not result.ok and "stop non positif" in result.reason


def test_the_maximum_quantity_is_respected() -> None:
    result = _size(equity="30000", max_qty=D("0.004"))
    assert result.ok and result.quantity == D("0.0040")


def test_entry_minimum_value_can_be_disabled_for_market_orders_but_not_the_stop() -> None:
    lenient = _size(distance="600", apply_min_to_market=False)
    assert not lenient.ok and "stop non plaçable" in lenient.reason  # le stop reste contrôlé


@pytest.mark.parametrize(
    ("equity", "price", "distance"), [("0", "2000", "120"), ("30", "0", "120"), ("30", "2000", "0")]
)
def test_non_positive_inputs_are_refused(equity: str, price: str, distance: str) -> None:
    assert not _size(equity=equity, price=price, distance=distance).ok


def test_a_valid_sizing_is_always_executable_on_the_exchange() -> None:
    """Propriété : si la taille est valide, l'achat ET son stop sont acceptés par l'exchange."""
    rng = random.Random(11)
    accepted = 0
    for index in range(300):
        equity = D(rng.randint(10, 500))
        price = D(rng.randint(1000, 4000))
        distance = D(rng.randint(20, 800))
        result = size_entry(
            equity=equity, reference_price=price, stop_distance=distance, info=eth_info(),
            risk=RISK, fee_rate=COSTS.fee_rate,
        )  # fmt: skip
        if not result.ok:
            continue
        sim = make_sim(usdt=str(equity), reference=str(price))
        sim.place_market_order(f"b{index}", "ETHUSDT", Side.BUY, result.quantity)
        sim.place_stop_order(f"s{index}", "ETHUSDT", result.stop_quantity, result.stop_reference)
        accepted += 1
    assert accepted > 50  # le test a réellement exercé des cas valides
