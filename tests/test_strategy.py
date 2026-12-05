"""Tests for adaptive market-making quote generation."""

import pytest

from mm.strategy import (
    MarketMakingStrategy,
    StrategyConfig,
)
from mm.signals import MarketSignals
from mm.types import MarketSnapshot, PortfolioState


@pytest.fixture
def market():
    return MarketSnapshot(
        0, 99.95, 100.05, 20, 20
    )


@pytest.fixture
def signals():
    return MarketSignals(
        0.1, 0, 0, 0, 100, 10
    )


@pytest.fixture
def strategy():
    return MarketMakingStrategy()


def test_neutral_quote(strategy, market, signals):
    intent = strategy.propose(
        market,
        signals,
        PortfolioState(),
    )

    assert intent.bid_price < 100
    assert intent.ask_price > 100
    assert intent.bid_quantity == 1
    assert intent.ask_quantity == 1


def test_long_inventory_lowers_reservation(
    strategy, market, signals
):
    neutral = strategy.propose(
        market, signals, PortfolioState()
    )

    long = strategy.propose(
        market,
        signals,
        PortfolioState(10000, 5),
    )

    assert long.reservation_price < neutral.reservation_price


def test_short_inventory_raises_reservation(
    strategy, market, signals
):
    neutral = strategy.propose(
        market, signals, PortfolioState()
    )

    short = strategy.propose(
        market,
        signals,
        PortfolioState(10000, -5),
    )

    assert short.reservation_price > neutral.reservation_price


def test_toxicity_widens_spread(
    strategy, market, signals
):
    spreads = [
        strategy.propose(
            market,
            signals,
            PortfolioState(),
            toxicity,
        ).half_spread
        for toxicity in (0, 0.2, 0.5, 0.8, 1)
    ]

    assert spreads == sorted(spreads)
    assert spreads[-1] > spreads[0]


def test_nonlinear_spread_protection(
    market, signals
):
    old = MarketMakingStrategy(
        StrategyConfig(
            enable_adaptive_protection=False
        )
    )

    new = MarketMakingStrategy()

    portfolio = PortfolioState()

    a = old.propose(
        market, signals, portfolio, 0.5
    )

    b = new.propose(
        market, signals, portfolio, 0.5
    )

    assert b.half_spread > a.half_spread


def test_long_inventory_reduces_buy_quantity(
    strategy, market, signals
):
    intent = strategy.propose(
        market,
        signals,
        PortfolioState(10000, 8),
        0.5,
    )

    assert intent.bid_quantity == pytest.approx(0.4375)
    assert intent.ask_quantity == pytest.approx(0.625)


def test_short_inventory_reduces_sell_quantity(
    strategy, market, signals
):
    intent = strategy.propose(
        market,
        signals,
        PortfolioState(10000, -8),
        0.5,
    )

    assert intent.bid_quantity == pytest.approx(0.625)
    assert intent.ask_quantity == pytest.approx(0.4375)


@pytest.mark.parametrize(
    "inventory,expected_bid,expected_ask",
    [
        (-8, 0.325, 0),
        (0, 0, 0),
        (8, 0, 0.325),
        (-0.1, 0.1, 0),
        (0.1, 0, 0.1),
    ],
)
def test_extreme_toxicity_selective_quotes(
    strategy,
    market,
    signals,
    inventory,
    expected_bid,
    expected_ask,
):
    intent = strategy.propose(
        market,
        signals,
        PortfolioState(10000, inventory),
        0.9,
    )

    assert intent.bid_quantity == pytest.approx(
        expected_bid
    )

    assert intent.ask_quantity == pytest.approx(
        expected_ask
    )


@pytest.mark.parametrize(
    "toxicity",
    [-0.1, 1.1, float("nan"), float("inf")],
)
def test_invalid_toxicity(
    strategy, market, signals, toxicity
):
    with pytest.raises(ValueError):
        strategy.propose(
            market,
            signals,
            PortfolioState(),
            toxicity,
        )


def test_invalid_spread_configuration():
    with pytest.raises(ValueError):
        StrategyConfig(
            min_half_spread=10,
            max_half_spread=1,
        )