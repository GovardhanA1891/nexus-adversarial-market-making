
"""Interactive adversarial market-making arena.

All strategies observe the same synthetic market events.
Future price information is used only by the simulated exchange,
never by the market-making agents.
"""

from __future__ import annotations

import math
import random
import threading

from collections import deque
from dataclasses import asdict, dataclass

from mm.agent import MarketMakingAgent
from mm.benchmark import MODELS
from mm.execution import ExecutionConfig, ExecutionEngine
from mm.types import Fill, MarketSnapshot, Side, Trade


ATTACKS = {
    "normal": {
        "drift": 0.0,
        "volatility": 0.025,
        "informed": 0.0,
        "liquidity": 1.0,
    },
    "toxic_flow": {
        "drift": 0.0,
        "volatility": 0.10,
        "informed": 0.85,
        "liquidity": 1.0,
    },
    "volatility_shock": {
        "drift": 0.0,
        "volatility": 0.30,
        "informed": 0.35,
        "liquidity": 0.7,
    },
    "liquidity_drought": {
        "drift": 0.0,
        "volatility": 0.12,
        "informed": 0.30,
        "liquidity": 0.10,
    },
    "uptrend": {
        "drift": 0.025,
        "volatility": 0.04,
        "informed": 0.20,
        "liquidity": 1.0,
    },
    "downtrend": {
        "drift": -0.025,
        "volatility": 0.04,
        "informed": 0.20,
        "liquidity": 1.0,
    },
    "flash_crash": {
        "drift": 0.0,
        "volatility": 0.15,
        "informed": 0.70,
        "liquidity": 0.30,
    },
}


@dataclass(frozen=True, slots=True)
class ArenaConfig:
    seed: int = 42
    initial_price: float = 100.0
    initial_cash: float = 10000.0
    fee_rate: float = 0.0001
    markout_horizon: int = 5
    fill_sensitivity: float = 12.0
    history_limit: int = 1000

    def __post_init__(self):
        if type(self.seed) is not int:
            raise ValueError("seed must be an integer")

        for name in (
            "initial_price",
            "initial_cash",
            "fill_sensitivity",
        ):
            value = getattr(self, name)

            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive")

        if self.initial_price < 1:
            raise ValueError("initial_price must be >= 1")

        if not math.isfinite(self.fee_rate):
            raise ValueError("fee_rate must be finite")

        if not 0 <= self.fee_rate < 1:
            raise ValueError("Invalid fee rate")

        if (
            type(self.markout_horizon) is not int
            or self.markout_horizon < 1
        ):
            raise ValueError("Invalid markout horizon")

        if (
            type(self.history_limit) is not int
            or self.history_limit < 10
        ):
            raise ValueError("Invalid history limit")


