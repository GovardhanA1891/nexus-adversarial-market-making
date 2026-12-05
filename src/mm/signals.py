"""Online adaptive market signal estimation."""

from dataclasses import dataclass
from math import isfinite, sqrt
from threading import RLock

from mm.book import BookFeatures


@dataclass(frozen=True, slots=True)
class SignalConfig:
    volatility_alpha: float = 0.10
    momentum_alpha: float = 0.15
    flow_alpha: float = 0.20
    volatility_floor: float = 0.01
    initial_volatility: float = 0.05

    def __post_init__(self) -> None:
        for name in (
            "volatility_alpha",
            "momentum_alpha",
            "flow_alpha",
        ):
            value = getattr(self, name)

            if not isfinite(value) or not 0 < value <= 1:
                raise ValueError(f"Invalid {name}")

        for name in (
            "volatility_floor",
            "initial_volatility",
        ):
            value = getattr(self, name)

            if not isfinite(value) or value <= 0:
                raise ValueError(f"Invalid {name}")

        if self.initial_volatility < self.volatility_floor:
            raise ValueError(
                "Initial volatility must exceed or equal floor"
            )

        variance = (
            self.initial_volatility
            * self.initial_volatility
        )

        if not isfinite(variance):
            raise ValueError("Initial variance is too large")


@dataclass(frozen=True, slots=True)
class MarketSignals:
    volatility: float
    momentum: float
    smoothed_ofi: float
    book_imbalance: float
    fair_price: float
    observations: int


class SignalEngine:
    """Constant-memory online market signal estimator."""

    def __init__(
        self,
        config: SignalConfig | None = None,
    ) -> None:

        self.config = config or SignalConfig()
        self._lock = RLock()

        self._variance = (
            self.config.initial_volatility ** 2
        )

        self._momentum = 0.0
        self._flow = 0.0
        self._observations = 0

    @staticmethod
    def _ewma(
        previous: float,
        observation: float,
        alpha: float,
    ) -> float:

        return (
            (1.0 - alpha) * previous
            + alpha * observation
        )

    def update(
        self,
        features: BookFeatures,
    ) -> MarketSignals:

        if not isinstance(features, BookFeatures):
            raise TypeError("Expected BookFeatures")

        values = (
            features.mid_price,
            features.microprice,
            features.spread,
            features.imbalance,
            features.order_flow_imbalance,
            features.mid_change,
        )

        if not all(isfinite(v) for v in values):
            raise ValueError("Non-finite market features")

        if (
            features.mid_price <= 0
            or features.microprice <= 0
            or features.spread <= 0
        ):
            raise ValueError("Invalid market prices")

        if abs(features.imbalance) > 1.0:
            raise ValueError("Invalid book imbalance")

        if abs(features.order_flow_imbalance) > 1.0:
            raise ValueError("Invalid order flow imbalance")

        with self._lock:

            variance = self._variance
            momentum = self._momentum
            flow = self._flow

            if self._observations > 0:

                change = features.mid_change
                squared_change = change * change

                if not isfinite(squared_change):
                    raise ValueError("Price change too large")

                variance = self._ewma(
                    variance,
                    squared_change,
                    self.config.volatility_alpha,
                )

                momentum = self._ewma(
                    momentum,
                    change,
                    self.config.momentum_alpha,
                )

                flow = self._ewma(
                    flow,
                    features.order_flow_imbalance,
                    self.config.flow_alpha,
                )

            volatility = max(
                self.config.volatility_floor,
                sqrt(variance),
            )

            fair_price = (
                features.mid_price
                + 0.5 * (
                    features.microprice
                    - features.mid_price
                )
            )

            result = MarketSignals(
                volatility=volatility,
                momentum=momentum,
                smoothed_ofi=flow,
                book_imbalance=features.imbalance,
                fair_price=fair_price,
                observations=self._observations + 1,
            )

            self._variance = variance
            self._momentum = momentum
            self._flow = flow
            self._observations += 1

            return result

    def reset(self) -> None:
        with self._lock:

            self._variance = (
                self.config.initial_volatility ** 2
            )

            self._momentum = 0.0
            self._flow = 0.0
            self._observations = 0
