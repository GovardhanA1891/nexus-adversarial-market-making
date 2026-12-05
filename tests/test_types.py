"""Validation tests for immutable market data models."""

from dataclasses import FrozenInstanceError

import pytest

from mm.types import (
    MarketSnapshot,
    Trade,
    Quote,
    Fill,
    PortfolioState,
    Side,
)


def test_market_snapshot_prices():
    market = MarketSnapshot(
        timestamp=0,
        bid=99,
        ask=101,
        bid_size=10,
        ask_size=10,
    )

    assert market.mid_price == pytest.approx(100)
    assert market.spread == pytest.approx(2)
    assert market.microprice == pytest.approx(100)


def test_microprice_reflects_imbalance():
    market = MarketSnapshot(0, 99, 101, 30, 10)

    assert market.microprice == pytest.approx(100.5)


def test_zero_liquidity_microprice():
    market = MarketSnapshot(0, 99, 101, 0, 0)

    assert market.microprice == market.mid_price


@pytest.mark.parametrize(
    "bid,ask",
    [
        (101, 99),
        (100, 100),
        (0, 101),
        (-1, 101),
        (float("nan"), 101),
        (99, float("inf")),
    ],
)
def test_invalid_market_prices(bid, ask):
    with pytest.raises(ValueError):
        MarketSnapshot(0, bid, ask, 10, 10)


@pytest.mark.parametrize(
    "timestamp",
    [-1, float("nan"), float("inf")],
)
def test_invalid_market_timestamp(timestamp):
    with pytest.raises(ValueError):
        MarketSnapshot(timestamp, 99, 101, 10, 10)


@pytest.mark.parametrize(
    "size",
    [-1, float("nan"), float("inf")],
)
def test_invalid_market_size(size):
    with pytest.raises(ValueError):
        MarketSnapshot(0, 99, 101, size, 10)


def test_market_snapshot_is_immutable():
    market = MarketSnapshot(0, 99, 101, 10, 10)

    with pytest.raises(FrozenInstanceError):
        market.bid = 98


@pytest.mark.parametrize(
    "side",
    [Side.BUY, Side.SELL],
)
def test_valid_trade(side):
    trade = Trade(0, 100, 1, side)

    assert trade.side == side
    assert trade.quantity == 1


@pytest.mark.parametrize(
    "quantity",
    [0, -1, float("nan"), float("inf")],
)
def test_invalid_trade_quantity(quantity):
    with pytest.raises(ValueError):
        Trade(0, 100, quantity, Side.BUY)


def test_valid_quote():
    quote = Quote(99, 101, 1, 1)

    assert quote.bid < quote.ask
    assert quote.bid_quantity == 1
    assert quote.ask_quantity == 1


def test_one_sided_quote():
    quote = Quote(99, 101, 0, 1)

    assert quote.bid_quantity == 0
    assert quote.ask_quantity == 1


@pytest.mark.parametrize(
    "bid,ask",
    [(101, 99), (100, 100), (0, 101)],
)
def test_invalid_quote_prices(bid, ask):
    with pytest.raises(ValueError):
        Quote(bid, ask, 1, 1)


def test_negative_quote_quantity():
    with pytest.raises(ValueError):
        Quote(99, 101, -1, 1)


def test_valid_fill():
    fill = Fill(0, Side.BUY, 100, 1, 0.01)

    assert fill.fee == pytest.approx(0.01)


def test_negative_fill_fee():
    with pytest.raises(ValueError):
        Fill(0, Side.BUY, 100, 1, -0.01)


@pytest.mark.parametrize(
    "cash,inventory,mid,expected",
    [
        (10000, 0, 100, 10000),
        (9500, 5, 110, 10050),
        (10500, -5, 90, 10050),
        (9500, 5, 90, 9950),
    ],
)
def test_portfolio_equity(
    cash, inventory, mid, expected
):
    portfolio = PortfolioState(cash, inventory)

    assert portfolio.equity(mid) == pytest.approx(
        expected
    )


def test_nonfinite_portfolio():
    with pytest.raises(ValueError):
        PortfolioState(float("nan"), 0)


def test_invalid_equity_price():
    portfolio = PortfolioState(10000, 1)

    with pytest.raises(ValueError):
        portfolio.equity(0)