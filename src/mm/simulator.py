"""Reproducible synthetic market and adversarial execution simulator."""

from collections import deque
from dataclasses import dataclass, field
from math import exp, sqrt, isfinite
from random import Random
from statistics import mean, pstdev
from time import perf_counter_ns

from mm.agent import AgentConfig, MarketMakingAgent
from mm.execution import ExecutionConfig, ExecutionEngine
from mm.types import MarketSnapshot, Trade, Side, Fill


SCENARIOS = (
    "normal",
    "volatile",
    "uptrend",
    "downtrend",
    "crash",
    "adversarial",
    "regime_shift",
)


@dataclass(frozen=True, slots=True)
class SimulationConfig:

    scenario: str = "normal"
    steps: int = 5000
    seed: int = 42

    initial_price: float = 100.0
    initial_cash: float = 10000.0

    fee_rate: float = 0.0001
    fill_sensitivity: float = 12.0
    markout_horizon: int = 5

    def __post_init__(self) -> None:

        if self.scenario not in SCENARIOS:
            raise ValueError("Unknown market scenario")

        if not isinstance(self.steps, int) or self.steps < 2:
            raise ValueError("Steps must be at least two")

        if not isinstance(self.seed, int):
            raise ValueError("Seed must be an integer")

        for name in (
            "initial_price",
            "initial_cash",
            "fill_sensitivity",
        ):

            value = getattr(self, name)

            if not isfinite(value) or value <= 0:
                raise ValueError(f"Invalid {name}")

        if self.initial_price < 1:
            raise ValueError(
                "Initial price must be at least one"
            )

        if (
            not isfinite(self.fee_rate)
            or not 0 <= self.fee_rate < 1
        ):
            raise ValueError("Invalid fee rate")

        if (
            not isinstance(self.markout_horizon, int)
            or self.markout_horizon < 1
        ):
            raise ValueError("Invalid markout horizon")


@dataclass(frozen=True, slots=True)
class MarketEvent:

    snapshot: MarketSnapshot
    trade: Trade
    next_mid: float

    informed: bool
    fill_uniform: float
    quantity: float


@dataclass(frozen=True, slots=True)
class SimulationResult:

    scenario: str
    seed: int
    steps: int

    pnl: float
    gross_pnl: float
    final_equity: float

    sharpe: float
    max_drawdown: float
    max_abs_inventory: float

    fill_count: int
    buy_count: int
    sell_count: int

    total_fees: float
    final_inventory: float

    mean_markout: float
    mean_toxicity: float

    mean_latency_us: float
    p50_latency_us: float
    p95_latency_us: float
    p99_latency_us: float

    halted: bool
    halt_reason: str

    invariant_violations: int

    equity_curve: tuple[float, ...] = field(
        repr=False
    )

    liquidation_count: int = 0
    liquidation_quantity: float = 0.0
    liquidation_fees: float = 0.0
    liquidation_pending: bool = False


def percentile(
    values: list[float],
    probability: float,
) -> float:

    if not values:
        return 0.0

    ordered = sorted(values)

    position = probability * (len(ordered) - 1)

    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)

    fraction = position - lower

    return (
        ordered[lower]
        + fraction
        * (ordered[upper] - ordered[lower])
    )


