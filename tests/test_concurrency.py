"""Concurrent execution and shared-state safety tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from mm.book import OrderBook
from mm.execution import ExecutionEngine
from mm.toxicity import ToxicityDetector
from mm.types import (
    MarketSnapshot,
    Quote,
    Trade,
    Side,
)


def test_concurrent_fills_cannot_overfill():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    def execute(_):
        return engine.execute(
            order.order_id,
            Side.BUY,
            0.1,
            1,
        )

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(execute, range(100)))

    fills = [
        fill for fill in results
        if fill is not None
    ]

    assert sum(
        fill.quantity for fill in fills
    ) == pytest.approx(1)

    assert engine.portfolio.inventory == (
        pytest.approx(1)
    )

    assert engine.active_order.quote.bid_quantity == 0

    assert engine.stats().fill_count == 10

    assert engine.portfolio.cash == pytest.approx(
        10000 - 99 - 0.0099
    )


def test_concurrent_two_sided_execution():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    def execute(i):
        side = Side.BUY if i % 2 == 0 else Side.SELL

        return engine.execute(
            order.order_id,
            side,
            0.1,
            1,
        )

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(execute, range(200)))

    stats = engine.stats()

    assert stats.buy_count == 10
    assert stats.sell_count == 10
    assert stats.fill_count == 20

    assert engine.portfolio.inventory == 0
    assert engine.active_order is None

    assert engine.pnl(100) == pytest.approx(1.98)


def test_cancel_and_fill_race():
    for _ in range(30):

        engine = ExecutionEngine()

        order = engine.replace_quote(
            Quote(99, 101, 1, 1),
            0,
        )

        barrier = Barrier(2)

        def execute():
            barrier.wait(timeout=5)

            return engine.execute(
                order.order_id,
                Side.BUY,
                1,
                1,
            )

        def cancel():
            barrier.wait(timeout=5)
            engine.cancel_all(1)

        with ThreadPoolExecutor(max_workers=2) as pool:

            fill_future = pool.submit(execute)
            cancel_future = pool.submit(cancel)

            fill = fill_future.result(timeout=10)
            cancel_future.result(timeout=10)

        assert engine.active_order is None

        if fill is None:
            assert engine.portfolio.inventory == 0
            assert engine.stats().fill_count == 0

        else:
            assert engine.portfolio.inventory == 1
            assert engine.stats().fill_count == 1

        assert engine.execute(
            order.order_id,
            Side.BUY,
            1,
            2,
        ) is None


def test_concurrent_liquidation_is_atomic():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 5, 5),
        0,
    )

    engine.execute(
        order.order_id,
        Side.BUY,
        5,
        1,
    )

    def liquidate(_):
        return engine.liquidate(95, 96, 2)

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(
            pool.map(liquidate, range(100))
        )

    fills = [
        fill for fill in results
        if fill is not None
    ]

    assert len(fills) == 1
    assert fills[0].quantity == 5

    assert engine.portfolio.inventory == 0
    assert engine.active_order is None

    assert engine.stats().fill_count == 2

    assert engine.pnl(95.5) == pytest.approx(
        -20.097
    )


def test_concurrent_book_updates():
    book = OrderBook()

    def update(i):

        return book.update(
            MarketSnapshot(
                0,
                99,
                101,
                i + 1,
                20,
            )
        )

    with ThreadPoolExecutor(max_workers=16) as pool:
        features = list(
            pool.map(update, range(500))
        )

    assert book.update_count == 500

    for feature in features:
        assert feature.mid_price == 100
        assert -1 <= feature.imbalance <= 1
        assert 99 <= feature.microprice <= 101


def test_concurrent_toxicity_updates():
    detector = ToxicityDetector()

    def update(_):

        detector.on_trade(
            Trade(0, 100, 1, Side.BUY)
        )

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(update, range(500)))

    state = detector.state()

    assert state.trade_count == 500
    assert state.signed_flow > 0.99
    assert 0 <= state.score <= 1