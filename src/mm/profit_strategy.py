"""Expected-edge adaptive market-making strategy."""

from dataclasses import replace
from math import exp, sqrt, isfinite

from mm.strategy import MarketMakingStrategy


class ProfitAwareStrategy(MarketMakingStrategy):

    def __init__(
        self,
        config=None,
        fee_rate=0.0001,
        arrival_decay=12.0,
        adverse_weight=1.0,
        inventory_weight=0.10,
    ):
        super().__init__(config)

        parameters = (
            fee_rate,
            arrival_decay,
            adverse_weight,
            inventory_weight,
        )

        if not all(
            isfinite(v) and v >= 0
            for v in parameters
        ):
            raise ValueError("Invalid profit strategy parameters")

        if arrival_decay <= 0:
            raise ValueError("Arrival decay must be positive")

        self.fee_rate = fee_rate
        self.arrival_decay = arrival_decay
        self.adverse_weight = adverse_weight
        self.inventory_weight = inventory_weight

    def _evaluate_side(
        self,
        market,
        signals,
        inventory,
        toxicity,
        original_price,
        original_quantity,
        direction,
    ):
        if original_quantity <= 0:
            return original_price, 0.0

        cfg = self.config

        mid = market.mid_price
        volatility = signals.volatility

        forecast = (
            mid
            + 0.25 * signals.momentum
            + 0.10
            * signals.smoothed_ofi
            * market.spread
        )

        forecast = max(
            mid - market.spread,
            min(
                mid + market.spread,
                forecast,
            ),
        )

        adverse_cost = (
            self.adverse_weight
            * toxicity
            * volatility
            * sqrt(cfg.risk_horizon)
        )

        original_distance = abs(
            original_price - mid
        )

        distances = sorted({
            cfg.min_half_spread,
            market.spread / 2,
            original_distance * 0.75,
            original_distance,
            original_distance * 1.25,
            original_distance * 1.50,
            original_distance * 2.0,
            volatility,
            volatility * 1.5,
            volatility * 2.0,
        })

        best_score = 0.0
        best_price = original_price
        best_quantity = 0.0

        quantities = sorted({
            original_quantity * 0.50,
            original_quantity,
            min(
                cfg.base_quantity,
                original_quantity * 1.25,
            ),
        })

        defensive = (
            toxicity
            >= cfg.selective_toxicity_threshold
        )

        if defensive:
            quantities = [original_quantity]

        for distance in distances:

            distance = max(
                cfg.min_half_spread,
                min(
                    cfg.max_half_spread,
                    distance,
                ),
            )

            price = mid - direction * distance

            if price <= 0:
                continue

            if direction == 1 and price >= market.ask:
                continue

            if direction == -1 and price <= market.bid:
                continue

            fee = price * self.fee_rate

            price_edge = direction * (
                forecast - price
            )

            fill_likelihood = exp(
                -self.arrival_decay * distance
            )

            for quantity in quantities:

                if quantity <= 0:
                    continue

                new_inventory = (
                    inventory + direction * quantity
                )

                if defensive:

                    if direction * inventory >= 0:
                        continue

                    if quantity > abs(inventory):
                        continue

                inventory_cost = (
                    self.inventory_weight
                    * volatility
                    * (
                        new_inventory ** 2
                        - inventory ** 2
                    )
                    / cfg.inventory_reference
                )

                net_edge = quantity * (
                    price_edge
                    - fee
                    - adverse_cost
                )

                score = fill_likelihood * (
                    net_edge - inventory_cost
                )

                if score > best_score:

                    best_score = score
                    best_price = price
                    best_quantity = quantity

        return best_price, best_quantity

    def propose(
        self,
        market,
        signals,
        portfolio,
        toxicity=0.0,
    ):
        original = super().propose(
            market,
            signals,
            portfolio,
            toxicity,
        )

        bid, bid_quantity = self._evaluate_side(
            market=market,
            signals=signals,
            inventory=portfolio.inventory,
            toxicity=toxicity,
            original_price=original.bid_price,
            original_quantity=original.bid_quantity,
            direction=1,
        )

        ask, ask_quantity = self._evaluate_side(
            market=market,
            signals=signals,
            inventory=portfolio.inventory,
            toxicity=toxicity,
            original_price=original.ask_price,
            original_quantity=original.ask_quantity,
            direction=-1,
        )

        if not 0 < bid < ask:
            return original

        return replace(
            original,
            reservation_price=bid + (ask - bid) / 2,
            half_spread=(ask - bid) / 2,
            bid_price=bid,
            ask_price=ask,
            bid_quantity=bid_quantity,
            ask_quantity=ask_quantity,
        )