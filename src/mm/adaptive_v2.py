"""NEXUS Adaptive V2: risk-aware competitive market making."""

from dataclasses import replace
from math import isfinite

from mm.strategy import MarketMakingStrategy
from mm.profit_strategy import ProfitAwareStrategy


def clamp(value, lower, upper):
    return max(lower, min(upper, value))


class AdaptiveV2Strategy(MarketMakingStrategy):
    """Causal regime detection and inventory-aware quoting."""

    def __init__(
        self,
        config=None,
        fee_rate=0.0001,
        arrival_decay=12.0,
    ):
        super().__init__(config)

        self.fee_rate = fee_rate

        self.profit_engine = ProfitAwareStrategy(
            config=self.config,
            fee_rate=fee_rate,
            arrival_decay=arrival_decay,
            adverse_weight=3.0,
            inventory_weight=0.30,
        )

        self.mode = "WARMUP"

        self.observations = 0
        self.initial_equity = None
        self.peak_equity = None

        self.risk_score = 0.0
        self.previous_mid = None

        self.fast_variance = 0.025 ** 2
        self.slow_variance = 0.025 ** 2

        self.recovery_count = 0
        self.defense_steps = 0

    def _update_market_risk(
        self,
        market,
        signals,
        toxicity,
    ):
        mid = market.mid_price

        if self.previous_mid is not None:

            change = mid - self.previous_mid
            squared_change = change * change

            self.fast_variance = (
                0.80 * self.fast_variance
                + 0.20 * squared_change
            )

            self.slow_variance = (
                0.99 * self.slow_variance
                + 0.01 * squared_change
            )

        self.previous_mid = mid

        fast_volatility = self.fast_variance ** 0.5

        slow_volatility = max(
            0.01,
            self.slow_variance ** 0.5,
        )

        volatility_ratio = (
            fast_volatility / slow_volatility
        )

        volatility_risk = clamp(
            (signals.volatility - 0.025) / 0.10,
            0.0,
            1.0,
        )

        shock_risk = clamp(
            (volatility_ratio - 1.0) / 2.0,
            0.0,
            1.0,
        )

        flow_risk = clamp(
            abs(signals.smoothed_ofi),
            0.0,
            1.0,
        )

        raw_risk = clamp(
            0.50 * toxicity
            + 0.25 * volatility_risk
            + 0.15 * shock_risk
            + 0.10 * flow_risk,
            0.0,
            1.0,
        )

        alpha = (
            0.35
            if raw_risk > self.risk_score
            else 0.08
        )

        self.risk_score = (
            (1.0 - alpha) * self.risk_score
            + alpha * raw_risk
        )

        return volatility_ratio

    def _select_mode(
        self,
        toxicity,
        volatility_ratio,
        inventory_ratio,
        drawdown,
        pnl,
        peak_profit,
    ):
        cfg = self.config

        profit_protection = (
            peak_profit >= 4.0
            and drawdown >= max(
                2.0,
                0.40 * peak_profit,
            )
            and self.risk_score >= 0.25
        )

        danger = (
            toxicity >= cfg.selective_toxicity_threshold
            or self.risk_score >= 0.50
            or volatility_ratio >= 3.0
            or inventory_ratio >= 0.75
            or profit_protection
            or (
                drawdown >= 8.0
                and self.risk_score >= 0.30
            )
        )

        if danger:

            self.mode = "DEFENSE"
            self.recovery_count = 0
            self.defense_steps += 1

            return

        if self.mode == "DEFENSE":

            self.defense_steps += 1

            recovery_safe = (
                self.risk_score < 0.30
                and toxicity < 0.45
                and volatility_ratio < 1.80
                and inventory_ratio < 0.40
            )

            if recovery_safe:
                self.recovery_count += 1
            else:
                self.recovery_count = 0

            if self.recovery_count < 15:
                return

            self.mode = "RECOVERY"
            self.defense_steps = 0

            return

        if self.observations < 20:
            self.mode = "WARMUP"

        elif (
            self.risk_score < 0.18
            and toxicity < 0.25
            and inventory_ratio < 0.40
        ):
            self.mode = "CAPTURE"

        elif (
            pnl < 0
            and drawdown >= 6.0
        ):
            self.mode = "RECOVERY"

        else:
            self.mode = "BALANCED"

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

        if not isfinite(equity):
            raise ValueError("Invalid portfolio equity")

        self.observations += 1

        if self.initial_equity is None:
            self.initial_equity = equity
            self.peak_equity = equity

        self.peak_equity = max(
            self.peak_equity,
            equity,
        )

        pnl = equity - self.initial_equity

        peak_profit = (
            self.peak_equity
            - self.initial_equity
        )

        drawdown = max(
            0.0,
            self.peak_equity - equity,
        )

        inventory_ratio = clamp(
            abs(inventory)
            / cfg.inventory_reference,
            0.0,
            1.0,
        )

        volatility_ratio = (
            self._update_market_risk(
                market,
                signals,
                toxicity,
            )
        )

        self._select_mode(
            toxicity=toxicity,
            volatility_ratio=volatility_ratio,
            inventory_ratio=inventory_ratio,
            drawdown=drawdown,
            pnl=pnl,
            peak_profit=peak_profit,
        )

        self.profit_engine.adverse_weight = (
            2.5 + 3.5 * self.risk_score
        )

        self.profit_engine.inventory_weight = (
            0.25
            + 0.75 * inventory_ratio
            + 0.35 * clamp(
                drawdown / 10.0,
                0.0,
                1.0,
            )
        )

        edge = self.profit_engine.propose(
            market,
            signals,
            portfolio,
            toxicity,
        )

        # Capture more spread in favorable markets.
        if self.mode == "CAPTURE":

            half_spread = max(
                cfg.min_half_spread,
                original.half_spread * 0.90,
                market.spread * 0.45,
            )

            center = (
                mid
                + 0.20 * original.signal_shift
                - original.inventory_shift
            )

            bid = center - half_spread
            ask = center + half_spread

            bid_quantity = original.bid_quantity
            ask_quantity = original.ask_quantity

            size_factor = 1.0

        elif self.mode == "WARMUP":

            bid = original.bid_price
            ask = original.ask_price

            bid_quantity = original.bid_quantity
            ask_quantity = original.ask_quantity

            size_factor = 0.75

        elif self.mode == "BALANCED":

            bid = (
                0.75 * edge.bid_price
                + 0.25 * original.bid_price
            )

            ask = (
                0.75 * edge.ask_price
                + 0.25 * original.ask_price
            )

            bid_quantity = min(
                edge.bid_quantity,
                original.bid_quantity,
            )

            ask_quantity = min(
                edge.ask_quantity,
                original.ask_quantity,
            )

            size_factor = clamp(
                1.0 - 0.40 * self.risk_score,
                0.50,
                1.0,
            )

        elif self.mode == "RECOVERY":

            bid = edge.bid_price
            ask = edge.ask_price

            bid_quantity = edge.bid_quantity
            ask_quantity = edge.ask_quantity

            size_factor = 0.50

        else:

            # Defensive quotes reduce inventory only.
            bid = original.bid_price
            ask = original.ask_price

            bid_quantity = 0.0
            ask_quantity = 0.0

            if inventory > 0:

                ask = min(
                    ask,
                    mid + max(
                        cfg.min_half_spread,
                        market.spread * 0.50,
                    ),
                )

                ask_quantity = min(
                    original.ask_quantity,
                    inventory,
                )

            elif inventory < 0:

                bid = max(
                    bid,
                    mid - max(
                        cfg.min_half_spread,
                        market.spread * 0.50,
                    ),
                )

                bid_quantity = min(
                    original.bid_quantity,
                    abs(inventory),
                )

            size_factor = 1.0

        bid_quantity *= size_factor
        ask_quantity *= size_factor

        # Stronger penalty for increasing inventory.
        inventory_factor = clamp(
            1.0 - 1.50 * inventory_ratio,
            0.0,
            1.0,
        )

        if inventory > 0:

            bid_quantity *= inventory_factor

        elif inventory < 0:

            ask_quantity *= inventory_factor

        # Protect accumulated profit during elevated risk.
        if pnl > 0 and self.risk_score >= 0.25:

            protection_factor = clamp(
                1.0 - pnl / 20.0,
                0.35,
                1.0,
            )

            if inventory >= 0:
                bid_quantity *= protection_factor

            if inventory <= 0:
                ask_quantity *= protection_factor

        # Preserve existing high-toxicity restrictions.
        if original.bid_quantity <= 0:
            bid_quantity = 0.0

        if original.ask_quantity <= 0:
            ask_quantity = 0.0

        if toxicity >= cfg.selective_toxicity_threshold:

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

        # Never submit more than configured base quantity.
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

        # Preserve passive, positive and uncrossed prices.
        tick_buffer = max(
            0.000001,
            cfg.min_half_spread * 0.10,
        )

        bid = min(
            bid,
            market.ask - tick_buffer,
        )

        ask = max(
            ask,
            market.bid + tick_buffer,
        )

        if not (
            isfinite(bid)
            and isfinite(ask)
            and 0 < bid < ask
        ):
            return replace(
                original,
                bid_quantity=0.0,
                ask_quantity=0.0,
            )

        return replace(
            original,
            reservation_price=bid + (ask - bid) / 2,
            half_spread=(ask - bid) / 2,
            bid_price=bid,
            ask_price=ask,
            bid_quantity=bid_quantity,
            ask_quantity=ask_quantity,
        )