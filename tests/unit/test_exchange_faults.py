"""Injection de pannes : scénarios rejouables sur le simulateur (spécification 18.10)."""

from decimal import Decimal

import pytest

from agent_trading.common.errors import AmbiguousError, BusinessError, TransientError
from agent_trading.common.types import Side
from agent_trading.exchange.errors import (
    DuplicateClientOrderIdError,
    MaintenanceError,
    RateLimitError,
    RequestTimeoutError,
    ResponseLostError,
)
from agent_trading.exchange.faults import Fault, FaultInjectingExchange, FaultKind
from agent_trading.exchange.types import Bar, OrderStatus
from exchange_helpers import make_sim

D = Decimal
BUY = ("buy-1", "ETHUSDT", Side.BUY, D("0.0060"))


def _wrapped(*faults: Fault) -> FaultInjectingExchange:
    return FaultInjectingExchange(make_sim(), faults)


def test_timeout_after_executes_the_order_but_loses_the_answer() -> None:
    exchange = _wrapped(Fault("place_market_order", 1, FaultKind.TIMEOUT_AFTER))
    with pytest.raises(ResponseLostError) as error:
        exchange.place_market_order(*BUY)
    assert isinstance(error.value, AmbiguousError)
    # la réconciliation par identifiant client retrouve l'ordre exécuté
    assert exchange.get_order("ETHUSDT", "buy-1").status is OrderStatus.FILLED
    # et renvoyer le même identifiant est refusé : jamais deux ordres pour une même intention
    with pytest.raises(DuplicateClientOrderIdError):
        exchange.place_market_order(*BUY)
    assert len(exchange.fills()) == 1


def test_timeout_before_leaves_nothing_executed_and_a_retry_works() -> None:
    exchange = _wrapped(Fault("place_market_order", 1, FaultKind.TIMEOUT_BEFORE))
    with pytest.raises(RequestTimeoutError) as error:
        exchange.place_market_order(*BUY)
    assert isinstance(error.value, TransientError)
    assert exchange.fills() == []
    assert exchange.place_market_order(*BUY).status is OrderStatus.FILLED


def test_rate_limit_then_success() -> None:
    exchange = _wrapped(Fault("balances", 1, FaultKind.RATE_LIMIT))
    with pytest.raises(RateLimitError):
        exchange.balances()
    assert "USDT" in exchange.balances()


def test_maintenance_window_lasts_several_calls() -> None:
    exchange = _wrapped(Fault("balances", 2, FaultKind.MAINTENANCE, duration=3))
    exchange.balances()  # appel 1 : normal
    for _ in range(3):  # appels 2 à 4 : maintenance
        with pytest.raises(MaintenanceError):
            exchange.balances()
    exchange.balances()  # appel 5 : retour à la normale
    assert [call for _, call, _ in exchange.triggered] == [2, 3, 4]


def test_a_rejection_executes_nothing() -> None:
    exchange = _wrapped(Fault("place_market_order", 1, FaultKind.REJECT))
    with pytest.raises(BusinessError, match="rejet simulé"):
        exchange.place_market_order(*BUY)
    assert exchange.fills() == []
    assert exchange.balances()["USDT"].free == D(30)


def test_partial_fill_leaves_a_partially_executed_expired_order() -> None:
    exchange = _wrapped(Fault("place_market_order", 1, FaultKind.PARTIAL_FILL, fraction=D("0.5")))
    order = exchange.place_market_order(*BUY)
    assert order.status is OrderStatus.EXPIRED
    assert order.executed_quantity == D("0.0030")  # moitié de 0,0060
    assert order.quantity == D("0.0060")
    (fill,) = exchange.fills()
    assert fill.quantity == D("0.0030")
    assert exchange.balances()["ETH"].free == D("0.0030") - D("0.000003")  # frais sur l'actif reçu


def test_partial_fill_rounding_to_nothing_executes_zero() -> None:
    exchange = _wrapped(Fault("place_market_order", 1, FaultKind.PARTIAL_FILL, fraction=D("0.01")))
    order = exchange.place_market_order("buy-1", "ETHUSDT", Side.BUY, D("0.0030"))
    assert order.executed_quantity == 0 and order.status is OrderStatus.EXPIRED
    assert exchange.fills() == []


def test_stale_open_orders_replays_the_previous_list() -> None:
    exchange = _wrapped(Fault("open_orders", 2, FaultKind.STALE_OPEN_ORDERS))
    exchange.place_market_order(*BUY)
    exchange.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    assert [o.client_order_id for o in exchange.open_orders()] == ["stop-1"]  # appel 1 : réel
    exchange.cancel_order("ETHUSDT", "stop-1")
    assert [o.client_order_id for o in exchange.open_orders()] == ["stop-1"]  # appel 2 : retardé
    assert exchange.open_orders() == []  # appel 3 : à jour


def test_lost_answer_on_cancel_replace_still_replaced_the_stop() -> None:
    exchange = _wrapped(Fault("cancel_replace_stop", 1, FaultKind.TIMEOUT_AFTER))
    exchange.place_market_order(*BUY)
    exchange.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    with pytest.raises(ResponseLostError):
        exchange.cancel_replace_stop("ETHUSDT", "stop-1", "stop-2", D("0.0059"), D("1900.00"))
    assert [o.client_order_id for o in exchange.open_orders()] == ["stop-2"]


def test_faults_are_replayable_and_logged() -> None:
    def run() -> tuple:  # type: ignore[type-arg]
        exchange = _wrapped(
            Fault("place_market_order", 1, FaultKind.TIMEOUT_AFTER),
            Fault("balances", 1, FaultKind.RATE_LIMIT),
        )
        with pytest.raises(ResponseLostError):
            exchange.place_market_order(*BUY)
        with pytest.raises(RateLimitError):
            exchange.balances()
        return exchange.triggered, exchange.fills(), exchange.balances()

    assert run() == run()


def test_other_methods_are_passed_through_to_the_inner_exchange() -> None:
    exchange = _wrapped()
    exchange.set_reference_price("ETHUSDT", D("1950.00"))
    assert exchange.reference_price("ETHUSDT") == D("1950.00")
    assert exchange.process_bar("ETHUSDT", Bar(D(1950), D(1960), D(1940), D(1955))) == []
    assert exchange.server_time() is not None
