"""Simulateur d'exchange : même contrat que Binance, déterministe (spécification 18.7 à 18.9).

Modèle d'exécution (18.3 et 18.8) :
- Au marché : prix de référence ± glissement, ramené sur la grille de prix dans le sens
  défavorable. Les FRAIS SONT PRÉLEVÉS SUR L'ACTIF REÇU : à l'achat, la quantité reçue est
  inférieure à la quantité commandée ; à la vente, c'est l'USDT reçu qui est réduit.
- Stop (type STOP_LOSS, déclenche un ordre au marché) : il verrouille sa quantité. Si
  l'ouverture de la période est au niveau du stop ou en dessous (gap), sortie à l'ouverture ;
  sinon, si le plus bas touche le stop, sortie au prix du stop ; dans les deux cas moins le
  glissement de stop. Un stop posé dont le prix n'est pas strictement sous le prix de
  référence est refusé (il se déclencherait aussitôt).
- La valeur minimale d'un stop se calcule au prix du stop.
- Le même simulateur sert au backtest (barres journalières) et au paper (barres d'une minute) :
  l'appelant fournit les prix par set_reference_price() et process_bar().
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_UP, Decimal

from agent_trading.common.clock import Clock
from agent_trading.common.errors import BusinessError
from agent_trading.common.types import Fill, Side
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
from agent_trading.exchange.filters import (
    SymbolInfo,
    check_notional,
    check_price,
    check_quantity,
    round_price,
    round_quantity_down,
)
from agent_trading.exchange.types import (
    Balance,
    Bar,
    CancelReplaceResult,
    OrderInfo,
    OrderStatus,
    OrderType,
)

FEE_QUANTUM = Decimal("0.00000001")


def _fee(amount: Decimal, rate: Decimal) -> Decimal:
    """Frais arrondis à 8 décimales vers le haut (hypothèse pessimiste)."""
    return (amount * rate).quantize(FEE_QUANTUM, rounding=ROUND_UP)


@dataclass(slots=True)
class _Order:
    order_id: int
    client_order_id: str
    symbol: str
    side: Side
    type: OrderType
    status: OrderStatus
    quantity: Decimal
    executed_quantity: Decimal
    quote_executed: Decimal
    stop_price: Decimal | None
    created_at: datetime
    updated_at: datetime


class SimExchange:
    """Exchange simulé. Implémente le protocole Exchange."""

    def __init__(
        self,
        clock: Clock,
        costs: ExecutionCosts,
        symbols: Mapping[str, SymbolInfo],
        initial_balances: Mapping[str, Decimal],
    ) -> None:
        self._clock = clock
        self._costs = costs
        self._symbols = dict(symbols)
        assets = {info.quote_asset for info in symbols.values()}
        assets |= {info.base_asset for info in symbols.values()}
        self._free: dict[str, Decimal] = {asset: Decimal(0) for asset in assets}
        self._locked: dict[str, Decimal] = {asset: Decimal(0) for asset in assets}
        for asset, amount in initial_balances.items():
            self._free[asset] = Decimal(amount)
            self._locked.setdefault(asset, Decimal(0))
        self._orders: dict[str, _Order] = {}
        self._fills: list[Fill] = []
        self._reference: dict[str, Decimal] = {}
        self._next_order_id = 1
        self._next_trade_id = 1
        self._next_fill_fraction: Decimal | None = None

    # --- prix ----------------------------------------------------------------------------------

    def set_reference_price(self, symbol: str, price: Decimal) -> None:
        """Prix des ordres au marché : ouverture de la période, ou dernier prix connu."""
        self._info(symbol)
        self._reference[symbol] = price

    def reference_price(self, symbol: str) -> Decimal:
        if symbol not in self._reference:
            raise NoReferencePriceError(f"aucun prix de référence pour {symbol}")
        return self._reference[symbol]

    def set_next_market_fill_fraction(self, fraction: Decimal) -> None:
        """Injection de panne : le prochain ordre au marché n'est exécuté que partiellement."""
        self._next_fill_fraction = fraction

    def process_bar(self, symbol: str, bar: Bar) -> list[Fill]:
        """Déclenche les stops touchés pendant la période, puis place le prix sur la clôture."""
        info = self._info(symbol)
        fills: list[Fill] = []
        stops = [
            order
            for order in self._orders.values()
            if order.symbol == symbol
            and order.type is OrderType.STOP_LOSS
            and order.status is OrderStatus.NEW
        ]
        for order in sorted(stops, key=lambda o: o.order_id):
            assert order.stop_price is not None  # noqa: S101
            if bar.open <= order.stop_price:
                base_price = bar.open  # gap : sortie à l'ouverture
            elif bar.low <= order.stop_price:
                base_price = order.stop_price
            else:
                continue
            price = round_price(info, base_price * (1 - self._costs.stop_slippage), up=False)
            self._locked[info.base_asset] -= order.quantity
            fills.append(self._sell_fill(order, info, order.quantity, price))
            order.status = OrderStatus.FILLED
        self._reference[symbol] = bar.close
        return fills

    # --- lecture --------------------------------------------------------------------------------

    def symbol_info(self, symbol: str) -> SymbolInfo:
        return self._info(symbol)

    def balances(self) -> dict[str, Balance]:
        return {
            asset: Balance(asset, self._free[asset], self._locked[asset])
            for asset in sorted(self._free)
        }

    def server_time(self) -> datetime:
        return self._clock.now()

    def get_order(self, symbol: str, client_order_id: str) -> OrderInfo:
        order = self._orders.get(client_order_id)
        if order is None or order.symbol != symbol:
            raise OrderNotFoundError(f"ordre inconnu : {client_order_id}")
        return self._snapshot(order)

    def open_orders(self, symbol: str | None = None) -> list[OrderInfo]:
        orders = [
            o
            for o in self._orders.values()
            if o.status is OrderStatus.NEW and (symbol is None or o.symbol == symbol)
        ]
        return [self._snapshot(o) for o in sorted(orders, key=lambda o: o.order_id)]

    def fills(self, symbol: str | None = None) -> list[Fill]:
        return [f for f in self._fills if symbol is None or f.symbol == symbol]

    # --- ordres -----------------------------------------------------------------------------------

    def place_market_order(
        self, client_order_id: str, symbol: str, side: Side, quantity: Decimal
    ) -> OrderInfo:
        info = self._info(symbol)
        self._require_new_id(client_order_id)
        check_quantity(info, quantity)
        reference = self.reference_price(symbol)
        check_notional(info, reference, quantity, market=True)
        if side is Side.BUY:
            price = round_price(info, reference * (1 + self._costs.market_slippage), up=True)
            if self._free[info.quote_asset] < price * quantity:
                raise InsufficientBalanceError(f"solde {info.quote_asset} insuffisant")
        else:
            price = round_price(info, reference * (1 - self._costs.market_slippage), up=False)
            if self._free[info.base_asset] < quantity:
                raise InsufficientBalanceError(f"solde {info.base_asset} insuffisant")

        executed = quantity
        if self._next_fill_fraction is not None:  # panne injectée : exécution partielle
            executed = round_quantity_down(info, quantity * self._next_fill_fraction)
            self._next_fill_fraction = None
        order = self._new_order(client_order_id, symbol, side, OrderType.MARKET, quantity, None)
        if executed > 0:
            if side is Side.BUY:
                self._buy_fill(order, info, executed, price)
            else:
                self._sell_fill(order, info, executed, price, from_locked=False)
        order.status = OrderStatus.FILLED if executed == quantity else OrderStatus.EXPIRED
        return self._snapshot(order)

    def place_stop_order(
        self, client_order_id: str, symbol: str, quantity: Decimal, stop_price: Decimal
    ) -> OrderInfo:
        info = self._info(symbol)
        self._require_new_id(client_order_id)
        if info.order_types and OrderType.STOP_LOSS.value not in info.order_types:
            raise UnsupportedOrderTypeError(f"STOP_LOSS non autorisé sur {symbol}")
        check_quantity(info, quantity)
        check_price(info, stop_price)
        check_notional(info, stop_price, quantity, market=False)  # valeur au prix du stop
        if stop_price >= self.reference_price(symbol):
            raise StopWouldTriggerError(
                f"stop {stop_price} non inférieur au prix {self.reference_price(symbol)}"
            )
        open_stops = [o for o in self.open_orders(symbol) if o.type is OrderType.STOP_LOSS]
        if len(open_stops) >= info.max_algo_orders:
            raise FilterError("MAX_NUM_ALGO_ORDERS", "trop d'ordres stop ouverts")
        if self._free[info.base_asset] < quantity:
            raise InsufficientBalanceError(f"solde {info.base_asset} insuffisant")
        self._free[info.base_asset] -= quantity
        self._locked[info.base_asset] += quantity
        order = self._new_order(
            client_order_id, symbol, Side.SELL, OrderType.STOP_LOSS, quantity, stop_price
        )
        return self._snapshot(order)

    def cancel_order(self, symbol: str, client_order_id: str) -> OrderInfo:
        order = self._orders.get(client_order_id)
        if order is None or order.symbol != symbol:
            raise OrderNotFoundError(f"ordre inconnu : {client_order_id}")
        if order.status is not OrderStatus.NEW:
            raise OrderNotCancelableError(f"ordre {client_order_id} déjà {order.status.value}")
        info = self._info(symbol)
        self._locked[info.base_asset] -= order.quantity
        self._free[info.base_asset] += order.quantity
        order.status = OrderStatus.CANCELED
        order.updated_at = self._clock.now()
        return self._snapshot(order)

    def cancel_replace_stop(
        self,
        symbol: str,
        cancel_client_order_id: str,
        new_client_order_id: str,
        quantity: Decimal,
        stop_price: Decimal,
    ) -> CancelReplaceResult:
        """Annule puis remplace. Si l'annulation échoue, rien n'est posé (erreur levée).

        Si le nouvel ordre est refusé après l'annulation : réussite partielle, la position
        n'est plus protégée (l'appelant doit réagir, section 6).
        """
        cancelled = self.cancel_order(symbol, cancel_client_order_id)
        try:
            new_order = self.place_stop_order(new_client_order_id, symbol, quantity, stop_price)
        except BusinessError as error:
            return CancelReplaceResult(cancelled, None, str(error))
        return CancelReplaceResult(cancelled, new_order, None)

    # --- interne ----------------------------------------------------------------------------------

    def _info(self, symbol: str) -> SymbolInfo:
        if symbol not in self._symbols:
            raise OrderNotFoundError(f"paire inconnue : {symbol}")
        return self._symbols[symbol]

    def _require_new_id(self, client_order_id: str) -> None:
        if client_order_id in self._orders:
            raise DuplicateClientOrderIdError(f"identifiant déjà utilisé : {client_order_id}")

    def _new_order(  # noqa: PLR0913
        self,
        client_order_id: str,
        symbol: str,
        side: Side,
        order_type: OrderType,
        quantity: Decimal,
        stop_price: Decimal | None,
    ) -> _Order:
        now = self._clock.now()
        order = _Order(
            self._next_order_id, client_order_id, symbol, side, order_type,
            OrderStatus.NEW, quantity, Decimal(0), Decimal(0), stop_price, now, now,
        )  # fmt: skip
        self._next_order_id += 1
        self._orders[client_order_id] = order
        return order

    def _record_fill(  # noqa: PLR0913
        self, order: _Order, quantity: Decimal, price: Decimal, fee: Decimal, fee_asset: str
    ) -> Fill:
        quote = quantity * price
        now = self._clock.now()
        fill = Fill(
            self._next_trade_id, order.order_id, order.client_order_id, order.symbol, order.side,
            price, quantity, quote, fee, fee_asset, now,
        )  # fmt: skip
        self._next_trade_id += 1
        self._fills.append(fill)
        order.executed_quantity += quantity
        order.quote_executed += quote
        order.updated_at = now
        return fill

    def _buy_fill(self, order: _Order, info: SymbolInfo, quantity: Decimal, price: Decimal) -> Fill:
        fee = _fee(quantity, self._costs.fee_rate)  # frais en actif de base : actif reçu
        self._free[info.quote_asset] -= quantity * price
        self._free[info.base_asset] += quantity - fee
        return self._record_fill(order, quantity, price, fee, info.base_asset)

    def _sell_fill(
        self,
        order: _Order,
        info: SymbolInfo,
        quantity: Decimal,
        price: Decimal,
        *,
        from_locked: bool = True,
    ) -> Fill:
        proceeds = quantity * price
        fee = _fee(proceeds, self._costs.fee_rate)  # frais en USDT : actif reçu
        if not from_locked:
            self._free[info.base_asset] -= quantity
        self._free[info.quote_asset] += proceeds - fee
        return self._record_fill(order, quantity, price, fee, info.quote_asset)

    @staticmethod
    def _snapshot(order: _Order) -> OrderInfo:
        return OrderInfo(
            order.order_id, order.client_order_id, order.symbol, order.side, order.type,
            order.status, order.quantity, order.executed_quantity, order.quote_executed,
            order.stop_price, order.created_at, order.updated_at,
        )  # fmt: skip
