"""Property-based invariant tests."""

from math import isfinite

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from mm.types import (
    MarketSnapshot,
    PortfolioState,
    Quote,
    Trade,
    Side,
)

from mm.book import OrderBook
from mm.signals import MarketSignals
from mm.strategy import MarketMakingStrategy
from mm.risk import RiskManager
from mm.execution import ExecutionEngine
from mm.toxicity import ToxicityDetector


@settings(max_examples=200, deadline=None)
@given(
    bid=st.floats(1, 10000),
    spread=st.floats(0.01, 10),
    bid_size=st.floats(0, 100000),
    ask_size=st.floats(0, 100000),
)
def test_microprice_and_imbalance_bounds(
    bid, spread, bid_size, ask_size
):
    market = MarketSnapshot(
        0, bid, bid + spread, bid_size, ask_size
    )

    features = OrderBook().update(market)

    assert market.bid <= market.microprice <= market.ask
    assert -1 <= features.imbalance <= 1
    assert isfinite(features.microprice)
    assert isfinite(features.imbalance)


@settings(max_examples=200, deadline=None)
@given(
    inventory=st.integers(-10000, 10000),
    toxicity=st.floats(0, 1),
    volatility=st.floats(0.01, 2),
    momentum=st.floats(-1, 1),
)
def test_strategy_and_risk_invariants(
    inventory, toxicity, volatility, momentum
):
    inventory = inventory / 1000

    market = MarketSnapshot(
        0, 99.95, 100.05, 20, 20
    )

    signals = MarketSignals(
        volatility, momentum, 0, 0, 100, 10
    )

    portfolio = PortfolioState(10000, inventory)

    strategy = MarketMakingStrategy()
    risk = RiskManager()

    intent = strategy.propose(
        market, signals, portfolio, toxicity
    )

    assert intent.half_spread > 0
    assert intent.bid_price < intent.ask_price
    assert intent.bid_quantity >= 0
    assert intent.ask_quantity >= 0

    result = risk.validate(
        intent, market, portfolio
    )

    quote = result.quote

    if quote is None:
        return

    assert not result.halted
    assert 0 < quote.bid < quote.ask

    assert quote.bid < market.ask
    assert quote.ask > market.bid

    assert 0 <= quote.bid_quantity <= 1
    assert 0 <= quote.ask_quantity <= 1

    assert inventory + quote.bid_quantity <= 10
    assert inventory - quote.ask_quantity >= -10

    assert quote.bid * quote.bid_quantity <= 500
    assert quote.ask * quote.ask_quantity <= 500


@settings(max_examples=200, deadline=None)
@given(
    inventory=st.integers(-10000, 10000),
    toxicity=st.floats(0.70, 1),
)
def test_extreme_toxicity_never_increases_exposure(
    inventory, toxicity
):
    inventory = inventory / 1000

    strategy = MarketMakingStrategy()

    market = MarketSnapshot(
        0, 99.95, 100.05, 20, 20
    )

    signals = MarketSignals(
        0.1, 0, 0, 0, 100, 10
    )

    intent = strategy.propose(
        market,
        signals,
        PortfolioState(10000, inventory),
        toxicity,
    )

    if inventory > 0:
        assert intent.bid_quantity == 0
        assert intent.ask_quantity <= inventory

    elif inventory < 0:
        assert intent.ask_quantity == 0
        assert intent.bid_quantity <= abs(inventory)

    else:
        assert intent.bid_quantity == 0
        assert intent.ask_quantity == 0


@settings(max_examples=200, deadline=None)
@given(
    quantity=st.integers(1, 10000),
    requested=st.integers(1, 20000),
    side=st.sampled_from([Side.BUY, Side.SELL]),
)
def test_execution_never_overfills(
    quantity, requested, side
):
    quantity = quantity / 1000
    requested = requested / 1000

    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, quantity, quantity),
        0,
    )

    fill = engine.execute(
        order.order_id,
        side,
        requested,
        1,
    )

    assert fill is not None

    expected = min(quantity, requested)

    assert fill.quantity == pytest.approx(expected)
    assert abs(engine.portfolio.inventory) <= 10

    assert abs(engine.portfolio.inventory) == (
        pytest.approx(expected)
    )

    direction = 1 if side == Side.BUY else -1

    expected_cash = (
        10000
        - direction * fill.price * fill.quantity
        - fill.fee
    )

    assert engine.portfolio.cash == pytest.approx(
        expected_cash,
        rel=0,
        abs=1e-8,
    )


@settings(max_examples=200, deadline=None)
@given(
    quantity=st.integers(1, 10000),
    side=st.sampled_from([Side.BUY, Side.SELL]),
    bid=st.integers(5000, 15000),
)
def test_liquidation_always_flattens_inventory(
    quantity, side, bid
):
    quantity = quantity / 1000
    bid = bid / 100
    ask = bid + 0.10

    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, quantity, quantity),
        0,
    )

    engine.execute(
        order.order_id,
        side,
        quantity,
        1,
    )

    fill = engine.liquidate(bid, ask, 2)

    assert fill is not None
    assert fill.quantity == pytest.approx(quantity)

    assert engine.portfolio.inventory == 0
    assert engine.active_order is None

    before = engine.stats()

    assert engine.liquidate(bid, ask, 3) is None
    assert engine.stats() == before


@settings(max_examples=100, deadline=None)
@given(
    sides=st.lists(
        st.sampled_from([Side.BUY, Side.SELL]),
        min_size=1,
        max_size=100,
    ),
    volatility=st.floats(0.001, 10),
)
def test_toxicity_score_remains_bounded(
    sides, volatility
):
    detector = ToxicityDetector()

    for i, side in enumerate(sides):

        detector.on_trade(
            Trade(i, 100, 1, side)
        )

        detector.on_market(volatility)

        state = detector.state()

        assert 0 <= state.score <= 1
        assert 0 <= state.flow_score <= 1
        assert 0 <= state.shock_score <= 1
        assert 0 <= state.markout_score <= 1

        assert -1 <= state.signed_flow <= 1
        assert isfinite(state.score)