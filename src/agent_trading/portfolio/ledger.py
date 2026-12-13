"""Portefeuille et comptabilité (spécification 18.9 et 19.3).

Le registre se nourrit uniquement des exécutions (Fill) : même code en simulation et en réel.
Conventions :
- Les frais sont pris sur l'actif reçu : à l'achat la quantité détenue est la quantité nette.
- PnL d'un trade = USDT net reçu à la vente - USDT dépensé à l'achat (frais et glissement
  inclus). La poussière restante (quantité sous le minimum vendable) n'entre pas dans le PnL ;
  elle est suivie à part et valorisée dans le capital.
- Capital = USDT + valeur de marché des positions et de la poussière, à un prix donné.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from agent_trading.common.errors import BusinessError
from agent_trading.common.types import Fill, Side

ZERO = Decimal(0)


class PortfolioError(BusinessError):
    """Exécution incohérente avec l'état du portefeuille (vente sans position, par exemple)."""


@dataclass(frozen=True, slots=True)
class Position:
    """Position ouverte sur un symbole."""

    symbol: str
    quantity: Decimal  # quantité nette détenue (frais déduits)
    cost: Decimal  # USDT dépensé à l'achat
    opened_at: datetime


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    """Trade terminé : de la première exécution d'achat à la vente de la position."""

    symbol: str
    opened_at: datetime
    closed_at: datetime
    quantity: Decimal  # quantité nette achetée
    cost: Decimal  # USDT dépensé
    proceeds: Decimal  # USDT net reçu (frais de vente déduits)
    pnl_net: Decimal
    fees_usdt: Decimal  # valeur de tous les frais payés, en USDT
    dust_quantity: Decimal


@dataclass(frozen=True, slots=True)
class EquitySnapshot:
    """Capital à un instant donné (entité EquitySnapshot, spécification 5)."""

    day: date
    usdt: Decimal
    positions_value: Decimal
    equity: Decimal
    peak: Decimal
    drawdown: Decimal


@dataclass(slots=True)
class _Open:
    symbol: str
    quantity: Decimal
    cost: Decimal
    proceeds: Decimal
    fees_usdt: Decimal
    opened_at: datetime
    bought_quantity: Decimal


