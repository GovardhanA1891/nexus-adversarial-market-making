"""Order book feature and event-ordering tests."""

import pytest

from mm.book import OrderBook
from mm.types import MarketSnapshot


def snapshot(
    timestamp=0,
    bid=99,
    ask=101,
    bid_size=10,
    ask_size=10,
):
    return MarketSnapshot(
        timestamp,
        bid,
        ask,
        bid_size,
        ask_size,
    )


def test_empty_order_book():
    book = OrderBook()

    with pytest.raises(RuntimeError):
        _ = book.current


def test_first_snapshot():
    book = OrderBook()
    features = book.update(snapshot())

    assert features.mid_price == pytest.approx(100)
    assert features.microprice == pytest.approx(100)
    assert features.imbalance == pytest.approx(0)
    assert features.order_flow_imbalance == 0
    assert features.mid_change == 0
    assert book.update_count == 1


def test_positive_imbalance():
    book = OrderBook()

    features = book.update(
        snapshot(bid_size=30, ask_size=10)
    )

    assert features.imbalance == pytest.approx(0.5)


def test_negative_imbalance():
    book = OrderBook()

    features = book.update(
        snapshot(bid_size=10, ask_size=30)
    )

    assert features.imbalance == pytest.approx(-0.5)


def test_zero_liquidity():
    book = OrderBook()

    features = book.update(
        snapshot(bid_size=0, ask_size=0)
    )

    assert features.imbalance == 0
    assert features.microprice == features.mid_price


def test_positive_order_flow():
    book = OrderBook()

    book.update(snapshot())

    features = book.update(
        snapshot(
            timestamp=1,
            bid_size=30,
            ask_size=10,
        )
    )

    assert features.order_flow_imbalance > 0


def test_negative_order_flow():
    book = OrderBook()

    book.update(snapshot())

    features = book.update(
        snapshot(
            timestamp=1,
            bid_size=10,
            ask_size=30,
        )
    )

    assert features.order_flow_imbalance < 0


def test_mid_price_change():
    book = OrderBook()

    book.update(snapshot())

    features = book.update(
        snapshot(timestamp=1, bid=100, ask=102)
    )

    assert features.mid_change == pytest.approx(1)


def test_out_of_order_snapshot_rejected():
    book = OrderBook()

    book.update(snapshot(timestamp=10))

    with pytest.raises(ValueError):
        book.update(snapshot(timestamp=9))

    assert book.update_count == 1
    assert book.current.timestamp == 10


def test_equal_timestamps_allowed():
    book = OrderBook()

    book.update(snapshot(timestamp=1))
    book.update(snapshot(timestamp=1))

    assert book.update_count == 2


def test_reset():
    book = OrderBook()

    book.update(snapshot())
    book.reset()

    assert book.update_count == 0

    with pytest.raises(RuntimeError):
        _ = book.current