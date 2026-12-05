"""Execution, accounting and liquidation tests."""

import pytest

from mm.execution import (
    ExecutionConfig,
    ExecutionEngine,
)
from mm.types import Quote, Side


def test_initial_portfolio():
    engine = ExecutionEngine()

    assert engine.portfolio.cash == 10000
    assert engine.portfolio.inventory == 0
    assert engine.active_order is None


def test_profitable_round_trip():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    buy = engine.execute(
        order.order_id,
        Side.BUY,
        1,
        1,
    )

    sell = engine.execute(
        order.order_id,
        Side.SELL,
        1,
        2,
    )

    assert buy is not None
    assert sell is not None

    assert buy.fee == pytest.approx(0.0099)
    assert sell.fee == pytest.approx(0.0101)

    assert engine.portfolio.inventory == 0
    assert engine.portfolio.cash == pytest.approx(
        10001.98
    )

    assert engine.pnl(100) == pytest.approx(1.98)

    stats = engine.stats()

    assert stats.fill_count == 2
    assert stats.buy_count == 1
    assert stats.sell_count == 1
    assert stats.total_fees == pytest.approx(0.02)


def test_partial_fill():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    fill = engine.execute(
        order.order_id,
        Side.BUY,
        0.4,
        1,
    )

    assert fill.quantity == pytest.approx(0.4)

    assert engine.active_order.quote.bid_quantity == (
        pytest.approx(0.6)
    )

    assert engine.portfolio.inventory == (
        pytest.approx(0.4)
    )


def test_overfill_is_clipped():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    engine.execute(
        order.order_id, Side.BUY, 0.4, 1
    )

    fill = engine.execute(
        order.order_id, Side.BUY, 5, 2
    )

    assert fill.quantity == pytest.approx(0.6)

    extra = engine.execute(
        order.order_id, Side.BUY, 1, 3
    )

    assert extra is None
    assert engine.portfolio.inventory == pytest.approx(1)


def test_stale_order_cannot_execute():
    engine = ExecutionEngine()

    old = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    new = engine.replace_quote(
        Quote(98, 102, 1, 1),
        1,
    )

    assert old.order_id != new.order_id

    fill = engine.execute(
        old.order_id,
        Side.BUY,
        1,
        2,
    )

    assert fill is None
    assert engine.portfolio.inventory == 0


def test_cancelled_order_cannot_execute():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    engine.cancel_all(1)

    assert engine.active_order is None

    fill = engine.execute(
        order.order_id,
        Side.BUY,
        1,
        2,
    )

    assert fill is None
    assert engine.stats().fill_count == 0


def test_inventory_limit_enforced():
    engine = ExecutionEngine(
        ExecutionConfig(max_inventory=1)
    )

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    engine.execute(
        order.order_id,
        Side.BUY,
        1,
        1,
    )

    with pytest.raises(ValueError):
        engine.replace_quote(
            Quote(99, 101, 1, 1),
            2,
        )

    assert engine.portfolio.inventory == 1


def test_out_of_order_execution_rejected():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        10,
    )

    with pytest.raises(ValueError):
        engine.execute(
            order.order_id,
            Side.BUY,
            1,
            9,
        )

    assert engine.portfolio.inventory == 0


def test_long_inventory_liquidation():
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

    fill = engine.liquidate(
        bid=95,
        ask=96,
        timestamp=2,
    )

    assert fill.side == Side.SELL
    assert fill.price == 95
    assert fill.quantity == 5
    assert fill.fee == pytest.approx(0.0475)

    assert engine.portfolio.inventory == 0
    assert engine.active_order is None

    assert engine.pnl(95.5) == pytest.approx(
        -20.097
    )


def test_short_inventory_liquidation():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 5, 5),
        0,
    )

    engine.execute(
        order.order_id,
        Side.SELL,
        5,
        1,
    )

    fill = engine.liquidate(
        bid=104,
        ask=105,
        timestamp=2,
    )

    assert fill.side == Side.BUY
    assert fill.price == 105
    assert fill.quantity == 5
    assert fill.fee == pytest.approx(0.0525)

    assert engine.portfolio.inventory == 0
    assert engine.active_order is None

    assert engine.pnl(104.5) == pytest.approx(
        -20.103
    )


def test_liquidation_is_idempotent():
    engine = ExecutionEngine()

    order = engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    engine.execute(
        order.order_id,
        Side.BUY,
        1,
        1,
    )

    engine.liquidate(95, 96, 2)

    before = engine.stats()

    result = engine.liquidate(95, 96, 3)

    after = engine.stats()

    assert result is None
    assert before == after
    assert engine.portfolio.inventory == 0


def test_flat_liquidation_cancels_quotes():
    engine = ExecutionEngine()

    engine.replace_quote(
        Quote(99, 101, 1, 1),
        0,
    )

    result = engine.liquidate(99, 101, 1)

    assert result is None
    assert engine.active_order is None
    assert engine.stats().fill_count == 0


@pytest.mark.parametrize(
    "bid,ask",
    [
        (101, 99),
        (100, 100),
        (0, 101),
        (float("nan"), 101),
    ],
)
def test_invalid_liquidation_prices(bid, ask):
    engine = ExecutionEngine()

    before = engine.stats()

    with pytest.raises(ValueError):
        engine.liquidate(bid, ask, 0)

    assert engine.stats() == before