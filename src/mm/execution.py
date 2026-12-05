"""Atomic simulated execution, decimal accounting and emergency liquidation."""

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from threading import RLock

from mm.types import (
    Side,
    Fill,
    Quote,
    PortfolioState,
)


def decimal_value(value: float) -> Decimal:
    return Decimal(str(value))


@dataclass(frozen=True, slots=True)
class ExecutionConfig:

    initial_cash: float = 10000.0
    max_inventory: float = 10.0
    fee_rate: float = 0.0001

    def __post_init__(self) -> None:

        if (
            not isfinite(self.initial_cash)
            or self.initial_cash <= 0
        ):
            raise ValueError("Invalid initial cash")

        if (
            not isfinite(self.max_inventory)
            or self.max_inventory <= 0
        ):
            raise ValueError("Invalid inventory limit")

        if (
            not isfinite(self.fee_rate)
            or not 0 <= self.fee_rate < 1
        ):
            raise ValueError("Invalid fee rate")


@dataclass(frozen=True, slots=True)
class ExecutionStats:

    fill_count: int
    buy_count: int
    sell_count: int

    traded_quantity: float
    traded_notional: float
    total_fees: float

    cash: float
    inventory: float


@dataclass(frozen=True, slots=True)
class ActiveOrder:

    order_id: int
    timestamp: float
    quote: Quote


