"""Tests for online adverse-selection detection."""

import pytest

from mm.toxicity import ToxicityDetector
from mm.types import Trade, Fill, Side


def test_initial_toxicity():
    detector = ToxicityDetector()
    state = detector.state()

    assert state.score == 0
    assert state.trade_count == 0
    assert state.markout_count == 0


def test_persistent_buy_flow():
    detector = ToxicityDetector()

    for i in range(100):
        detector.on_trade(
            Trade(i, 100, 1, Side.BUY)
        )

    state = detector.state()

    assert state.signed_flow > 0.9
    assert state.flow_score > 0.9


def test_persistent_sell_flow():
    detector = ToxicityDetector()

    for i in range(100):
        detector.on_trade(
            Trade(i, 100, 1, Side.SELL)
        )

    state = detector.state()

    assert state.signed_flow < -0.9
    assert state.flow_score > 0.9


def test_alternating_flow_is_balanced():
    detector = ToxicityDetector()

    for i in range(100):
        side = Side.BUY if i % 2 == 0 else Side.SELL

        detector.on_trade(
            Trade(i, 100, 1, side)
        )

    assert detector.state().flow_score < 0.2


@pytest.mark.parametrize(
    "side,future_mid",
    [
        (Side.BUY, 99.90),
        (Side.SELL, 100.10),
    ],
)
def test_repeated_adverse_markouts(side, future_mid):
    detector = ToxicityDetector()

    for i in range(30):
        detector.on_markout(
            Fill(i, side, 100, 1, 0.01),
            future_mid,
            i + 1,
        )

    state = detector.state()

    assert state.adverse_frequency > 0.9
    assert state.adverse_severity > 0.9
    assert state.markout_score > 0.9
    assert state.score > 0.5
    assert state.markout_count == 30


def test_favourable_markouts():
    detector = ToxicityDetector()

    for i in range(30):
        detector.on_markout(
            Fill(i, Side.BUY, 100, 1, 0.01),
            100.20,
            i + 1,
        )

    assert detector.state().markout_score == 0


def test_persistent_volatility_detection():
    detector = ToxicityDetector()

    for _ in range(500):
        detector.on_market(0.15)

    state = detector.state()

    assert state.persistent_volatility > 0.9
    assert state.shock_score > 0


def test_out_of_order_trade():
    detector = ToxicityDetector()

    detector.on_trade(
        Trade(10, 100, 1, Side.BUY)
    )

    with pytest.raises(ValueError):
        detector.on_trade(
            Trade(9, 100, 1, Side.SELL)
        )

    assert detector.state().trade_count == 1


@pytest.mark.parametrize("observed_at", [9, 10])
def test_markout_requires_future_observation(observed_at):
    detector = ToxicityDetector()

    with pytest.raises(ValueError):
        detector.on_markout(
            Fill(10, Side.BUY, 100, 1),
            99,
            observed_at,
        )


@pytest.mark.parametrize(
    "volatility",
    [0, -1, float("nan"), float("inf")],
)
def test_invalid_volatility(volatility):
    detector = ToxicityDetector()

    with pytest.raises(ValueError):
        detector.on_market(volatility)


def test_toxicity_reset():
    detector = ToxicityDetector()

    detector.on_trade(
        Trade(0, 100, 1, Side.BUY)
    )

    detector.on_market(0.5)

    detector.on_markout(
        Fill(0, Side.BUY, 100, 1),
        99,
        1,
    )

    detector.reset()

    state = detector.state()

    assert state.score == 0
    assert state.trade_count == 0
    assert state.markout_count == 0
    assert state.adverse_frequency == 0
    assert state.adverse_severity == 0