class SyntheticMarket:
    """Generates a reproducible exogenous market path."""

    def __init__(self, config: SimulationConfig):

        self.config = config
        self.rng = Random(config.seed)

    def _parameters(
        self,
        step: int,
    ) -> tuple[float, float, float]:

        scenario = self.config.scenario

        # Drift, volatility, informed-trader probability.

        if scenario == "normal":
            return 0.0, 0.025, 0.0

        if scenario == "volatile":
            return 0.0, 0.15, 0.10

        if scenario == "uptrend":
            return 0.012, 0.035, 0.10

        if scenario == "downtrend":
            return -0.012, 0.035, 0.10

        if scenario == "crash":
            return 0.0, 0.04, 0.20

        if scenario == "adversarial":
            return 0.0, 0.10, 0.70

        phase = step * 4 // self.config.steps

        regimes = (
            (0.0, 0.025, 0.0),
            (0.015, 0.08, 0.25),
            (-0.025, 0.15, 0.65),
            (0.0, 0.04, 0.10),
        )

        return regimes[min(phase, 3)]

    def events(self):

        cfg = self.config
        rng = self.rng

        mid = cfg.initial_price
        previous_side = Side.BUY

        for step in range(cfg.steps):

            drift, volatility, informed_probability = (
                self._parameters(step)
            )

            spread = max(
                0.02,
                0.08
                + 0.5 * volatility
                + rng.uniform(-0.02, 0.02),
            )

            bid = max(
                0.01,
                round(mid - spread / 2, 2),
            )

            ask = max(
                round(bid + 0.01, 2),
                round(mid + spread / 2, 2),
            )

            bid_size = rng.uniform(5.0, 50.0)
            ask_size = rng.uniform(5.0, 50.0)

            # Observable liquidity reflects previous flow.
            if previous_side == Side.BUY:
                bid_size *= 1.3
            else:
                ask_size *= 1.3

            snapshot = MarketSnapshot(
                timestamp=float(step),
                bid=bid,
                ask=ask,
                bid_size=bid_size,
                ask_size=ask_size,
            )

            change = (
                drift
                + rng.gauss(0.0, volatility)
            )

            if (
                cfg.scenario == "crash"
                and step == cfg.steps // 2
            ):
                change -= 8.0

            next_mid = max(
                1.0,
                mid + change,
            )

            informed = (
                rng.random()
                < informed_probability
            )

            # Future price information belongs only
            # to the simulated informed trader.
            if informed:

                side = (
                    Side.BUY
                    if next_mid > mid
                    else Side.SELL
                )

            else:

                side = (
                    Side.BUY
                    if rng.random() < 0.5
                    else Side.SELL
                )

            quantity = round(
                rng.uniform(0.1, 1.5),
                3,
            )

            trade = Trade(
                timestamp=float(step),
                price=(
                    ask
                    if side == Side.BUY
                    else bid
                ),
                quantity=quantity,
                side=side,
            )

            yield MarketEvent(
                snapshot=snapshot,
                trade=trade,
                next_mid=next_mid,
                informed=informed,
                fill_uniform=rng.random(),
                quantity=quantity,
            )

            previous_side = side
            mid = next_mid


