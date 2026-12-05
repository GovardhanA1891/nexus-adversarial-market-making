"""Regime-adaptive expected-edge market-making strategy."""

from dataclasses import replace

from mm.strategy import MarketMakingStrategy
from mm.profit_strategy import ProfitAwareStrategy


def clamp(value, lower, upper):
    return max(lower, min(upper, value))


class AdaptiveStrategy(MarketMakingStrategy):
    """Adapt quoting behavior to observable market risk."""

    def __init__(
        self,
        config=None,
        fee_rate=0.0001,
        arrival_decay=12.0,
        defensive_threshold=0.55,
        inventory_penalty=0.75,
        soft_drawdown=10.0,
    ):
        super().__init__(config)

        if not 0 < defensive_threshold <= 1:
            raise ValueError("Invalid defensive threshold")

        if not 0 <= inventory_penalty <= 1:
            raise ValueError("Invalid inventory penalty")

        if soft_drawdown <= 0:
            raise ValueError("Invalid soft drawdown")

        self.defensive_threshold = defensive_threshold
        self.inventory_penalty = inventory_penalty
        self.soft_drawdown = soft_drawdown

        self.peak_equity = None
        self.mode = "BALANCED"
        self.risk_score = 0.0

        self.profit_engine = ProfitAwareStrategy(
            config=self.config,
            fee_rate=fee_rate,
            arrival_decay=arrival_decay,
            adverse_weight=3.0,
            inventory_weight=0.30,
        )

    def propose(
        self,
        market,
        signals,
        portfolio,
        toxicity=0.0,
    ):
        cfg = self.config

        original = super().propose(
            market,
            signals,
            portfolio,
            toxicity,
        )

        mid = market.mid_price
        inventory = portfolio.inventory

        equity = portfolio.equity(mid)

        if self.peak_equity is None:
            self.peak_equity = equity

        self.peak_equity = max(
            self.peak_equity,
            equity,
        )

        drawdown = max(
            0.0,
            self.peak_equity - equity,
        )

        volatility_risk = clamp(
            (signals.volatility - 0.025) / 0.125,
            0.0,
            1.0,
        )

        inventory_risk = clamp(
            abs(inventory) / cfg.inventory_reference,
            0.0,
            1.0,
        )

        drawdown_risk = clamp(
            drawdown / self.soft_drawdown,
            0.0,
            1.0,
        )

        raw_risk = clamp(
            0.45 * toxicity
            + 0.25 * volatility_risk
            + 0.15 * inventory_risk
            + 0.15 * drawdown_risk,
            0.0,
            1.0,
        )

        # Smooth risk estimates to reduce mode switching.
        self.risk_score = (
            0.80 * self.risk_score
            + 0.20 * raw_risk
        )

        defensive = (
            self.risk_score >= self.defensive_threshold
            or toxicity >= cfg.selective_toxicity_threshold
            or drawdown >= self.soft_drawdown
            or inventory_risk >= 0.80
        )

        if defensive:
            self.mode = "DEFENSE"

        elif self.mode == "DEFENSE" and (
            self.risk_score >= self.defensive_threshold * 0.75
            or drawdown >= self.soft_drawdown * 0.75
            or inventory_risk >= 0.60
        ):
            self.mode = "DEFENSE"

        elif self.risk_score < 0.20:
            self.mode = "PROFIT"

        else:
            self.mode = "BALANCED"

        # Adapt expected-edge parameters.
        self.profit_engine.adverse_weight = (
            2.0 + 3.0 * self.risk_score
        )

        self.profit_engine.inventory_weight = (
            0.20
            + 0.50 * inventory_risk
            + 0.30 * drawdown_risk
        )

        edge = self.profit_engine.propose(
            market,
            signals,
            portfolio,
            toxicity,
        )

        if self.mode == "PROFIT":
            selected = edge

        elif self.mode == "BALANCED":

            bid = (
                0.65 * edge.bid_price
                + 0.35 * original.bid_price
            )

            ask = (
                0.65 * edge.ask_price
                + 0.35 * original.ask_price
            )

            selected = replace(
                edge,
                bid_price=bid,
                ask_price=ask,
                bid_quantity=min(
                    edge.bid_quantity,
                    original.bid_quantity,
                ),
                ask_quantity=min(
                    edge.ask_quantity,
                    original.ask_quantity,
                ),
            )

        else:
            selected = original

        bid = selected.bid_price
        ask = selected.ask_price

        bid_quantity = selected.bid_quantity
        ask_quantity = selected.ask_quantity

        # Gradually reduce exposure as risk increases.
        size_factor = clamp(
            1.0 - 0.50 * self.risk_score,
            0.25,
            1.0,
        )

        bid_quantity *= size_factor
        ask_quantity *= size_factor

        # Penalize inventory-increasing orders.
        inventory_factor = clamp(
            1.0
            - self.inventory_penalty * inventory_risk,
            0.0,
            1.0,
        )

        if inventory > 0:
            bid_quantity *= inventory_factor

        elif inventory < 0:
            ask_quantity *= inventory_factor

        # Defensive mode allows only inventory reduction.
        if self.mode == "DEFENSE":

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

        # Preserve original selective-toxicity restrictions.
        if original.bid_quantity <= 0:
            bid_quantity = 0.0

        if original.ask_quantity <= 0:
            ask_quantity = 0.0

        bid_quantity = clamp(
            bid_quantity,
            0.0,
            cfg.base_quantity,
        )

        ask_quantity = clamp(
            ask_quantity,
            0.0,
            cfg.base_quantity,
        )

        if not 0 < bid < ask:
            return replace(
                original,
                bid_quantity=0.0,
                ask_quantity=0.0,
            )

        return replace(
            selected,
            reservation_price=bid + (ask - bid) / 2,
            half_spread=(ask - bid) / 2,
            bid_price=bid,
            ask_price=ask,
            bid_quantity=bid_quantity,
            ask_quantity=ask_quantity,
        )