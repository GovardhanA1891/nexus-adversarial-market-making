"""NEXUS Fusion: regime-aware expected-profit optimization."""

from dataclasses import replace
from math import exp, isfinite, sqrt

from mm.adaptive_v2 import AdaptiveV2Strategy
from mm.strategy import MarketMakingStrategy


def clamp(value, lower, upper):
    return max(lower, min(upper, value))


class FusionStrategy(AdaptiveV2Strategy):
    """Optimize expected net profit under adaptive risk controls."""

    def __init__(
        self,
        config=None,
        fee_rate=0.0001,
        arrival_decay=12.0,
        profit_aggression=1.0,
    ):
        super().__init__(
            config=config,
            fee_rate=fee_rate,
            arrival_decay=arrival_decay,
        )

        if not isfinite(profit_aggression):
            raise ValueError("Invalid profit aggression")

        if not 0.5 <= profit_aggression <= 2.0:
            raise ValueError("Profit aggression out of range")

        self.arrival_decay = arrival_decay
        self.profit_aggression = profit_aggression

        self.expected_bid_profit = 0.0
        self.expected_ask_profit = 0.0

    def _optimize_side(
        self,
        market,
        signals,
        inventory,
        toxicity,
        original_price,
        original_quantity,
        direction,
        drawdown,
    ):
        cfg = self.config

        if original_quantity <= 0:
            return original_price, 0.0, 0.0

        mid = market.mid_price

        volatility = max(
            0.01,
            signals.volatility,
        )

        inventory_ratio = clamp(
            abs(inventory) / cfg.inventory_reference,
            0.0,
            1.0,
        )

        reducing_inventory = (
            direction * inventory < 0
        )

        # Forecast uses only currently observable signals.
        forecast_shift = (
            0.35 * signals.momentum
            + 0.15
            * signals.smoothed_ofi
            * market.spread
            + 0.25
            * (signals.fair_price - mid)
        )

        forecast_shift = clamp(
            forecast_shift,
            -market.spread,
            market.spread,
        )

        forecast = mid + forecast_shift

        # Estimate adverse-selection cost.
        adverse_cost = (
            toxicity
            * volatility
            * sqrt(cfg.risk_horizon)
            * (1.5 + 2.5 * self.risk_score)
        )

        # Increase inventory penalty during unstable markets.
        inventory_weight = (
            0.25
            + 0.65 * self.risk_score
            + 0.50 * inventory_ratio
            + 0.25 * clamp(
                drawdown / 10.0,
                0.0,
                1.0,
            )
        )

        original_distance = abs(
            original_price - mid
        )

        optimal_distance = (
            1.0 / self.arrival_decay
            + mid * self.fee_rate
            + adverse_cost
        )

        distances = {
            cfg.min_half_spread,
            market.spread * 0.50,
            market.spread * 0.75,
            original_distance * 0.75,
            original_distance,
            original_distance * 1.25,
            optimal_distance * 0.75,
            optimal_distance,
            optimal_distance * 1.25,
            volatility,
            volatility * 1.50,
            volatility * 2.0,
        }

        quantities = {
            original_quantity * 0.50,
            original_quantity * 0.75,
            original_quantity,
        }

        if reducing_inventory:

            quantities.add(
                min(
                    abs(inventory),
                    original_quantity,
                )
            )

        best_score = 0.0
        best_price = original_price
        best_quantity = 0.0

        for raw_distance in sorted(distances):

            distance = clamp(
                raw_distance,
                cfg.min_half_spread,
                cfg.max_half_spread,
            )

            price = mid - direction * distance

            if not isfinite(price) or price <= 0:
                continue

            if direction == 1 and price >= market.ask:
                continue

            if direction == -1 and price <= market.bid:
                continue

            fee = price * self.fee_rate

            expected_price_edge = (
                direction * (forecast - price)
            )

            fill_probability = exp(
                -self.arrival_decay * distance
            )

            for quantity in sorted(quantities):

                if quantity <= 0:
                    continue

                quantity = min(
                    quantity,
                    original_quantity,
                    cfg.base_quantity,
                )

                new_inventory = (
                    inventory + direction * quantity
                )

                if (
                    abs(new_inventory)
                    > cfg.inventory_reference
                ):
                    continue

                if (
                    toxicity
                    >= cfg.selective_toxicity_threshold
                ):

                    if not reducing_inventory:
                        continue

                    if quantity > abs(inventory):
                        continue

                inventory_cost = (
                    inventory_weight
                    * volatility
                    * (
                        new_inventory ** 2
                        - inventory ** 2
                    )
                    / cfg.inventory_reference
                )

                expected_trade_profit = (
                    quantity
                    * (
                        expected_price_edge
                        - fee
                        - adverse_cost
                    )
                )

                score = fill_probability * (
                    expected_trade_profit
                    - inventory_cost
                )

                if score > best_score:

                    best_score = score
                    best_price = price
                    best_quantity = quantity

        return (
            best_price,
            best_quantity,
            best_score,
        )

    def propose(
        self,
        market,
        signals,
        portfolio,
        toxicity=0.0,
    ):
        cfg = self.config

        # Update V2 risk estimates and regime state.
        protected = super().propose(
            market,
            signals,
            portfolio,
            toxicity,
        )

        self.expected_bid_profit = 0.0
        self.expected_ask_profit = 0.0

        # Never override defensive or recovery restrictions.
        if self.mode in (
            "DEFENSE",
            "RECOVERY",
            "WARMUP",
        ):
            return protected

        # Obtain original market-making proposal.
        original = MarketMakingStrategy.propose(
            self,
            market,
            signals,
            portfolio,
            toxicity,
        )

        mid = market.mid_price
        inventory = portfolio.inventory

        equity = portfolio.equity(mid)

        drawdown = max(
            0.0,
            self.peak_equity - equity,
        )

        inventory_ratio = clamp(
            abs(inventory) / cfg.inventory_reference,
            0.0,
            1.0,
        )

        # Increase participation in favorable regimes.
        if self.mode == "CAPTURE":

            size_factor = clamp(
                self.profit_aggression
                * (1.0 - 0.50 * self.risk_score),
                0.50,
                1.0,
            )

        else:

            size_factor = clamp(
                self.profit_aggression
                * (1.0 - 0.65 * self.risk_score),
                0.35,
                1.0,
            )

        bid_limit = (
            original.bid_quantity * size_factor
        )

        ask_limit = (
            original.ask_quantity * size_factor
        )

        # Penalize inventory accumulation.
        inventory_factor = clamp(
            1.0 - 1.50 * inventory_ratio,
            0.0,
            1.0,
        )

        if inventory > 0:
            bid_limit *= inventory_factor

        elif inventory < 0:
            ask_limit *= inventory_factor

        # Preserve V2 side restrictions.
        if protected.bid_quantity <= 0:
            bid_limit = 0.0

        if protected.ask_quantity <= 0:
            ask_limit = 0.0

        # Retain V2 profit protection during elevated risk.
        pnl = equity - self.initial_equity

        if pnl > 0 and self.risk_score >= 0.25:

            protection_factor = clamp(
                1.0 - pnl / 20.0,
                0.35,
                1.0,
            )

            if inventory >= 0:
                bid_limit *= protection_factor

            if inventory <= 0:
                ask_limit *= protection_factor

        (
            bid,
            bid_quantity,
            bid_score,
        ) = self._optimize_side(
            market=market,
            signals=signals,
            inventory=inventory,
            toxicity=toxicity,
            original_price=protected.bid_price,
            original_quantity=bid_limit,
            direction=1,
            drawdown=drawdown,
        )

        (
            ask,
            ask_quantity,
            ask_score,
        ) = self._optimize_side(
            market=market,
            signals=signals,
            inventory=inventory,
            toxicity=toxicity,
            original_price=protected.ask_price,
            original_quantity=ask_limit,
            direction=-1,
            drawdown=drawdown,
        )

        self.expected_bid_profit = bid_score
        self.expected_ask_profit = ask_score

        # Preserve passive quotes.
        buffer = max(
            0.000001,
            cfg.min_half_spread * 0.10,
        )

        bid = min(
            bid,
            market.ask - buffer,
        )

        ask = max(
            ask,
            market.bid + buffer,
        )

        if not (
            isfinite(bid)
            and isfinite(ask)
            and 0 < bid < ask
        ):
            return protected

        return replace(
            protected,
            reservation_price=bid + (ask - bid) / 2,
            half_spread=(ask - bid) / 2,
            bid_price=bid,
            ask_price=ask,
            bid_quantity=clamp(
                bid_quantity,
                0.0,
                cfg.base_quantity,
            ),
            ask_quantity=clamp(
                ask_quantity,
                0.0,
                cfg.base_quantity,
            ),
        )