class MarketSimulator:
    """Market simulation with emergency inventory liquidation."""

    def __init__(
        self,
        config: SimulationConfig | None = None,
        agent_config: AgentConfig | None = None,
    ):

        self.config = config or SimulationConfig()
        self.agent_config = agent_config or AgentConfig()

    def run(self) -> SimulationResult:

        cfg = self.config
        risk = self.agent_config.risk

        agent = MarketMakingAgent(
            self.agent_config
        )

        execution = ExecutionEngine(
            ExecutionConfig(
                initial_cash=cfg.initial_cash,
                max_inventory=risk.max_inventory,
                fee_rate=cfg.fee_rate,
            )
        )

        market = SyntheticMarket(cfg)

        pending_markouts: deque[
            tuple[int, Fill]
        ] = deque()

        markouts: list[float] = []
        latencies: list[float] = []
        toxicity_scores: list[float] = []

        equity_curve = [cfg.initial_cash]

        peak_equity = cfg.initial_cash
        max_drawdown = 0.0
        max_abs_inventory = 0.0

        violations = 0
        halt_reason = ""

        liquidation_count = 0
        liquidation_quantity = 0.0
        liquidation_fees = 0.0

        final_mid = cfg.initial_price

        def flatten_inventory(
            snapshot: MarketSnapshot,
        ) -> None:

            nonlocal liquidation_count
            nonlocal liquidation_quantity
            nonlocal liquidation_fees
            nonlocal violations

            # Liquidation uses only currently observed
            # executable bid and ask prices.
            fill = execution.liquidate(
                bid=snapshot.bid,
                ask=snapshot.ask,
                timestamp=snapshot.timestamp,
            )

            if fill is not None:

                liquidation_count += 1
                liquidation_quantity += fill.quantity
                liquidation_fees += fill.fee

            # Verify successful liquidation.
            if execution.portfolio.inventory != 0.0:
                violations += 1

            if execution.active_order is not None:
                violations += 1

        def record_equity(
            equity: float,
        ) -> None:

            nonlocal peak_equity
            nonlocal max_drawdown

            peak_equity = max(
                peak_equity,
                equity,
            )

            max_drawdown = max(
                max_drawdown,
                peak_equity - equity,
            )

        for step, event in enumerate(market.events()):

            snapshot = event.snapshot
            timestamp = snapshot.timestamp
            mid = snapshot.mid_price

            # If the previous price movement triggered
            # the kill switch, liquidate at this newly
            # observable market snapshot.
            if agent.halted:

                record_equity(
                    execution.equity(mid)
                )

                flatten_inventory(snapshot)

                record_equity(
                    execution.equity(mid)
                )

            # Deliver only matured maker-fill markouts.
            while (
                pending_markouts
                and pending_markouts[0][0] <= step
            ):

                _, old_fill = pending_markouts.popleft()

                agent.on_markout(
                    old_fill,
                    mid,
                    timestamp,
                )

                direction = (
                    1.0
                    if old_fill.side == Side.BUY
                    else -1.0
                )

                markouts.append(
                    direction * (mid - old_fill.price)
                )

            # Check risk using the currently observed
            # market price before submitting a quote.
            current_equity = execution.equity(mid)

            record_equity(current_equity)

            if (
                not agent.halted
                and peak_equity - current_equity
                >= risk.max_drawdown
            ):

                halt_reason = "Maximum drawdown exceeded"

                agent.emergency_stop(halt_reason)

                flatten_inventory(snapshot)

                record_equity(
                    execution.equity(mid)
                )

            # Agent quotes before observing the incoming
            # aggressor trade or next market price.
            start = perf_counter_ns()

            decision = agent.on_market(
                snapshot,
                execution.portfolio,
            )

            latencies.append(
                (perf_counter_ns() - start) / 1000.0
            )

            toxicity_scores.append(
                decision.toxicity.score
            )

            quote = decision.quote

            if decision.halted:

                if not halt_reason:
                    halt_reason = decision.risk.reason

                flatten_inventory(snapshot)

                record_equity(
                    execution.equity(mid)
                )

            elif quote is None:

                execution.cancel_all(timestamp)

            else:

                # Independently verify quote invariants.
                inventory = execution.portfolio.inventory

                valid = (
                    0 < quote.bid < quote.ask

                    and quote.bid < snapshot.ask
                    and quote.ask > snapshot.bid

                    and 0 <= quote.bid_quantity
                    <= risk.max_order_quantity

                    and 0 <= quote.ask_quantity
                    <= risk.max_order_quantity

                    and inventory + quote.bid_quantity
                    <= risk.max_inventory + 1e-9

                    and inventory - quote.ask_quantity
                    >= -risk.max_inventory - 1e-9

                    and quote.bid * quote.bid_quantity
                    <= risk.max_order_notional + 1e-9

                    and quote.ask * quote.ask_quantity
                    <= risk.max_order_notional + 1e-9
                )

                if not valid:

                    violations += 1

                    halt_reason = (
                        "Simulator invariant violation"
                    )

                    agent.emergency_stop(halt_reason)

                    flatten_inventory(snapshot)

                    record_equity(
                        execution.equity(mid)
                    )

                else:

                    order = execution.replace_quote(
                        quote,
                        timestamp,
                    )

                    # Incoming BUY hits our SELL quote.
                    # Incoming SELL hits our BUY quote.
                    if event.trade.side == Side.BUY:

                        maker_side = Side.SELL

                        distance = max(
                            0.0,
                            quote.ask - mid,
                        )

                        adverse = (
                            event.next_mid > quote.ask
                        )

                    else:

                        maker_side = Side.BUY

                        distance = max(
                            0.0,
                            mid - quote.bid,
                        )

                        adverse = (
                            event.next_mid < quote.bid
                        )

                    if event.informed:

                        # Informed traders execute only
                        # when the quote offers an edge.
                        probability = (
                            1.0 if adverse else 0.0
                        )

                    else:

                        probability = (
                            0.65
                            * exp(
                                -cfg.fill_sensitivity
                                * distance
                            )
                        )

                    if (
                        order is not None
                        and event.fill_uniform < probability
                    ):

                        fill = execution.execute(
                            order.order_id,
                            maker_side,
                            event.quantity,
                            timestamp,
                        )

                        if fill is not None:

                            pending_markouts.append(
                                (
                                    step
                                    + cfg.markout_horizon,
                                    fill,
                                )
                            )

            # Current trade becomes observable only
            # after this step's quoting decision.
            agent.on_trade(event.trade)

            inventory = execution.portfolio.inventory

            max_abs_inventory = max(
                max_abs_inventory,
                abs(inventory),
            )

            if (
                abs(inventory)
                > risk.max_inventory + 1e-9
            ):

                violations += 1

                halt_reason = (
                    "Post-fill inventory violation"
                )

                agent.emergency_stop(halt_reason)

                # Cancel immediately. Wait for the next
                # observable snapshot to liquidate.
                execution.cancel_all(timestamp)

            # Verify that no quote survives a halt.
            if (
                agent.halted
                and execution.active_order is not None
            ):

                violations += 1
                execution.cancel_all(timestamp)

            # Price movement occurs after quoting
            # and simulated execution.
            final_mid = event.next_mid

            equity = execution.equity(final_mid)

            equity_curve.append(equity)

            record_equity(equity)

            # End-of-step risk monitoring.
            if (
                not agent.halted
                and peak_equity - equity
                >= risk.max_drawdown
            ):

                halt_reason = (
                    "Maximum drawdown exceeded"
                )

                agent.emergency_stop(halt_reason)

                execution.cancel_all(timestamp)

                # Do not liquidate using the old quote.
                # The next iteration supplies a fresh
                # observable market snapshot.

        # End-of-episode order cancellation.
        execution.cancel_all(float(cfg.steps))

        stats = execution.stats()

        # If a halt occurs on the final step, there
        # is no subsequent executable market snapshot.
        # Report residual exposure rather than invent
        # a liquidation price.
        liquidation_pending = (
            agent.halted
            and stats.inventory != 0.0
        )

        pnl = execution.pnl(final_mid)

        changes = [
            current - previous
            for previous, current in zip(
                equity_curve,
                equity_curve[1:],
            )
        ]

        deviation = pstdev(changes)

        # Episode-scaled PnL Sharpe, not annualized.
        sharpe = (
            sqrt(len(changes))
            * mean(changes)
            / deviation
            if deviation > 0
            else 0.0
        )

        return SimulationResult(
            scenario=cfg.scenario,
            seed=cfg.seed,
            steps=cfg.steps,

            pnl=pnl,
            gross_pnl=pnl + stats.total_fees,
            final_equity=execution.equity(final_mid),

            sharpe=sharpe,
            max_drawdown=max_drawdown,
            max_abs_inventory=max_abs_inventory,

            fill_count=stats.fill_count,
            buy_count=stats.buy_count,
            sell_count=stats.sell_count,

            total_fees=stats.total_fees,
            final_inventory=stats.inventory,

            mean_markout=(
                mean(markouts)
                if markouts else 0.0
            ),

            mean_toxicity=mean(toxicity_scores),

            mean_latency_us=mean(latencies),

            p50_latency_us=percentile(
                latencies, 0.50
            ),

            p95_latency_us=percentile(
                latencies, 0.95
            ),

            p99_latency_us=percentile(
                latencies, 0.99
            ),

            halted=agent.halted,
            halt_reason=halt_reason,

            invariant_violations=violations,

            equity_curve=tuple(equity_curve),

            liquidation_count=liquidation_count,
            liquidation_quantity=liquidation_quantity,
            liquidation_fees=liquidation_fees,
            liquidation_pending=liquidation_pending,
        )
