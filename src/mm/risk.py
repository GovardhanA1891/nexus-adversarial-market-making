"""Pre-trade risk controls and emergency halt."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from math import isfinite
from threading import RLock

from mm.strategy import QuoteIntent
from mm.types import MarketSnapshot, PortfolioState, Quote


@dataclass(frozen=True, slots=True)
class RiskConfig:
    max_inventory: float = 10.0
    max_order_quantity: float = 1.0
    max_drawdown: float = 25.0
    max_order_notional: float = 500.0

    tick_size: float = 0.01
    quantity_step: float = 0.001

    def __post_init__(self) -> None:

        for name in (
            "max_inventory",
            "max_order_quantity",
            "max_drawdown",
            "max_order_notional",
            "tick_size",
            "quantity_step",
        ):
            value = getattr(self, name)

            if not isfinite(value) or value <= 0:
                raise ValueError(f"Invalid {name}")

        if self.quantity_step > self.max_order_quantity:
            raise ValueError("Invalid quantity step")


@dataclass(frozen=True, slots=True)
class RiskDecision:
    quote: Quote | None
    halted: bool
    reason: str
    equity: float
    drawdown: float


def round_down(value: float, step: float) -> float:

    number = Decimal(str(value))
    increment = Decimal(str(step))

    units = (number / increment).to_integral_value(
        rounding=ROUND_FLOOR
    )

    return float(units * increment)


def round_up(value: float, step: float) -> float:

    number = Decimal(str(value))
    increment = Decimal(str(step))

    units = (number / increment).to_integral_value(
        rounding=ROUND_CEILING
    )

    return float(units * increment)


class RiskManager:
    """Validates quotes before execution."""

    def __init__(
        self,
        config: RiskConfig | None = None,
    ) -> None:

        self.config = config or RiskConfig()

        self._lock = RLock()
        self._peak_equity: float | None = None
        self._halted = False
        self._halt_reason = ""

    @property
    def halted(self) -> bool:

        with self._lock:
            return self._halted

    def halt(self, reason: str = "Manual halt") -> None:

        with self._lock:

            if not self._halted:
                self._halted = True
                self._halt_reason = reason

    def validate(
        self,
        intent: QuoteIntent,
        market: MarketSnapshot,
        portfolio: PortfolioState,
    ) -> RiskDecision:

        with self._lock:

            cfg = self.config

            equity = portfolio.equity(
                market.mid_price
            )

            if not isfinite(equity):

                self.halt("Non-finite equity")

                return RiskDecision(
                    quote=None,
                    halted=True,
                    reason=self._halt_reason,
                    equity=equity,
                    drawdown=float("inf"),
                )

            if self._peak_equity is None:
                self._peak_equity = equity

            self._peak_equity = max(
                self._peak_equity,
                equity,
            )

            drawdown = self._peak_equity - equity

            def reject(reason: str) -> RiskDecision:

                return RiskDecision(
                    quote=None,
                    halted=self._halted,
                    reason=reason,
                    equity=equity,
                    drawdown=drawdown,
                )

            # Persistent emergency halt.
            if self._halted:
                return reject(self._halt_reason)

            # Drawdown protection.
            if drawdown >= cfg.max_drawdown:

                self.halt("Maximum drawdown exceeded")

                return reject(self._halt_reason)

            # Existing inventory violation.
            if abs(portfolio.inventory) > cfg.max_inventory:

                self.halt("Inventory limit exceeded")

                return reject(self._halt_reason)

            values = (
                intent.bid_price,
                intent.ask_price,
                intent.bid_quantity,
                intent.ask_quantity,
            )

            if not all(isfinite(v) for v in values):
                return reject("Non-finite quote intent")

            if (
                intent.bid_price <= 0
                or intent.ask_price <= 0
                or intent.bid_price >= intent.ask_price
                or intent.bid_quantity < 0
                or intent.ask_quantity < 0
            ):
                return reject("Invalid quote intent")

            # Keep both sides passive.
            bid = round_down(
                min(
                    intent.bid_price,
                    market.ask - cfg.tick_size,
                ),
                cfg.tick_size,
            )

            ask = round_up(
                max(
                    intent.ask_price,
                    market.bid + cfg.tick_size,
                ),
                cfg.tick_size,
            )

            if bid <= 0 or ask <= 0 or bid >= ask:
                return reject("Invalid rounded prices")

            if bid >= market.ask or ask <= market.bid:
                return reject("Market-crossing quote")

            # Maximum inventory after a potential fill.
            buy_capacity = max(
                0.0,
                cfg.max_inventory - portfolio.inventory,
            )

            sell_capacity = max(
                0.0,
                cfg.max_inventory + portfolio.inventory,
            )

            bid_quantity = round_down(
                min(
                    intent.bid_quantity,
                    cfg.max_order_quantity,
                    buy_capacity,
                    cfg.max_order_notional / bid,
                ),
                cfg.quantity_step,
            )

            ask_quantity = round_down(
                min(
                    intent.ask_quantity,
                    cfg.max_order_quantity,
                    sell_capacity,
                    cfg.max_order_notional / ask,
                ),
                cfg.quantity_step,
            )

            # Recheck final rounded quantities.
            if (
                portfolio.inventory + bid_quantity
                > cfg.max_inventory
            ):
                bid_quantity = 0.0

            if (
                portfolio.inventory - ask_quantity
                < -cfg.max_inventory
            ):
                ask_quantity = 0.0

            if bid_quantity * bid > cfg.max_order_notional:
                bid_quantity = 0.0

            if ask_quantity * ask > cfg.max_order_notional:
                ask_quantity = 0.0

            if bid_quantity == 0 and ask_quantity == 0:
                return reject("No safe order capacity")

            quote = Quote(
                bid=bid,
                ask=ask,
                bid_quantity=bid_quantity,
                ask_quantity=ask_quantity,
            )

            return RiskDecision(
                quote=quote,
                halted=False,
                reason="Approved",
                equity=equity,
                drawdown=drawdown,
            )
