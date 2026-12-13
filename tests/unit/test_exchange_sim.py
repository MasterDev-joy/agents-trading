"""Simulateur d'exchange : trois trades fictifs calculés à la main, filtres, ordres (18.7 à 18.11).

Les valeurs attendues viennent d'un calcul INDÉPENDANT du code (formules écrites à la main) :
achat au marché, frais sur l'actif reçu, stop sur la quantité nette, gap, stop refusé.
"""

from decimal import Decimal

import pytest

from agent_trading.common.types import Side
from agent_trading.exchange.costs import ExecutionCosts
from agent_trading.exchange.errors import (
    DuplicateClientOrderIdError,
    FilterError,
    InsufficientBalanceError,
    NoReferencePriceError,
    OrderNotCancelableError,
    OrderNotFoundError,
    StopWouldTriggerError,
    UnsupportedOrderTypeError,
)
from agent_trading.exchange.types import Bar, OrderStatus, OrderType
from exchange_helpers import COSTS, make_sim

D = Decimal


def _buy(sim, order_id: str = "buy-1", quantity: str = "0.0060"):  # noqa: ANN001, ANN202
    return sim.place_market_order(order_id, "ETHUSDT", Side.BUY, D(quantity))


# --- trade A : achat, stop touché en cours de journée ---------------------------------------------


def test_trade_a_buy_fills_with_slippage_and_fee_taken_on_the_received_asset() -> None:
    sim = make_sim()
    order = _buy(sim)
    assert order.status is OrderStatus.FILLED
    assert order.average_price == D("2001.00")  # 2000 x 1,0005
    (fill,) = sim.fills("ETHUSDT")
    assert fill.quote_quantity == D("12.006")
    assert (fill.fee, fill.fee_asset) == (D("0.000006"), "ETH")  # 0,1 % de 0,0060 en ETH
    balances = sim.balances()
    assert balances["USDT"].free == D("17.994")
    assert balances["ETH"].free == D("0.005994")  # inférieur à la quantité commandée


def test_trade_a_stop_is_placed_on_the_net_quantity_and_locks_it() -> None:
    sim = make_sim()
    _buy(sim)
    # 0,0060 commandé : le stop sur 0,0060 serait refusé (solde 0,005994) ; net arrondi : 0,0059
    with pytest.raises(InsufficientBalanceError):
        sim.place_stop_order("stop-bad", "ETHUSDT", D("0.0060"), D("1880.00"))
    stop = sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    assert stop.status is OrderStatus.NEW and stop.type is OrderType.STOP_LOSS
    eth = sim.balances()["ETH"]
    assert (eth.free, eth.locked) == (D("0.000094"), D("0.0059"))  # poussière libre


def test_trade_a_stop_touched_during_the_day_fills_at_the_stop_minus_slippage() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    fills = sim.process_bar("ETHUSDT", Bar(D(1990), D(2010), D(1870), D(1950)))
    (fill,) = fills
    assert fill.price == D("1877.18")  # 1880 x 0,9985
    assert fill.quote_quantity == D("11.075362")
    assert (fill.fee, fill.fee_asset) == (D("0.01107537"), "USDT")  # arrondi vers le haut
    assert sim.get_order("ETHUSDT", "stop-1").status is OrderStatus.FILLED
    balances = sim.balances()
    assert balances["USDT"].free == D("29.05828663")  # 17,994 + 11,06428663
    assert (balances["ETH"].free, balances["ETH"].locked) == (D("0.000094"), D(0))
    assert sim.reference_price("ETHUSDT") == D(1950)  # le prix se place sur la clôture


def test_a_stop_not_touched_stays_open_and_locked() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    assert sim.process_bar("ETHUSDT", Bar(D(1990), D(2010), D("1880.01"), D(2000))) == []
    assert [o.client_order_id for o in sim.open_orders("ETHUSDT")] == ["stop-1"]


# --- trade B : gap sous le stop -------------------------------------------------------------------


