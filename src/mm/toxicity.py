"""Adaptive online adverse-selection and toxic-flow detection."""

from dataclasses import dataclass
from math import isfinite
from threading import RLock

from mm.types import Trade, Side, Fill


@dataclass(frozen=True, slots=True)
class ToxicityConfig:

    flow_alpha: float = 0.15
    volatility_alpha: float = 0.02
    markout_alpha: float = 0.20

    initial_volatility: float = 0.05
    volatility_floor: float = 0.01

    flow_weight: float = 0.20
    shock_weight: float = 0.25
    markout_weight: float = 0.55

    shock_threshold: float = 3.0
    markout_scale: float = 0.05

    warmup_trades: int = 10

    quantity_alpha: float = 0.05
    adverse_frequency_alpha: float = 0.15

    adverse_frequency_weight: float = 0.40

    persistent_volatility_threshold: float = 2.0
    persistent_volatility_weight: float = 0.35

    max_quantity_weight: float = 3.0

    def __post_init__(self) -> None:

        for name in (
            "flow_alpha",
            "volatility_alpha",
            "markout_alpha",
            "quantity_alpha",
            "adverse_frequency_alpha",
        ):

            value = getattr(self, name)

            if not isfinite(value) or not 0 < value <= 1:
                raise ValueError(f"Invalid {name}")

        for name in (
            "initial_volatility",
            "volatility_floor",
            "markout_scale",
        ):

            value = getattr(self, name)

            if not isfinite(value) or value <= 0:
                raise ValueError(f"Invalid {name}")

        if self.initial_volatility < self.volatility_floor:
            raise ValueError("Invalid initial volatility")

        for name in (
            "shock_threshold",
            "persistent_volatility_threshold",
        ):

            value = getattr(self, name)

            if not isfinite(value) or value <= 1:
                raise ValueError(f"Invalid {name}")

        weights = (
            self.flow_weight,
            self.shock_weight,
            self.markout_weight,
        )

        if not all(
            isfinite(w) and w >= 0
            for w in weights
        ):
            raise ValueError("Invalid toxicity weights")

        if abs(sum(weights) - 1.0) > 1e-9:
            raise ValueError("Weights must sum to one")

        for name in (
            "adverse_frequency_weight",
            "persistent_volatility_weight",
        ):

            value = getattr(self, name)

            if not isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"Invalid {name}")

        if (
            not isinstance(self.warmup_trades, int)
            or self.warmup_trades < 1
        ):
            raise ValueError("Invalid warmup period")

        if (
            not isfinite(self.max_quantity_weight)
            or self.max_quantity_weight < 1
        ):
            raise ValueError("Invalid quantity weight")


@dataclass(frozen=True, slots=True)
class ToxicityState:

    score: float
    flow_score: float
    shock_score: float
    markout_score: float
    signed_flow: float
    trade_count: int

    adverse_frequency: float = 0.0
    adverse_severity: float = 0.0
    persistent_volatility: float = 0.0
    markout_count: int = 0


def clamp01(value: float) -> float:

    return max(0.0, min(1.0, value))