class ExecutionEngine:
    """Thread-safe execution with atomic fills and liquidation."""

    def __init__(
        self,
        config: ExecutionConfig | None = None,
    ) -> None:

        self.config = config or ExecutionConfig()
        self._lock = RLock()

        self._cash = decimal_value(
            self.config.initial_cash
        )

        self._inventory = Decimal("0")
        self._total_fees = Decimal("0")
        self._traded_quantity = Decimal("0")
        self._traded_notional = Decimal("0")

        self._fill_count = 0
        self._buy_count = 0
        self._sell_count = 0

        self._active: ActiveOrder | None = None
        self._next_order_id = 1

        self._last_timestamp: float | None = None

    def _check_timestamp(
        self,
        timestamp: float,
    ) -> None:

        if not isfinite(timestamp) or timestamp < 0:
            raise ValueError("Invalid timestamp")

        if (
            self._last_timestamp is not None
            and timestamp < self._last_timestamp
        ):
            raise ValueError(
                "Out-of-order execution event"
            )

    @property
    def portfolio(self) -> PortfolioState:

        with self._lock:

            return PortfolioState(
                cash=float(self._cash),
                inventory=float(self._inventory),
            )

    @property
    def active_order(self) -> ActiveOrder | None:

        with self._lock:
            return self._active

    def replace_quote(
        self,
        quote: Quote | None,
        timestamp: float,
    ) -> ActiveOrder | None:

        with self._lock:

            self._check_timestamp(timestamp)

            if quote is not None:

                if not isinstance(quote, Quote):
                    raise TypeError("Expected Quote")

                limit = decimal_value(
                    self.config.max_inventory
                )

                bid_qty = decimal_value(
                    quote.bid_quantity
                )

                ask_qty = decimal_value(
                    quote.ask_quantity
                )

                if self._inventory + bid_qty > limit:
                    raise ValueError(
                        "Unsafe buy quantity"
                    )

                if self._inventory - ask_qty < -limit:
                    raise ValueError(
                        "Unsafe sell quantity"
                    )

                if bid_qty == 0 and ask_qty == 0:
                    quote = None

            if quote is None:

                self._active = None
                self._last_timestamp = timestamp

                return None

            order = ActiveOrder(
                order_id=self._next_order_id,
                timestamp=timestamp,
                quote=quote,
            )

            self._active = order
            self._next_order_id += 1
            self._last_timestamp = timestamp

            return order

    def cancel_all(
        self,
        timestamp: float,
    ) -> None:

        self.replace_quote(None, timestamp)

    def execute(
        self,
        order_id: int,
        side: Side,
        quantity: float,
        timestamp: float,
    ) -> Fill | None:

        if not isinstance(side, Side):
            raise TypeError("Expected Side")

        if not isfinite(quantity) or quantity <= 0:
            raise ValueError("Invalid fill quantity")

        with self._lock:

            self._check_timestamp(timestamp)

            order = self._active

            # Reject stale or cancelled orders.
            if (
                order is None
                or order.order_id != order_id
            ):
                return None

            quote = order.quote

            bid_remaining = decimal_value(
                quote.bid_quantity
            )

            ask_remaining = decimal_value(
                quote.ask_quantity
            )

            requested = decimal_value(quantity)

            if side == Side.BUY:

                available = bid_remaining
                price = decimal_value(quote.bid)
                direction = Decimal("1")

            else:

                available = ask_remaining
                price = decimal_value(quote.ask)
                direction = Decimal("-1")

            # Prevent overfilling.
            filled = min(requested, available)

            if filled <= 0:
                return None

            notional = price * filled

            fee = notional * decimal_value(
                self.config.fee_rate
            )

            new_inventory = (
                self._inventory
                + direction * filled
            )

            new_cash = (
                self._cash
                - direction * notional
                - fee
            )

            limit = decimal_value(
                self.config.max_inventory
            )

            if abs(new_inventory) > limit:
                raise RuntimeError(
                    "Inventory invariant violation"
                )

            # Prepare remaining order quantities.
            if side == Side.BUY:
                bid_remaining -= filled
            else:
                ask_remaining -= filled

            fill = Fill(
                timestamp=timestamp,
                side=side,
                price=float(price),
                quantity=float(filled),
                fee=float(fee),
            )

            if (
                bid_remaining == 0
                and ask_remaining == 0
            ):

                next_active = None

            else:

                remaining_quote = Quote(
                    bid=quote.bid,
                    ask=quote.ask,
                    bid_quantity=float(bid_remaining),
                    ask_quantity=float(ask_remaining),
                )

                next_active = ActiveOrder(
                    order_id=order.order_id,
                    timestamp=order.timestamp,
                    quote=remaining_quote,
                )

            # Atomic state commit.
            self._cash = new_cash
            self._inventory = new_inventory
            self._active = next_active

            self._total_fees += fee
            self._traded_quantity += filled
            self._traded_notional += notional

            self._fill_count += 1

            if side == Side.BUY:
                self._buy_count += 1
            else:
                self._sell_count += 1

            self._last_timestamp = timestamp

            return fill

    def liquidate(
        self,
        bid: float,
        ask: float,
        timestamp: float,
    ) -> Fill | None:
        """Cancel active orders and flatten inventory atomically.

        Long inventory is sold at the executable bid.
        Short inventory is covered at the executable ask.

        Simulation assumption:
        Sufficient liquidity exists at the quoted price.
        """

        if (
            not isfinite(bid)
            or not isfinite(ask)
            or bid <= 0
            or ask <= bid
        ):
            raise ValueError(
                "Invalid liquidation market prices"
            )

        with self._lock:

            self._check_timestamp(timestamp)

            # Already flat: no unnecessary transaction.
            if self._inventory == 0:

                self._active = None
                self._last_timestamp = timestamp

                return None

            quantity = abs(self._inventory)

            # Close long inventory at market bid.
            if self._inventory > 0:

                side = Side.SELL
                price = decimal_value(bid)
                direction = Decimal("-1")

            # Cover short inventory at market ask.
            else:

                side = Side.BUY
                price = decimal_value(ask)
                direction = Decimal("1")

            notional = price * quantity

            fee = notional * decimal_value(
                self.config.fee_rate
            )

            new_cash = (
                self._cash
                - direction * notional
                - fee
            )

            new_inventory = (
                self._inventory
                + direction * quantity
            )

            if new_inventory != 0:
                raise RuntimeError(
                    "Liquidation failed to flatten inventory"
                )

            # Prepare the fill before changing state.
            fill = Fill(
                timestamp=timestamp,
                side=side,
                price=float(price),
                quantity=float(quantity),
                fee=float(fee),
            )

            # Atomic liquidation commit.
            self._active = None
            self._cash = new_cash
            self._inventory = new_inventory

            self._total_fees += fee
            self._traded_quantity += quantity
            self._traded_notional += notional

            self._fill_count += 1

            if side == Side.BUY:
                self._buy_count += 1
            else:
                self._sell_count += 1

            self._last_timestamp = timestamp

            return fill

    def equity(self, mid_price: float) -> float:

        if not isfinite(mid_price) or mid_price <= 0:
            raise ValueError("Invalid mid price")

        with self._lock:

            value = (
                self._cash
                + self._inventory
                * decimal_value(mid_price)
            )

            return float(value)

    def pnl(self, mid_price: float) -> float:

        if not isfinite(mid_price) or mid_price <= 0:
            raise ValueError("Invalid mid price")

        with self._lock:

            value = (
                self._cash
                + self._inventory
                * decimal_value(mid_price)
                - decimal_value(
                    self.config.initial_cash
                )
            )

            return float(value)

    def stats(self) -> ExecutionStats:

        with self._lock:

            return ExecutionStats(
                fill_count=self._fill_count,
                buy_count=self._buy_count,
                sell_count=self._sell_count,

                traded_quantity=float(
                    self._traded_quantity
                ),

                traded_notional=float(
                    self._traded_notional
                ),

                total_fees=float(
                    self._total_fees
                ),

                cash=float(self._cash),
                inventory=float(self._inventory),
            )