def test_trade_b_a_gap_below_the_stop_exits_at_the_open_minus_slippage() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    (fill,) = sim.process_bar("ETHUSDT", Bar(D(1850), D(1860), D(1840), D(1855)))
    assert fill.price == D("1847.22")  # 1850 x 0,9985 = 1847,225 -> grille de prix vers le bas
    assert fill.quote_quantity == D("10.898598")
    assert fill.fee == D("0.0108986")
    assert sim.balances()["USDT"].free == D("28.8816994")  # 17,994 + 10,8876994


def test_a_gap_exactly_at_the_stop_triggers_at_the_open() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    (fill,) = sim.process_bar("ETHUSDT", Bar(D(1880), D(1890), D(1870), D(1885)))
    assert fill.price == D("1877.18")  # ouverture = stop : sortie à l'ouverture moins glissement


# --- trade C : stop refusé car déclenché immédiatement --------------------------------------------


def test_trade_c_a_stop_not_below_the_price_is_refused_and_nothing_is_locked() -> None:
    sim = make_sim(reference="2000.00")
    _buy(sim)
    sim.set_reference_price("ETHUSDT", D("1870.00"))  # ouverture déjà sous le stop calculé
    before = sim.balances()
    with pytest.raises(StopWouldTriggerError):
        sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    assert sim.balances() == before
    with pytest.raises(StopWouldTriggerError):  # égalité : refusé aussi
        sim.place_stop_order("stop-2", "ETHUSDT", D("0.0059"), D("1870.00"))


# --- valeur minimale d'un stop : au prix du stop --------------------------------------------------


def test_stop_minimum_value_is_computed_at_the_stop_price_not_the_market_price() -> None:
    sim = make_sim(reference="2000.00")
    sim._free["ETH"] = D("0.0026")  # noqa: SLF001 (poussière préparée pour le test)
    # 0,0026 x 2000 = 5,2 >= 5 au prix du marché, mais 0,0026 x 1900 = 4,94 < 5 au prix du stop
    with pytest.raises(FilterError) as error:
        sim.place_stop_order("stop-1", "ETHUSDT", D("0.0026"), D("1900.00"))
    assert error.value.filter_name == "NOTIONAL"


# --- ordres au marché : vente, filtres, soldes ----------------------------------------------------


def test_market_sell_credits_usdt_net_of_the_fee() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_market_order("sell-1", "ETHUSDT", Side.SELL, D("0.0059"))
    (_, sell) = sim.fills("ETHUSDT")
    assert sell.price == D("1999.00")  # 2000 x 0,9995 = 1999
    assert (sell.fee, sell.fee_asset) == (D("0.0117941"), "USDT")
    assert sim.balances()["USDT"].free == D("17.994") + D("11.7941") - D("0.0117941")


def test_filters_are_enforced_on_market_orders() -> None:
    sim = make_sim()
    with pytest.raises(FilterError):
        _buy(sim, quantity="0.00015")  # hors pas
    with pytest.raises(FilterError) as error:
        _buy(sim, quantity="0.0020")  # 4 USDT < 5
    assert error.value.filter_name == "NOTIONAL"


def test_insufficient_balances() -> None:
    sim = make_sim(usdt="10")
    with pytest.raises(InsufficientBalanceError):
        _buy(sim, quantity="0.0060")  # 12 USDT
    with pytest.raises(InsufficientBalanceError):
        sim.place_market_order("sell-1", "ETHUSDT", Side.SELL, D("0.0060"))  # rien à vendre


def test_no_reference_price_no_execution() -> None:
    sim = make_sim(reference=None)
    with pytest.raises(NoReferencePriceError):
        _buy(sim)


def test_unsupported_order_type_is_refused() -> None:
    from agent_trading.common.clock import ManualClock
    from agent_trading.exchange.sim import SimExchange
    from exchange_helpers import NOW, eth_info

    sim = SimExchange(
        ManualClock(NOW),
        COSTS,
        {"ETHUSDT": eth_info(order_types=frozenset({"MARKET"}))},
        {"ETH": D(1)},
    )
    sim.set_reference_price("ETHUSDT", D(2000))
    with pytest.raises(UnsupportedOrderTypeError):
        sim.place_stop_order("s", "ETHUSDT", D("0.1"), D(1900))