class ToxicityDetector:
    """Constant-memory, causal online toxicity estimator."""

    def __init__(
        self,
        config: ToxicityConfig | None = None,
    ) -> None:

        self.config = config or ToxicityConfig()
        self._lock = RLock()

        self.reset()

    def on_trade(self, trade: Trade) -> None:

        if not isinstance(trade, Trade):
            raise TypeError("Expected Trade")

        with self._lock:

            if (
                self._last_trade_timestamp is not None
                and trade.timestamp
                < self._last_trade_timestamp
            ):
                raise ValueError("Out-of-order trade")

            cfg = self.config

            direction = (
                1.0
                if trade.side == Side.BUY
                else -1.0
            )

            # Initialize quantity baseline using the
            # first observable trade.
            if self._trade_count == 0:

                self._average_quantity = trade.quantity

            baseline_quantity = max(
                self._average_quantity,
                1e-12,
            )

            quantity_ratio = min(
                cfg.max_quantity_weight,
                trade.quantity / baseline_quantity,
            )

            # Large trades receive more influence,
            # but their influence remains bounded.
            effective_alpha = min(
                1.0,
                cfg.flow_alpha * quantity_ratio,
            )

            self._signed_flow = (
                (1.0 - effective_alpha)
                * self._signed_flow
                + effective_alpha * direction
            )

            alpha = cfg.quantity_alpha

            self._average_quantity = (
                (1.0 - alpha)
                * self._average_quantity
                + alpha * trade.quantity
            )

            self._trade_count += 1

            self._last_trade_timestamp = (
                trade.timestamp
            )

    def on_market(
        self,
        volatility: float,
    ) -> None:

        if not isfinite(volatility) or volatility <= 0:
            raise ValueError("Invalid volatility")

        with self._lock:

            cfg = self.config

            baseline = max(
                self._baseline_volatility,
                cfg.volatility_floor,
            )

            # Detect short-term volatility shocks
            # before updating the adaptive baseline.
            ratio = volatility / baseline

            transient_shock = clamp01(
                (ratio - 1.0)
                / (cfg.shock_threshold - 1.0)
            )

            # Persistent volatility remains visible
            # even after the adaptive baseline catches up.
            reference = max(
                cfg.initial_volatility,
                cfg.volatility_floor,
            )

            persistent_ratio = (
                volatility / reference
            )

            self._persistent_volatility = clamp01(
                (persistent_ratio - 1.0)
                / (
                    cfg.persistent_volatility_threshold
                    - 1.0
                )
            )

            persistent_weight = (
                cfg.persistent_volatility_weight
            )

            self._shock_score = clamp01(
                (1.0 - persistent_weight)
                * transient_shock
                + persistent_weight
                * self._persistent_volatility
            )

            alpha = cfg.volatility_alpha

            self._baseline_volatility = max(
                cfg.volatility_floor,
                (1.0 - alpha)
                * self._baseline_volatility
                + alpha * volatility,
            )

    def on_markout(
        self,
        fill: Fill,
        future_mid: float,
        observed_at: float,
    ) -> None:

        if not isinstance(fill, Fill):
            raise TypeError("Expected Fill")

        if not isfinite(future_mid) or future_mid <= 0:
            raise ValueError("Invalid markout price")

        if (
            not isfinite(observed_at)
            or observed_at <= fill.timestamp
        ):
            raise ValueError(
                "Markout requires a later observation"
            )

        with self._lock:

            if (
                self._last_markout_timestamp is not None
                and observed_at
                < self._last_markout_timestamp
            ):
                raise ValueError(
                    "Out-of-order markout observation"
                )

            cfg = self.config

            direction = (
                1.0
                if fill.side == Side.BUY
                else -1.0
            )

            gross_markout = direction * (
                future_mid - fill.price
            )

            # Include transaction cost per unit.
            net_markout = (
                gross_markout
                - fill.fee / fill.quantity
            )

            # Frequency and severity are tracked
            # independently of trade direction.
            adverse_event = (
                1.0
                if net_markout < 0
                else 0.0
            )

            adverse_severity = clamp01(
                -net_markout / cfg.markout_scale
            )

            frequency_alpha = (
                cfg.adverse_frequency_alpha
            )

            self._adverse_frequency = (
                (1.0 - frequency_alpha)
                * self._adverse_frequency
                + frequency_alpha
                * adverse_event
            )

            severity_alpha = cfg.markout_alpha

            self._adverse_severity = (
                (1.0 - severity_alpha)
                * self._adverse_severity
                + severity_alpha
                * adverse_severity
            )

            frequency_weight = (
                cfg.adverse_frequency_weight
            )

            self._markout_score = clamp01(
                frequency_weight
                * self._adverse_frequency
                + (1.0 - frequency_weight)
                * self._adverse_severity
            )

            self._markout_count += 1

            self._last_markout_timestamp = (
                observed_at
            )

    def state(self) -> ToxicityState:

        with self._lock:

            cfg = self.config

            confidence = min(
                1.0,
                self._trade_count / cfg.warmup_trades,
            )

            flow_score = clamp01(
                abs(self._signed_flow)
                * confidence
            )

            score = clamp01(
                cfg.flow_weight * flow_score
                + cfg.shock_weight * self._shock_score
                + cfg.markout_weight * self._markout_score
            )

            return ToxicityState(
                score=score,
                flow_score=flow_score,
                shock_score=self._shock_score,
                markout_score=self._markout_score,
                signed_flow=self._signed_flow,
                trade_count=self._trade_count,

                adverse_frequency=(
                    self._adverse_frequency
                ),

                adverse_severity=(
                    self._adverse_severity
                ),

                persistent_volatility=(
                    self._persistent_volatility
                ),

                markout_count=self._markout_count,
            )

    def reset(self) -> None:

        with self._lock:

            self._signed_flow = 0.0
            self._trade_count = 0

            self._average_quantity = 0.0

            self._last_trade_timestamp = None
            self._last_markout_timestamp = None

            self._baseline_volatility = (
                self.config.initial_volatility
            )

            self._shock_score = 0.0
            self._markout_score = 0.0

            self._adverse_frequency = 0.0
            self._adverse_severity = 0.0

            self._persistent_volatility = 0.0

            self._markout_count = 0