class ArenaTrader:
    """Independent strategy, portfolio and execution state."""

    def __init__(self, name, config):
        self.name = name
        self.config = config
        self.agent_config = MODELS[name]

        self.agent = MarketMakingAgent(
            self.agent_config
        )

        self.execution = ExecutionEngine(
            ExecutionConfig(
                initial_cash=config.initial_cash,
                max_inventory=(
                    self.agent_config.risk.max_inventory
                ),
                fee_rate=config.fee_rate,
            )
        )

        self.pending_markouts = deque()

        self.trades = deque(
            maxlen=config.history_limit
        )

        self.equity_history = deque(
            [config.initial_cash],
            maxlen=config.history_limit,
        )

        self.peak_equity = config.initial_cash
        self.max_drawdown = 0.0
        self.violations = 0
        self.liquidation_count = 0
        self.halt_reason = ""

        self.last_decision = None
        self.last_fill = None

    def record_equity(self, mid):
        equity = self.execution.equity(mid)

        self.peak_equity = max(
            self.peak_equity,
            equity,
        )

        self.max_drawdown = max(
            self.max_drawdown,
            self.peak_equity - equity,
        )

        return equity

    def record_fill(self, fill, kind):
        transaction = {
            "timestamp": fill.timestamp,
            "side": fill.side.value,
            "price": fill.price,
            "quantity": fill.quantity,
            "fee": fill.fee,
            "kind": kind,
        }

        self.trades.append(transaction)
        self.last_fill = transaction

    def flatten(self, snapshot):
        fill = self.execution.liquidate(
            bid=snapshot.bid,
            ask=snapshot.ask,
            timestamp=snapshot.timestamp,
        )

        if fill is not None:
            self.liquidation_count += 1
            self.record_fill(fill, "liquidation")

        if (
            self.execution.portfolio.inventory != 0
            or self.execution.active_order is not None
        ):
            self.violations += 1

    def stop(self, reason, timestamp):
        if not self.halt_reason:
            self.halt_reason = reason

        self.agent.emergency_stop(reason)

        self.execution.cancel_all(timestamp)

    def validate_quote(self, quote, snapshot):
        cfg = self.agent_config.risk
        inventory = self.execution.portfolio.inventory
        tolerance = 1e-9

        return (
            0 < quote.bid < quote.ask
            and quote.bid < snapshot.ask
            and quote.ask > snapshot.bid
            and 0 <= quote.bid_quantity
            <= cfg.max_order_quantity
            and 0 <= quote.ask_quantity
            <= cfg.max_order_quantity
            and inventory + quote.bid_quantity
            <= cfg.max_inventory + tolerance
            and inventory - quote.ask_quantity
            >= -cfg.max_inventory - tolerance
            and quote.bid * quote.bid_quantity
            <= cfg.max_order_notional + tolerance
            and quote.ask * quote.ask_quantity
            <= cfg.max_order_notional + tolerance
        )

    def process_event(
        self,
        snapshot,
        trade,
        next_mid,
        informed,
        fill_uniform,
        liquidity,
    ):
        self.last_fill = None

        timestamp = snapshot.timestamp
        mid = snapshot.mid_price
        risk = self.agent_config.risk

        # Deliver only markouts whose observation
        # horizon has already elapsed.
        while self.pending_markouts:
            due, fill = self.pending_markouts[0]

            if due > timestamp:
                break

            self.pending_markouts.popleft()

            self.agent.on_markout(
                fill,
                mid,
                timestamp,
            )

        current_equity = self.record_equity(mid)

        if (
            not self.agent.halted
            and self.peak_equity - current_equity
            >= risk.max_drawdown
        ):
            self.stop(
                "Maximum drawdown exceeded",
                timestamp,
            )

        # A halted agent may only flatten exposure.
        if self.agent.halted:
            self.flatten(snapshot)
            self.record_equity(mid)

        decision = self.agent.on_market(
            snapshot,
            self.execution.portfolio,
        )

        self.last_decision = decision

        if decision.halted:
            self.stop(
                decision.risk.reason,
                timestamp,
            )

            self.flatten(snapshot)
            self.record_equity(mid)

        elif decision.quote is None:
            self.execution.cancel_all(timestamp)

        else:
            quote = decision.quote

            if not self.validate_quote(
                quote,
                snapshot,
            ):
                self.violations += 1

                self.stop(
                    "Independent quote validation failed",
                    timestamp,
                )

                self.flatten(snapshot)

            else:
                order = self.execution.replace_quote(
                    quote,
                    timestamp,
                )

                if trade.side == Side.BUY:
                    maker_side = Side.SELL

                    distance = max(
                        0.0,
                        quote.ask - mid,
                    )

                    adverse = next_mid > quote.ask

                else:
                    maker_side = Side.BUY

                    distance = max(
                        0.0,
                        mid - quote.bid,
                    )

                    adverse = next_mid < quote.bid

                if informed:
                    probability = (
                        1.0 if adverse else 0.0
                    )
                else:
                    probability = (
                        0.65
                        * math.exp(
                            -self.config.fill_sensitivity
                            * distance
                        )
                        * liquidity
                    )

                if (
                    order is not None
                    and fill_uniform < probability
                ):
                    fill = self.execution.execute(
                        order.order_id,
                        maker_side,
                        trade.quantity,
                        timestamp,
                    )

                    if fill is not None:
                        self.record_fill(fill, "maker")

                        self.pending_markouts.append(
                            (
                                timestamp
                                + self.config.markout_horizon,
                                fill,
                            )
                        )

        # The current incoming trade becomes a signal
        # only after the current quoting decision.
        self.agent.on_trade(trade)

        inventory = self.execution.portfolio.inventory

        if abs(inventory) > risk.max_inventory + 1e-9:
            self.violations += 1

            self.stop(
                "Inventory invariant violated",
                timestamp,
            )

        equity = self.record_equity(next_mid)

        if (
            not self.agent.halted
            and self.peak_equity - equity
            >= risk.max_drawdown
        ):
            # Cancel immediately, but do not liquidate
            # using a future, unobserved order book.
            self.stop(
                "Maximum drawdown exceeded",
                timestamp,
            )

        if (
            self.agent.halted
            and self.execution.active_order is not None
        ):
            self.violations += 1
            self.execution.cancel_all(timestamp)

        self.equity_history.append(equity)

    def explain(self):
        decision = self.last_decision

        if self.agent.halted:
            return {
                "mode": "HALTED",
                "reason": (
                    self.halt_reason
                    or "Risk protection activated"
                ),
            }

        if decision is None:
            return {
                "mode": "READY",
                "reason": "Waiting for market events",
            }

        if decision.quote is None:
            return {
                "mode": "NO_QUOTE",
                "reason": decision.risk.reason,
            }

        intent = decision.intent

        threshold = (
            self.agent_config
            .strategy
            .selective_toxicity_threshold
        )

        if intent.toxicity >= threshold:
            return {
                "mode": "DEFENSIVE",
                "reason": (
                    "High toxicity: exposure-increasing "
                    "quotes suppressed by strategy"
                ),
            }

        if intent.toxicity >= 0.30:
            return {
                "mode": "CAUTIOUS",
                "reason": (
                    "Elevated toxicity: wider spreads "
                    "and reduced order sizes"
                ),
            }

        return {
            "mode": "ACTIVE",
            "reason": (
                "Quoting with volatility and "
                "inventory-aware risk controls"
            ),
        }

    def state(self, mid):
        stats = self.execution.stats()
        decision = self.last_decision
        active = self.execution.active_order

        quote = None

        if active is not None:
            quote = asdict(active.quote)

        return {
            "model": self.name,
            "cash": stats.cash,
            "inventory": stats.inventory,
            "equity": self.execution.equity(mid),
            "pnl": self.execution.pnl(mid),
            "fees": stats.total_fees,
            "fills": stats.fill_count,
            "buys": stats.buy_count,
            "sells": stats.sell_count,
            "drawdown": (
                self.peak_equity
                - self.execution.equity(mid)
            ),
            "max_drawdown": self.max_drawdown,
            "halted": self.agent.halted,
            "halt_reason": self.halt_reason,
            "violations": self.violations,
            "liquidations": self.liquidation_count,
            "liquidation_pending": (
                self.agent.halted
                and stats.inventory != 0
            ),
            "quote": quote,
            "toxicity": (
                asdict(decision.toxicity)
                if decision is not None
                else None
            ),
            "intent": (
                asdict(decision.intent)
                if decision is not None
                else None
            ),
            "signals": (
                asdict(decision.signals)
                if decision is not None
                else None
            ),
            "explanation": self.explain(),
            "last_fill": self.last_fill,
            "recent_trades": list(self.trades)[-30:],
            "equity_history": list(
                self.equity_history
            ),
        }


