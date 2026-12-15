"""Journée type de bout en bout : signal, risk engine, simulateur, stop, portefeuille, risque."""

from decimal import Decimal

from agent_trading.common.types import Side
from agent_trading.exchange.types import Bar, OrderStatus
from agent_trading.portfolio.ledger import Portfolio
from agent_trading.risk.engine import Verdict
from agent_trading.risk.transitions import end_of_day, register_closed_trade
from agent_trading.strategy.position import initial_stop_plan
from exchange_helpers import make_sim
from risk_helpers import RISK, STRATEGY, active, fresh_risk, make_context, make_engine, make_signal

D = Decimal


def test_a_day_from_signal_to_a_stopped_out_trade() -> None:
    signal = make_signal(exit_level=D(1800))  # ETH : clôture 2000, ATR 60 -> stop à 120
    risk, system = fresh_risk(), active()
    decision = make_engine().evaluate_entry(signal, risk, system, make_context())
    assert decision.verdict is Verdict.HUMAN_APPROVAL_REQUIRED
    intent = decision.intent
    assert intent is not None

    # l'humain approuve ; exécution à l'ouverture de D+1 au prix de référence 2000
    sim = make_sim(usdt="30", reference="2000.00")
    portfolio = Portfolio(D(30), dust_thresholds={"ETHUSDT": D("0.0001")})
    order = sim.place_market_order("buy-1", "ETHUSDT", Side.BUY, intent.quantity)
    assert order.status is OrderStatus.FILLED
    for fill in sim.fills():
        portfolio.apply_fill(fill)

    # premier stop : prix obtenu - 2 x ATR, sur la quantité NETTE pré-validée par le risk engine
    plan = initial_stop_plan(order.average_price, signal.features, STRATEGY)  # type: ignore[arg-type]
    assert plan.level == D("1881.00") and not plan.immediate_exit  # 2001 - 120
    stop = sim.place_stop_order("stop-1", "ETHUSDT", intent.stop_quantity, plan.level)
    assert stop.status is OrderStatus.NEW

    # le stop est touché pendant la journée ; le portefeuille se met à jour
    for fill in sim.process_bar("ETHUSDT", Bar(D(1990), D(2005), D(1875), D(1900))):
        portfolio.apply_fill(fill)
    (trade,) = portfolio.closed_trades
    assert trade.pnl_net < 0

    # clôture : la perte est comptée, le disjoncteur n'est pas atteint
    risk, events = register_closed_trade(RISK, risk, trade.pnl_net, trade.closed_at)
    assert risk.consecutive_losses == 1 and events == ()
    equity = portfolio.equity({"ETHUSDT": D(1900)})
    result = end_of_day(RISK, risk, system, equity, trade.closed_at)
    assert result.system.mode.value == "ACTIF"
    assert D("29") < equity < D("30")
