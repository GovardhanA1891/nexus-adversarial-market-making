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

    # Adaptive protection parameters.
    toxicity_quadratic: float = 2.0

    volatility_spread_multiplier: float = 1.25

    inventory_reference: float = 10.0

    inventory_toxicity_multiplier: float = 1.5

    inventory_size_penalty: float = 0.75

    toxicity_size_penalty: float = 0.75

    min_quantity_fraction: float = 0.10

    selective_toxicity_threshold: float = 0.70

    enable_adaptive_protection: bool = True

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
            "inventory_reference",
        )

        for name in positive_fields:

            value = getattr(self, name)

            if not isfinite(value) or value <= 0:
                raise ValueError(f"Invalid {name}")

        nonnegative_fields = (
            "momentum_weight",
            "flow_weight",
            "toxicity_multiplier",
            "toxicity_quadratic",
            "volatility_spread_multiplier",
            "inventory_toxicity_multiplier",
        )

        for name in nonnegative_fields:

            value = getattr(self, name)

            if not isfinite(value) or value < 0:
                raise ValueError(f"Invalid {name}")

        bounded_fields = (
            "inventory_size_penalty",
            "toxicity_size_penalty",
            "min_quantity_fraction",
            "selective_toxicity_threshold",
        )

        for name in bounded_fields:

            value = getattr(self, name)

            if not isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"Invalid {name}")

        if self.min_half_spread > self.max_half_spread:
            raise ValueError("Invalid spread limits")

        if self.selective_toxicity_threshold <= 0:
            raise ValueError(
                "Selective threshold must be positive"
            )

        if not isinstance(
            self.enable_adaptive_protection,
            bool,
        ):
            raise ValueError(
                "Invalid adaptive protection flag"
            )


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
            raise ValueError(
                "Toxicity must be between 0 and 1"
            )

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

        adaptive = (
            cfg.enable_adaptive_protection
            and toxicity > 0.0
        )

        inventory = portfolio.inventory

        # Normalized inventory exposure.
        inventory_ratio = clamp(
            inventory / cfg.inventory_reference,
            -1.0,
            1.0,
        )

        # Strengthen inventory mean reversion
        # during toxic market conditions.
        inventory_multiplier = 1.0

        if adaptive:

            inventory_multiplier += (
                cfg.inventory_toxicity_multiplier
                * toxicity
            )

        raw_inventory_shift = (
            inventory
            * risk_term
            * inventory_multiplier
        )

        if not isfinite(raw_inventory_shift):
            raise ValueError(
                "Inventory adjustment overflow"
            )

        inventory_shift = clamp(
            raw_inventory_shift,
            -cfg.max_inventory_shift,
            cfg.max_inventory_shift,
        )

        # Short-term directional adjustment.
        raw_signal_shift = (
            cfg.momentum_weight
            * signals.momentum
            + cfg.flow_weight
            * signals.smoothed_ofi
            * market.spread
        )

        if not isfinite(raw_signal_shift):
            raise ValueError(
                "Signal adjustment overflow"
            )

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

        # Preserve the original strategy when
        # adaptive protection is disabled.
        spread_multiplier = (
            1.0
            + cfg.toxicity_multiplier
            * toxicity
        )

        if adaptive:

            # Nonlinear protection against
            # increasingly toxic order flow.
            spread_multiplier += (
                cfg.toxicity_quadratic
                * toxicity
                * toxicity
            )

        adjusted_half_spread = (
            base_half_spread
            * spread_multiplier
        )

        if adaptive:

            # Avoid excessively narrow quotes
            # relative to observed price uncertainty.
            volatility_floor = (
                cfg.volatility_spread_multiplier
                * signals.volatility
                * toxicity
            )

            adjusted_half_spread = max(
                adjusted_half_spread,
                volatility_floor,
            )

        if not isfinite(adjusted_half_spread):
            raise ValueError("Spread overflow")

        half_spread = clamp(
            adjusted_half_spread,
            cfg.min_half_spread,
            cfg.max_half_spread,
        )

        bid_price = reservation_price - half_spread

        ask_price = reservation_price + half_spread

        # Base exposure reduction.
        quantity_fraction = (
            1.0
            - cfg.toxicity_size_penalty
            * toxicity
        )

        quantity = cfg.base_quantity * quantity_fraction

        bid_quantity = quantity
        ask_quantity = quantity

        if adaptive:

            # Reduce only the side that increases
            # existing directional exposure.
            if inventory_ratio > 0:

                bid_quantity *= (
                    1.0
                    - cfg.inventory_size_penalty
                    * inventory_ratio
                    * toxicity
                )

            elif inventory_ratio < 0:

                ask_quantity *= (
                    1.0
                    - cfg.inventory_size_penalty
                    * abs(inventory_ratio)
                    * toxicity
                )

            # Selective quoting under extreme toxicity.
            # Never force an inventory-increasing order.
            if (
                toxicity
                >= cfg.selective_toxicity_threshold
            ):

                if inventory > 0:

                    bid_quantity = 0.0

                    ask_quantity = min(
                        ask_quantity,
                        inventory,
                    )

                elif inventory < 0:

                    ask_quantity = 0.0

                    bid_quantity = min(
                        bid_quantity,
                        abs(inventory),
                    )

                else:

                    bid_quantity = 0.0
                    ask_quantity = 0.0

            else:

                # Suppress uneconomically small orders.
                minimum_quantity = (
                    cfg.base_quantity
                    * cfg.min_quantity_fraction
                )

                if bid_quantity < minimum_quantity:
                    bid_quantity = 0.0

                if ask_quantity < minimum_quantity:
                    ask_quantity = 0.0

        outputs = (
            reservation_price,
            half_spread,
            bid_price,
            ask_price,
            bid_quantity,
            ask_quantity,
        )

        if not all(isfinite(v) for v in outputs):
            raise ValueError("Non-finite quote intent")

        if bid_quantity < 0 or ask_quantity < 0:
            raise ValueError("Negative quote quantity")

        return QuoteIntent(
            reservation_price=reservation_price,
            half_spread=half_spread,

            bid_price=bid_price,
            ask_price=ask_price,

            bid_quantity=bid_quantity,
            ask_quantity=ask_quantity,

            inventory_shift=inventory_shift,
            signal_shift=signal_shift,

            toxicity=toxicity,
        )