class TradingArena:
    """Thread-safe, seeded, interactive market arena."""

    def __init__(self, config=None):
        self.config = config or ArenaConfig()
        self._lock = threading.RLock()

        self.reset()

    def reset(self, seed=None):
        with self._lock:
            if seed is not None:
                if type(seed) is not int:
                    raise ValueError(
                        "seed must be an integer"
                    )

                self.config = ArenaConfig(
                    **{
                        **asdict(self.config),
                        "seed": seed,
                    }
                )

            self._rng = random.Random(
                self.config.seed
            )

            self._step = 0
            self._mid = self.config.initial_price

            self._attack = "normal"
            self._remaining = 0
            self._crash_pending = False

            self._previous_side = Side.BUY
            self._stopped = False

            self._last_snapshot = None
            self._last_trade = None

            self._history = deque(
                maxlen=self.config.history_limit
            )

            self._attack_log = []

            self._traders = {
                name: ArenaTrader(name, self.config)
                for name in MODELS
            }

            return self.state()

    def inject_attack(self, attack, duration=250):
        if attack not in ATTACKS:
            raise ValueError("Unknown market attack")

        if (
            type(duration) is not int
            or not 1 <= duration <= 10000
        ):
            raise ValueError(
                "duration must be between 1 and 10000"
            )

        with self._lock:
            if self._stopped:
                raise RuntimeError(
                    "Reset arena before injecting attacks"
                )

            self._attack = attack

            self._remaining = (
                0 if attack == "normal"
                else duration
            )

            self._crash_pending = (
                attack == "flash_crash"
            )

            self._attack_log.append(
                {
                    "step": self._step,
                    "attack": attack,
                    "duration": duration,
                }
            )

            return self.state()

    def _market_event(self):
        rng = self._rng
        params = ATTACKS[self._attack]

        volatility = params["volatility"]
        liquidity = params["liquidity"]

        spread = max(
            0.02,
            0.08
            + 0.5 * volatility
            + rng.uniform(-0.02, 0.02),
        )

        spread /= math.sqrt(liquidity)

        bid = max(
            0.01,
            round(self._mid - spread / 2, 2),
        )

        ask = max(
            round(bid + 0.01, 2),
            round(self._mid + spread / 2, 2),
        )

        bid_size = rng.uniform(5, 50) * liquidity
        ask_size = rng.uniform(5, 50) * liquidity

        if self._previous_side == Side.BUY:
            bid_size *= 1.3
        else:
            ask_size *= 1.3

        snapshot = MarketSnapshot(
            timestamp=float(self._step),
            bid=bid,
            ask=ask,
            bid_size=bid_size,
            ask_size=ask_size,
        )

        change = (
            params["drift"]
            + rng.gauss(0, volatility)
        )

        if self._crash_pending:
            change -= 8.0
            self._crash_pending = False

        next_mid = max(
            1.0,
            self._mid + change,
        )

        informed = (
            rng.random() < params["informed"]
        )

        if informed:
            side = (
                Side.BUY
                if next_mid > snapshot.mid_price
                else Side.SELL
            )
        else:
            side = rng.choice(
                (Side.BUY, Side.SELL)
            )

        quantity = round(
            rng.uniform(0.1, 1.5),
            3,
        )

        trade = Trade(
            timestamp=snapshot.timestamp,
            price=(
                snapshot.ask
                if side == Side.BUY
                else snapshot.bid
            ),
            quantity=quantity,
            side=side,
        )

        fill_uniform = rng.random()

        self._previous_side = side

        return (
            snapshot,
            trade,
            next_mid,
            informed,
            fill_uniform,
            liquidity,
        )

    def advance(self, count=1):
        if (
            type(count) is not int
            or not 1 <= count <= 500
        ):
            raise ValueError(
                "count must be between 1 and 500"
            )

        with self._lock:
            if self._stopped:
                return self.state()

            for _ in range(count):
                event = self._market_event()

                (
                    snapshot,
                    trade,
                    next_mid,
                    informed,
                    fill_uniform,
                    liquidity,
                ) = event

                current_attack = self._attack

                # Each strategy receives the same
                # exogenous market and random draw.
                for trader in self._traders.values():
                    trader.process_event(*event)

                self._last_snapshot = snapshot
                self._last_trade = trade

                self._history.append(
                    {
                        "step": self._step,
                        "mid": snapshot.mid_price,
                        "bid": snapshot.bid,
                        "ask": snapshot.ask,
                        "bid_size": snapshot.bid_size,
                        "ask_size": snapshot.ask_size,
                        "attack": current_attack,
                        "fills": {
                            name: trader.last_fill
                            for name, trader
                            in self._traders.items()
                        },
                    }
                )

                self._mid = next_mid
                self._step += 1

                if self._remaining > 0:
                    self._remaining -= 1

                    if self._remaining == 0:
                        self._attack = "normal"
                        self._crash_pending = False

            return self.state()

    def emergency_stop(self):
        with self._lock:
            if self._stopped:
                return self.state()

            # Observe a fresh synthetic market book
            # before flattening any open inventory.
            snapshot = MarketSnapshot(
                timestamp=float(self._step),
                bid=max(
                    0.01,
                    round(self._mid - 0.05, 2),
                ),
                ask=round(self._mid + 0.05, 2),
                bid_size=50.0,
                ask_size=50.0,
            )

            for trader in self._traders.values():
                trader.stop(
                    "Manual arena emergency stop",
                    snapshot.timestamp,
                )

                trader.flatten(snapshot)

                equity = trader.record_equity(
                    snapshot.mid_price
                )

                trader.equity_history.append(equity)

            self._last_snapshot = snapshot
            self._mid = snapshot.mid_price
            self._stopped = True

            return self.state()

    def state(self):
        with self._lock:
            traders = {
                name: trader.state(self._mid)
                for name, trader
                in self._traders.items()
            }

            leaderboard = sorted(
                (
                    {
                        "model": name,
                        "pnl": data["pnl"],
                        "drawdown": data["max_drawdown"],
                        "halted": data["halted"],
                    }
                    for name, data in traders.items()
                ),
                key=lambda item: (
                    -item["pnl"],
                    item["drawdown"],
                    item["model"],
                ),
            )

            return {
                "engine": "NEXUS-MM",
                "simulation_only": True,
                "seed": self.config.seed,
                "step": self._step,
                "mid": self._mid,
                "attack": self._attack,
                "attack_remaining": self._remaining,
                "stopped": self._stopped,
                "available_attacks": list(ATTACKS),
                "attack_log": [
                    dict(item)
                    for item in self._attack_log
                ],
                "market": (
                    asdict(self._last_snapshot)
                    if self._last_snapshot is not None
                    else None
                ),
                "last_market_trade": (
                    asdict(self._last_trade)
                    if self._last_trade is not None
                    else None
                ),
                "history": list(self._history),
                "traders": traders,
                "leaderboard": leaderboard,
                "total_violations": sum(
                    trader.violations
                    for trader in self._traders.values()
                ),
            }
