"""Tests for online market signal estimation."""

from math import isfinite

import pytest

from mm.book import OrderBook
from mm.signals import SignalConfig, SignalEngine
from mm.types import MarketSnapshot


def test_initial_signals():
    book = OrderBook()
    engine = SignalEngine()

    features = book.update(
        MarketSnapshot(0, 99, 101, 10, 10)
    )

    signals = engine.update(features)

    assert signals.volatility > 0
    assert signals.momentum == 0
    assert signals.fair_price == pytest.approx(100)
    assert signals.observations == 1


def test_volatility_increases_after_shock():
    book = OrderBook()
    engine = SignalEngine()

    first = engine.update(
        book.update(
            MarketSnapshot(0, 99, 101, 10, 10)
        )
    )

    second = engine.update(
        book.update(
            MarketSnapshot(1, 104, 106, 10, 10)
        )
    )

    assert second.volatility > first.volatility
    assert second.momentum > 0


def test_negative_momentum():
    book = OrderBook()
    engine = SignalEngine()

    engine.update(
        book.update(
            MarketSnapshot(0, 99, 101, 10, 10)
        )
    )

    signals = engine.update(
        book.update(
            MarketSnapshot(1, 94, 96, 10, 10)
        )
    )

    assert signals.momentum < 0


def test_fair_price_responds_to_imbalance():
    book = OrderBook()
    engine = SignalEngine()

    signals = engine.update(
        book.update(
            MarketSnapshot(0, 99, 101, 30, 10)
        )
    )

    assert 100 < signals.fair_price < 101


def test_volatility_floor():
    config = SignalConfig()
    engine = SignalEngine(config)
    book = OrderBook()

    for i in range(500):
        signals = engine.update(
            book.update(
                MarketSnapshot(i, 99, 101, 10, 10)
            )
        )

    assert signals.volatility >= config.volatility_floor
    assert isfinite(signals.volatility)
    assert signals.observations == 500


def test_signal_reset():
    book = OrderBook()
    engine = SignalEngine()

    features = book.update(
        MarketSnapshot(0, 99, 101, 10, 10)
    )

    engine.update(features)
    engine.update(features)

    engine.reset()

    signals = engine.update(features)

    assert signals.observations == 1
    assert signals.momentum == 0


@pytest.mark.parametrize(
    "alpha",
    [0, -0.1, 1.1, float("nan"), float("inf")],
)
def test_invalid_alpha(alpha):
    with pytest.raises(ValueError):
        SignalConfig(volatility_alpha=alpha)


def test_invalid_volatility_floor():
    with pytest.raises(ValueError):
        SignalConfig(volatility_floor=0)