def test_the_number_of_open_stops_is_limited() -> None:
    sim = make_sim()
    sim._free["ETH"] = D("1")  # noqa: SLF001
    for index in range(5):
        sim.place_stop_order(f"s{index}", "ETHUSDT", D("0.01"), D(1900 - index))
    with pytest.raises(FilterError) as error:
        sim.place_stop_order("s5", "ETHUSDT", D("0.01"), D(1800))
    assert error.value.filter_name == "MAX_NUM_ALGO_ORDERS"


# --- identifiants, annulation, remplacement -------------------------------------------------------


def test_a_client_order_id_cannot_be_reused() -> None:
    sim = make_sim()
    _buy(sim)
    with pytest.raises(DuplicateClientOrderIdError):
        _buy(sim)  # même identifiant : jamais deux ordres pour une même intention


def test_orders_are_found_by_client_id_for_reconciliation() -> None:
    sim = make_sim()
    _buy(sim)
    assert sim.get_order("ETHUSDT", "buy-1").status is OrderStatus.FILLED
    with pytest.raises(OrderNotFoundError):
        sim.get_order("ETHUSDT", "inconnu")
    with pytest.raises(OrderNotFoundError):
        sim.get_order("BTCUSDT", "buy-1")  # autre paire


def test_cancel_releases_the_locked_quantity() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    cancelled = sim.cancel_order("ETHUSDT", "stop-1")
    assert cancelled.status is OrderStatus.CANCELED
    eth = sim.balances()["ETH"]
    assert (eth.free, eth.locked) == (D("0.005994"), D(0))
    with pytest.raises(OrderNotCancelableError):
        sim.cancel_order("ETHUSDT", "stop-1")
    with pytest.raises(OrderNotCancelableError):  # un ordre exécuté ne s'annule pas
        sim.cancel_order("ETHUSDT", "buy-1")


def test_cancel_replace_raises_the_stop_without_a_gap() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    result = sim.cancel_replace_stop("ETHUSDT", "stop-1", "stop-2", D("0.0059"), D("1900.00"))
    assert result.fully_replaced
    assert result.new_order is not None and result.new_order.stop_price == D("1900.00")
    assert [o.client_order_id for o in sim.open_orders()] == ["stop-2"]
    assert sim.balances()["ETH"].locked == D("0.0059")


def test_cancel_replace_partial_failure_leaves_the_position_unprotected() -> None:
    sim = make_sim()
    _buy(sim)
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    result = sim.cancel_replace_stop("ETHUSDT", "stop-1", "stop-2", D("0.0059"), D("2100.00"))
    assert not result.fully_replaced  # nouveau stop au-dessus du prix : refusé
    assert result.cancelled is not None and result.new_order is None
    assert result.new_order_error
    assert sim.open_orders() == []  # plus aucune protection : la règle de la section 6 s'applique


def test_cancel_replace_does_not_place_anything_if_the_cancel_fails() -> None:
    sim = make_sim()
    with pytest.raises(OrderNotFoundError):
        sim.cancel_replace_stop("ETHUSDT", "absent", "stop-2", D("0.0059"), D("1900.00"))
    assert sim.open_orders() == []


# --- scénarios de coût ----------------------------------------------------------------------------


def test_stress_costs_double_fees_and_slippage() -> None:
    sim = make_sim(costs=ExecutionCosts(D("0.002"), D("0.001"), D("0.003")))
    order = _buy(sim)
    assert order.average_price == D("2002.00")  # 2000 x 1,001
    (fill,) = sim.fills()
    assert fill.fee == D("0.000012")


def test_same_inputs_give_identical_results() -> None:
    def scenario() -> tuple:  # type: ignore[type-arg]
        sim = make_sim()
        _buy(sim)
        sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
        sim.process_bar("ETHUSDT", Bar(D(1990), D(2010), D(1870), D(1950)))
        return sim.fills(), sim.balances()

    assert scenario() == scenario()


def test_server_time_comes_from_the_injected_clock() -> None:
    from exchange_helpers import NOW

    assert make_sim().server_time() == NOW