class Portfolio:
    """Registre des soldes, positions, trades clos et capital."""

    def __init__(
        self,
        initial_usdt: Decimal,
        *,
        quote_asset: str = "USDT",
        dust_thresholds: Mapping[str, Decimal] | None = None,
    ) -> None:
        if initial_usdt <= 0:
            raise ValueError("le capital initial doit être strictement positif")
        self._quote = quote_asset
        self._dust_thresholds = dict(dust_thresholds or {})
        self.usdt = initial_usdt
        self.initial_usdt = initial_usdt
        self._open: dict[str, _Open] = {}
        self.dust: dict[str, Decimal] = {}
        self.closed_trades: list[ClosedTrade] = []
        self.peak = initial_usdt
        self.fees_usdt_total = ZERO

    # --- exécutions ----------------------------------------------------------------------------

    def apply_fill(self, fill: Fill) -> None:
        if fill.side is Side.BUY:
            self._buy(fill)
        else:
            self._sell(fill)

    def _buy(self, fill: Fill) -> None:
        fee_in_quote = fill.fee_asset == self._quote
        net_quantity = fill.quantity if fee_in_quote else fill.quantity - fill.fee
        cost = fill.quote_quantity + (fill.fee if fee_in_quote else ZERO)
        fee_value = fill.fee if fee_in_quote else fill.fee * fill.price
        self.usdt -= cost
        position = self._open.get(fill.symbol)
        if position is None:
            position = _Open(fill.symbol, ZERO, ZERO, ZERO, ZERO, fill.time, ZERO)
            self._open[fill.symbol] = position
        position.quantity += net_quantity
        position.bought_quantity += net_quantity
        position.cost += cost
        position.fees_usdt += fee_value
        self.fees_usdt_total += fee_value

    def _sell(self, fill: Fill) -> None:
        position = self._open.get(fill.symbol)
        if position is None or fill.quantity > position.quantity:
            raise PortfolioError(f"vente de {fill.quantity} {fill.symbol} supérieure à la position")
        fee_in_quote = fill.fee_asset == self._quote
        net_proceeds = fill.quote_quantity - (fill.fee if fee_in_quote else ZERO)
        fee_value = fill.fee if fee_in_quote else fill.fee * fill.price
        self.usdt += net_proceeds
        position.quantity -= fill.quantity
        position.proceeds += net_proceeds
        position.fees_usdt += fee_value
        self.fees_usdt_total += fee_value
        if (
            position.quantity < self._dust_thresholds.get(fill.symbol, ZERO)
            or position.quantity == 0
        ):
            self._close(position, fill.time)

    def _close(self, position: _Open, closed_at: datetime) -> None:
        dust = position.quantity
        if dust > 0:
            self.dust[position.symbol] = self.dust.get(position.symbol, ZERO) + dust
        self.closed_trades.append(
            ClosedTrade(
                symbol=position.symbol,
                opened_at=position.opened_at,
                closed_at=closed_at,
                quantity=position.bought_quantity,
                cost=position.cost,
                proceeds=position.proceeds,
                pnl_net=position.proceeds - position.cost,
                fees_usdt=position.fees_usdt,
                dust_quantity=dust,
            )
        )
        del self._open[position.symbol]

    # --- lecture ---------------------------------------------------------------------------------

    def position(self, symbol: str) -> Position | None:
        position = self._open.get(symbol)
        if position is None:
            return None
        return Position(position.symbol, position.quantity, position.cost, position.opened_at)

    def positions(self) -> list[Position]:
        return [p for s in sorted(self._open) if (p := self.position(s)) is not None]

    def realized_pnl(self) -> Decimal:
        return sum((t.pnl_net for t in self.closed_trades), ZERO)

    def equity(self, prices: Mapping[str, Decimal]) -> Decimal:
        """USDT + valeur de marché des positions et de la poussière aux prix donnés."""
        return self.usdt + self.holdings_value(prices)

    def holdings_value(self, prices: Mapping[str, Decimal]) -> Decimal:
        value = ZERO
        symbols = set(self._open) | {s for s, q in self.dust.items() if q > 0}
        for symbol in sorted(symbols):
            if symbol not in prices:
                raise ValueError(f"prix manquant pour valoriser {symbol}")
            held = self._open[symbol].quantity if symbol in self._open else ZERO
            value += (held + self.dust.get(symbol, ZERO)) * prices[symbol]
        return value

    def expected_balances(self) -> dict[str, Decimal]:
        """Soldes totaux attendus par actif (pour comparer avec l'exchange)."""
        balances: dict[str, Decimal] = {self._quote: self.usdt}
        symbols = set(self._open) | set(self.dust)
        for symbol in symbols:
            asset = symbol.removesuffix(self._quote)
            held = self._open[symbol].quantity if symbol in self._open else ZERO
            balances[asset] = balances.get(asset, ZERO) + held + self.dust.get(symbol, ZERO)
        return balances

    # --- capital et drawdown ----------------------------------------------------------------------

    def snapshot(self, day: date, prices: Mapping[str, Decimal]) -> EquitySnapshot:
        """Instantané quotidien : met à jour le plus haut et calcule le drawdown."""
        holdings = self.holdings_value(prices)
        equity = self.usdt + holdings
        self.peak = max(self.peak, equity)
        return EquitySnapshot(
            day=day,
            usdt=self.usdt,
            positions_value=holdings,
            equity=equity,
            peak=self.peak,
            drawdown=1 - equity / self.peak,
        )

    def reset_reference(self, equity: Decimal) -> None:
        """Nouveau point de référence (reprise après disjoncteur, revue humaine faite)."""
        self.peak = equity


def balance_differences(
    portfolio: Portfolio, exchange_totals: Mapping[str, Decimal]
) -> dict[str, Decimal]:
    """Écarts (exchange - registre) par actif, non nuls seulement : base de la réconciliation."""
    expected = portfolio.expected_balances()
    differences: dict[str, Decimal] = {}
    for asset in sorted(set(expected) | set(exchange_totals)):
        gap = exchange_totals.get(asset, ZERO) - expected.get(asset, ZERO)
        if gap != 0:
            differences[asset] = gap
    return differences
