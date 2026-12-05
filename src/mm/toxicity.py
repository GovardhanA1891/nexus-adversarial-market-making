"""Online adverse-selection and toxic-flow detection."""

from dataclasses import dataclass
from math import isfinite
from threading import RLock

from mm.types import Trade, Side, Fill


@dataclass(frozen=True, slots=True)
class ToxicityConfig:
    flow_alpha: float = 0.15
    volatility_alpha: float = 0.02
    markout_alpha: float = 0.15

    initial_volatility: float = 0.05
    volatility_floor: float = 0.01

    flow_weight: float = 0.40
    shock_weight: float = 0.35
    markout_weight: float = 0.25

    shock_threshold: float = 3.0
    markout_scale: float = 0.10

    warmup_trades: int = 10

    def __post_init__(self) -> None:

        for name in (
            "flow_alpha",
            "volatility_alpha",
            "markout_alpha",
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

        if (
            not isfinite(self.shock_threshold)
            or self.shock_threshold <= 1
        ):
            raise ValueError("Invalid shock threshold")

        weights = (
            self.flow_weight,
            self.shock_weight,
            self.markout_weight,
        )

        if not all(
            isfinite(w) and w >= 0 for w in weights
        ):
            raise ValueError("Invalid toxicity weights")

        if abs(sum(weights) - 1.0) > 1e-9:
            raise ValueError("Weights must sum to one")

        if (
            not isinstance(self.warmup_trades, int)
            or self.warmup_trades < 1
        ):
            raise ValueError("Invalid warmup period")


@dataclass(frozen=True, slots=True)
class ToxicityState:
    score: float
    flow_score: float
    shock_score: float
    markout_score: float
    signed_flow: float
    trade_count: int


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


class ToxicityDetector:
    """Constant-memory online toxicity estimator."""

    def __init__(
        self,
        config: ToxicityConfig | None = None,
    ) -> None:

        self.config = config or ToxicityConfig()
        self._lock = RLock()

        self._signed_flow = 0.0
        self._trade_count = 0
        self._last_trade_timestamp = None

        self._baseline_volatility = (
            self.config.initial_volatility
        )

        self._shock_score = 0.0
        self._markout_score = 0.0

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

            direction = (
                1.0 if trade.side == Side.BUY else -1.0
            )

            alpha = self.config.flow_alpha

            self._signed_flow = (
                (1.0 - alpha) * self._signed_flow
                + alpha * direction
            )

            self._trade_count += 1
            self._last_trade_timestamp = trade.timestamp

    def on_market(self, volatility: float) -> None:

        if not isfinite(volatility) or volatility <= 0:
            raise ValueError("Invalid volatility")

        with self._lock:

            cfg = self.config

            baseline = max(
                self._baseline_volatility,
                cfg.volatility_floor,
            )

            # Measure shock before updating baseline.
            ratio = volatility / baseline

            self._shock_score = clamp01(
                (ratio - 1.0)
                / (cfg.shock_threshold - 1.0)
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

            direction = (
                1.0 if fill.side == Side.BUY else -1.0
            )

            markout = direction * (
                future_mid - fill.price
            )

            # Negative markout indicates adverse selection.
            adverse = clamp01(
                -markout / self.config.markout_scale
            )

            alpha = self.config.markout_alpha

            self._markout_score = (
                (1.0 - alpha) * self._markout_score
                + alpha * adverse
            )

    def state(self) -> ToxicityState:

        with self._lock:

            cfg = self.config

            confidence = min(
                1.0,
                self._trade_count / cfg.warmup_trades,
            )

            flow_score = clamp01(
                abs(self._signed_flow) * confidence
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
            )

    def reset(self) -> None:

        with self._lock:

            self._signed_flow = 0.0
            self._trade_count = 0
            self._last_trade_timestamp = None

            self._baseline_volatility = (
                self.config.initial_volatility
            )

            self._shock_score = 0.0
            self._markout_score = 0.0
