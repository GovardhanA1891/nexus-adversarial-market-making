"""Integrated adaptive adversarial market-making agent."""

from dataclasses import dataclass
from threading import RLock

from mm.book import OrderBook, BookFeatures
from mm.signals import (
    SignalEngine,
    SignalConfig,
    MarketSignals,
)
from mm.toxicity import (
    ToxicityDetector,
    ToxicityConfig,
    ToxicityState,
)
from mm.strategy import (
    MarketMakingStrategy,
    StrategyConfig,
    QuoteIntent,
)
from mm.risk import (
    RiskManager,
    RiskConfig,
    RiskDecision,
)
from mm.types import (
    MarketSnapshot,
    PortfolioState,
    Trade,
    Fill,
    Quote,
)


@dataclass(frozen=True, slots=True)
class AgentConfig:

    signals: SignalConfig = SignalConfig()
    toxicity: ToxicityConfig = ToxicityConfig()
    strategy: StrategyConfig = StrategyConfig()
    risk: RiskConfig = RiskConfig()

    enable_toxicity: bool = True
    enable_directional_signals: bool = True


@dataclass(frozen=True, slots=True)
class AgentDecision:

    timestamp: float
    features: BookFeatures
    signals: MarketSignals
    toxicity: ToxicityState
    intent: QuoteIntent
    risk: RiskDecision

    @property
    def quote(self) -> Quote | None:
        return self.risk.quote

    @property
    def halted(self) -> bool:
        return self.risk.halted


class MarketMakingAgent:
    """Coordinates signals, strategy and mandatory risk checks."""

    def __init__(
        self,
        config: AgentConfig | None = None,
    ) -> None:

        self.config = config or AgentConfig()

        self._lock = RLock()

        self._book = OrderBook()

        self._signals = SignalEngine(
            self.config.signals
        )

        self._toxicity = ToxicityDetector(
            self.config.toxicity
        )

        self._strategy = MarketMakingStrategy(
            self.config.strategy
        )

        self._risk = RiskManager(
            self.config.risk
        )

        self._decision_count = 0

        self._last_decision: AgentDecision | None = None
        self._last_event_timestamp: float | None = None

    @property
    def decision_count(self) -> int:

        with self._lock:
            return self._decision_count

    @property
    def last_decision(self) -> AgentDecision | None:

        with self._lock:
            return self._last_decision

    @property
    def halted(self) -> bool:

        with self._lock:
            return self._risk.halted

    def _check_timestamp(
        self,
        timestamp: float,
    ) -> None:

        if (
            self._last_event_timestamp is not None
            and timestamp < self._last_event_timestamp
        ):
            raise ValueError("Out-of-order agent event")

    def on_trade(self, trade: Trade) -> None:

        if not isinstance(trade, Trade):
            raise TypeError("Expected Trade")

        with self._lock:

            self._check_timestamp(trade.timestamp)

            self._toxicity.on_trade(trade)

            self._last_event_timestamp = trade.timestamp

    def on_markout(
        self,
        fill: Fill,
        future_mid: float,
        observed_at: float,
    ) -> None:

        with self._lock:

            self._check_timestamp(observed_at)

            self._toxicity.on_markout(
                fill,
                future_mid,
                observed_at,
            )

            self._last_event_timestamp = observed_at

    def on_market(
        self,
        market: MarketSnapshot,
        portfolio: PortfolioState,
    ) -> AgentDecision:

        if not isinstance(market, MarketSnapshot):
            raise TypeError("Expected MarketSnapshot")

        if not isinstance(portfolio, PortfolioState):
            raise TypeError("Expected PortfolioState")

        with self._lock:

            self._check_timestamp(market.timestamp)

            try:

                # Stage 1: Extract order book features.
                features = self._book.update(market)

                # Stage 2: Estimate adaptive market signals.
                signals = self._signals.update(features)

                # Stage 3: Estimate adverse-selection risk.
                self._toxicity.on_market(
                    signals.volatility
                )

                toxicity = self._toxicity.state()

                toxicity_score = (
                    toxicity.score
                    if self.config.enable_toxicity
                    else 0.0
                )

                strategy_signals = signals

                # Optional ablation of directional signals.
                if not self.config.enable_directional_signals:

                    strategy_signals = MarketSignals(
                        volatility=signals.volatility,
                        momentum=0.0,
                        smoothed_ofi=0.0,
                        book_imbalance=0.0,
                        fair_price=features.mid_price,
                        observations=signals.observations,
                    )

                # Stage 4: Generate proposed quotes.
                intent = self._strategy.propose(
                    market=market,
                    signals=strategy_signals,
                    portfolio=portfolio,
                    toxicity=toxicity_score,
                )

                # Stage 5: Mandatory safety validation.
                risk = self._risk.validate(
                    intent=intent,
                    market=market,
                    portfolio=portfolio,
                )

                decision = AgentDecision(
                    timestamp=market.timestamp,
                    features=features,
                    signals=signals,
                    toxicity=toxicity,
                    intent=intent,
                    risk=risk,
                )

                self._decision_count += 1
                self._last_decision = decision
                self._last_event_timestamp = market.timestamp

                return decision

            except Exception:

                # Fail closed if the pipeline fails.
                self._risk.halt("Agent pipeline failure")
                self._last_decision = None

                raise

    def emergency_stop(
        self,
        reason: str = "Manual emergency stop",
    ) -> None:

        with self._lock:

            self._risk.halt(reason)
            self._last_decision = None
