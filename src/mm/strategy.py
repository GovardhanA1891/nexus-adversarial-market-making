"""Inventory-aware adaptive market-making strategy."""

from dataclasses import dataclass
from math import isfinite, log1p

from mm.signals import MarketSignals
from mm.types import MarketSnapshot, PortfolioState


@dataclass(frozen=True, slots=True)
class StrategyConfig:
    risk_aversion: float = 0.10
    arrival_sensitivity: float = 15.0
    risk_horizon: float = 5.0

    min_half_spread: float = 0.02
    max_half_spread: float = 5.0

    base_quantity: float = 1.0

    momentum_weight: float = 0.50
    flow_weight: float = 0.25

    max_signal_shift: float = 0.50
    max_inventory_shift: float = 2.0

    toxicity_multiplier: float = 2.0

    def __post_init__(self) -> None:

        positive_fields = (
            "risk_aversion",
            "arrival_sensitivity",
            "risk_horizon",
            "min_half_spread",
            "max_half_spread",
            "base_quantity",
            "max_signal_shift",
            "max_inventory_shift",
        )

        for name in positive_fields:
            value = getattr(self, name)

            if not isfinite(value) or value <= 0:
                raise ValueError(f"Invalid {name}")

        nonnegative_fields = (
            "momentum_weight",
            "flow_weight",
            "toxicity_multiplier",
        )

        for name in nonnegative_fields:
            value = getattr(self, name)

            if not isfinite(value) or value < 0:
                raise ValueError(f"Invalid {name}")

        if self.min_half_spread > self.max_half_spread:
            raise ValueError("Invalid spread limits")


@dataclass(frozen=True, slots=True)
class QuoteIntent:
    reservation_price: float
    half_spread: float

    bid_price: float
    ask_price: float

    bid_quantity: float
    ask_quantity: float

    inventory_shift: float
    signal_shift: float
    toxicity: float


def clamp(
    value: float,
    lower: float,
    upper: float,
) -> float:
    return max(lower, min(upper, value))


class MarketMakingStrategy:
    """Avellaneda-Stoikov inspired adaptive quoting."""

    def __init__(
        self,
        config: StrategyConfig | None = None,
    ) -> None:

        self.config = config or StrategyConfig()

    def propose(
        self,
        market: MarketSnapshot,
        signals: MarketSignals,
        portfolio: PortfolioState,
        toxicity: float = 0.0,
    ) -> QuoteIntent:

        if not isfinite(toxicity) or not 0 <= toxicity <= 1:
            raise ValueError("Toxicity must be between 0 and 1")

        values = (
            signals.volatility,
            signals.momentum,
            signals.smoothed_ofi,
            signals.fair_price,
            portfolio.inventory,
        )

        if not all(isfinite(v) for v in values):
            raise ValueError("Non-finite strategy inputs")

        if signals.volatility <= 0:
            raise ValueError("Volatility must be positive")

        if signals.fair_price <= 0:
            raise ValueError("Fair price must be positive")

        if abs(signals.smoothed_ofi) > 1:
            raise ValueError("Invalid smoothed OFI")

        cfg = self.config

        gamma = cfg.risk_aversion
        k = cfg.arrival_sensitivity
        tau = cfg.risk_horizon

        variance = (
            signals.volatility
            * signals.volatility
        )

        risk_term = gamma * variance * tau

        if not isfinite(risk_term):
            raise ValueError("Risk term overflow")

        # Inventory adjustment.
        inventory_shift = clamp(
            portfolio.inventory * risk_term,
            -cfg.max_inventory_shift,
            cfg.max_inventory_shift,
        )

        # Short-term directional adjustment.
        raw_signal_shift = (
            cfg.momentum_weight * signals.momentum
            + cfg.flow_weight
            * signals.smoothed_ofi
            * market.spread
        )

        if not isfinite(raw_signal_shift):
            raise ValueError("Signal adjustment overflow")

        signal_shift = clamp(
            raw_signal_shift,
            -cfg.max_signal_shift,
            cfg.max_signal_shift,
        )

        reservation_price = (
            signals.fair_price
            + signal_shift
            - inventory_shift
        )

        # Classical model half-spread.
        base_half_spread = (
            0.5 * risk_term
            + log1p(gamma / k) / gamma
        )

        # Additional protection against toxic flow.
        adjusted_half_spread = (
            base_half_spread
            * (1.0 + cfg.toxicity_multiplier * toxicity)
        )

        half_spread = clamp(
            adjusted_half_spread,
            cfg.min_half_spread,
            cfg.max_half_spread,
        )

        bid_price = reservation_price - half_spread
        ask_price = reservation_price + half_spread

        # Reduce exposure as toxicity increases.
        quantity = cfg.base_quantity * (1.0 - 0.75 * toxicity)

        outputs = (
            reservation_price,
            half_spread,
            bid_price,
            ask_price,
            quantity,
        )

        if not all(isfinite(v) for v in outputs):
            raise ValueError("Non-finite quote intent")

        return QuoteIntent(
            reservation_price=reservation_price,
            half_spread=half_spread,
            bid_price=bid_price,
            ask_price=ask_price,
            bid_quantity=quantity,
            ask_quantity=quantity,
            inventory_shift=inventory_shift,
            signal_shift=signal_shift,
            toxicity=toxicity,
        )
