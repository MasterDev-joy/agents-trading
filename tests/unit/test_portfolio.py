"""Portefeuille : comptabilité nette de frais, poussière, capital, drawdown (18.9 et 19.3)."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from agent_trading.common.types import Fill, Side
from agent_trading.exchange.types import Bar
from agent_trading.portfolio.ledger import Portfolio, PortfolioError, balance_differences
from exchange_helpers import make_sim

D = Decimal
T0 = datetime(2026, 12, 13, tzinfo=UTC)


def _fill(side: Side, quantity: str, price: str, *, fee: str = "0", fee_asset: str = "USDT", n=1):  # noqa: ANN001, ANN202
    quantity_d, price_d = D(quantity), D(price)
    return Fill(n, n, f"o{n}", "ETHUSDT", side, price_d, quantity_d, quantity_d * price_d,
                D(fee), fee_asset, T0)  # fmt: skip


def _run_trade_a():  # noqa: ANN202
    """Trade A du simulateur : achat, stop sur la quantité nette, stop touché."""
    sim = make_sim()
    sim.place_market_order("buy-1", "ETHUSDT", Side.BUY, D("0.0060"))
    sim.place_stop_order("stop-1", "ETHUSDT", D("0.0059"), D("1880.00"))
    sim.process_bar("ETHUSDT", Bar(D(1990), D(2010), D(1870), D(1950)))
    portfolio = Portfolio(D(30), dust_thresholds={"ETHUSDT": D("0.0001")})
    for fill in sim.fills():
        portfolio.apply_fill(fill)
    return sim, portfolio


def test_trade_a_pnl_is_net_of_all_fees_and_slippage() -> None:
    _, portfolio = _run_trade_a()
    (trade,) = portfolio.closed_trades
    assert trade.cost == D("12.006")
    assert trade.proceeds == D("11.06428663")
    assert trade.pnl_net == D("-0.94171337")  # USDT net reçu - USDT dépensé
    assert trade.quantity == D("0.005994")  # quantité nette achetée
    assert trade.dust_quantity == D("0.000094")
    assert trade.fees_usdt == D("0.012006") + D("0.01107537")  # frais d'achat en ETH valorisés
    assert portfolio.usdt == D("29.05828663")
    assert portfolio.position("ETHUSDT") is None


def test_dust_is_tracked_apart_and_valued_in_the_equity() -> None:
    _, portfolio = _run_trade_a()
    assert portfolio.dust == {"ETHUSDT": D("0.000094")}
    equity = portfolio.equity({"ETHUSDT": D("1877.18")})
    assert equity == D("29.23474155")  # 29,05828663 + 0,000094 x 1877,18


def test_sum_of_trade_pnls_matches_the_equity_change_up_to_the_dust() -> None:
    _, portfolio = _run_trade_a()
    prices = {"ETHUSDT": D("1877.18")}
    dust_value = portfolio.dust["ETHUSDT"] * prices["ETHUSDT"]
    assert portfolio.realized_pnl() + dust_value == portfolio.equity(prices) - D(30)


def test_the_ledger_agrees_with_the_exchange_balances() -> None:
    sim, portfolio = _run_trade_a()
    totals = {asset: balance.total for asset, balance in sim.balances().items()}
    assert balance_differences(portfolio, totals) == {}


def test_balance_differences_reveal_an_unexplained_gap() -> None:
    sim, portfolio = _run_trade_a()
    totals = {asset: balance.total for asset, balance in sim.balances().items()}
    totals["USDT"] += D("1.5")  # dépôt non expliqué
    assert balance_differences(portfolio, totals) == {"USDT": D("1.5")}


def test_open_position_is_valued_at_the_net_quantity() -> None:
    sim = make_sim()
    sim.place_market_order("buy-1", "ETHUSDT", Side.BUY, D("0.0060"))
    portfolio = Portfolio(D(30))
    for fill in sim.fills():
        portfolio.apply_fill(fill)
    (position,) = portfolio.positions()
    assert (position.quantity, position.cost) == (D("0.005994"), D("12.006"))
    assert portfolio.equity({"ETHUSDT": D(2000)}) == D("17.994") + D("0.005994") * 2000
    assert portfolio.closed_trades == []


def test_partial_sells_close_the_trade_only_when_the_position_is_gone() -> None:
    portfolio = Portfolio(D(1000))
    portfolio.apply_fill(_fill(Side.BUY, "1", "100", n=1))
    portfolio.apply_fill(_fill(Side.SELL, "0.4", "110", n=2))
    assert portfolio.closed_trades == []
    assert portfolio.position("ETHUSDT").quantity == D("0.6")  # type: ignore[union-attr]
    portfolio.apply_fill(_fill(Side.SELL, "0.6", "90", n=3))
    (trade,) = portfolio.closed_trades
    assert trade.pnl_net == D("44") + D("54") - D("100")  # = -2


def test_fees_paid_in_usdt_on_a_buy_are_part_of_the_cost() -> None:
    portfolio = Portfolio(D(1000))
    portfolio.apply_fill(_fill(Side.BUY, "1", "100", fee="0.1", fee_asset="USDT", n=1))
    assert portfolio.usdt == D("899.9")
    assert portfolio.position("ETHUSDT").cost == D("100.1")  # type: ignore[union-attr]
    assert portfolio.position("ETHUSDT").quantity == D(1)  # type: ignore[union-attr]


def test_selling_more_than_held_or_without_a_position_is_refused() -> None:
    portfolio = Portfolio(D(1000))
    with pytest.raises(PortfolioError):
        portfolio.apply_fill(_fill(Side.SELL, "1", "100", n=1))
    portfolio.apply_fill(_fill(Side.BUY, "1", "100", n=2))
    with pytest.raises(PortfolioError):
        portfolio.apply_fill(_fill(Side.SELL, "1.1", "100", n=3))


def test_without_a_dust_threshold_a_trade_closes_only_at_exactly_zero() -> None:
    portfolio = Portfolio(D(1000))
    portfolio.apply_fill(_fill(Side.BUY, "1", "100", n=1))
    portfolio.apply_fill(_fill(Side.SELL, "0.9999", "100", n=2))
    assert portfolio.closed_trades == []
    portfolio.apply_fill(_fill(Side.SELL, "0.0001", "100", n=3))
    assert len(portfolio.closed_trades) == 1


def test_missing_price_to_value_a_holding_is_an_error() -> None:
    portfolio = Portfolio(D(1000))
    portfolio.apply_fill(_fill(Side.BUY, "1", "100", n=1))
    with pytest.raises(ValueError, match="prix manquant"):
        portfolio.equity({})


def test_initial_capital_must_be_positive() -> None:
    with pytest.raises(ValueError, match="strictement positif"):
        Portfolio(D(0))


# --- capital quotidien, plus haut, drawdown -------------------------------------------------------


def test_snapshots_track_the_peak_and_the_drawdown() -> None:
    portfolio = Portfolio(D(1000))
    portfolio.apply_fill(_fill(Side.BUY, "5", "100", n=1))  # 500 USDT en position
    up = portfolio.snapshot(date(2026, 12, 14), {"ETHUSDT": D(120)})  # 500 + 600 = 1100
    assert (up.equity, up.peak, up.drawdown) == (D(1100), D(1100), D(0))
    down = portfolio.snapshot(date(2026, 12, 15), {"ETHUSDT": D(99)})  # 500 + 495 = 995
    assert down.peak == D(1100)
    assert down.drawdown == 1 - D(995) / D(1100)
    assert down.usdt == D(500) and down.positions_value == D(495)


def test_the_peak_never_decreases_and_a_reset_sets_a_new_reference() -> None:
    portfolio = Portfolio(D(1000))
    portfolio.apply_fill(_fill(Side.BUY, "5", "100", n=1))
    portfolio.snapshot(date(2026, 12, 14), {"ETHUSDT": D(120)})
    low = portfolio.snapshot(date(2026, 12, 15), {"ETHUSDT": D(20)})  # 600 : drawdown de 45,45 %
    assert low.peak == D(1100) and low.drawdown > D("0.45")
    portfolio.reset_reference(low.equity)  # reprise après disjoncteur, revue humaine faite
    after = portfolio.snapshot(date(2026, 12, 16), {"ETHUSDT": D(20)})
    assert (after.peak, after.drawdown) == (D(600), D(0))
