"""Five-strategy arena with expected-edge optimization."""

from mm.arena import ArenaConfig
from mm.arena import ArenaTrader
from mm.arena import TradingArena as BaseArena
from mm.profit_strategy import ProfitAwareStrategy


class EdgeTrader(ArenaTrader):
    """Independent profit-optimized market maker."""

    def __init__(self, config):
        super().__init__("nexus_hybrid", config)

        self.name = "nexus_edge"

        self.agent._strategy = ProfitAwareStrategy(
            config=self.agent_config.strategy,
            fee_rate=config.fee_rate,
            arrival_decay=config.fill_sensitivity,
            adverse_weight=3.0,
            inventory_weight=0.30,
        )

    def explain(self):
        result = super().explain()

        if result["mode"] == "ACTIVE":
            result["reason"] = (
                "Selecting quotes using expected net edge, "
                "fill likelihood, fees and inventory cost."
            )

        elif result["mode"] == "CAUTIOUS":
            result["reason"] = (
                "Expected-edge optimization under elevated "
                "toxicity and inventory risk."
            )

        return result


class TradingArena(BaseArena):
    """Original arena extended with NEXUS Edge."""

    def reset(self, seed=None):
        with self._lock:
            super().reset(seed)

            self._traders["nexus_edge"] = EdgeTrader(
                self.config
            )

            return self.state()