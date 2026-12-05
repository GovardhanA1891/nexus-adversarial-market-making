"""Risk limit and kill-switch regression tests."""

from dataclasses import replace

import pytest

from mm.risk import RiskConfig, RiskManager
from mm.strategy import QuoteIntent
from mm.types import MarketSnapshot, PortfolioState


@pytest.fixture
def market():
    return MarketSnapshot(
        0, 99.95, 100.05, 20, 20
    )


@pytest.fixture
def intent():
    return QuoteIntent(
        reservation_price=100,
        half_spread=0.1,
        bid_price=99.90,
        ask_price=100.10,
        bid_quantity=1,
        ask_quantity=1,
        inventory_shift=0,
        signal_shift=0,
        toxicity=0,
    )


def test_valid_quote_approved(market, intent):
    risk = RiskManager()

    result = risk.validate(
        intent, market, PortfolioState(10000, 0)
    )

    assert not result.halted
    assert result.quote is not None
    assert result.quote.bid < result.quote.ask


def test_long_inventory_limit(market, intent):
    risk = RiskManager()

    result = risk.validate(
        intent,
        market,
        PortfolioState(9000, 10),
    )

    assert result.quote is not None
    assert result.quote.bid_quantity == 0
    assert result.quote.ask_quantity > 0


def test_short_inventory_limit(market, intent):
    risk = RiskManager()

    result = risk.validate(
        intent,
        market,
        PortfolioState(11000, -10),
    )

    assert result.quote is not None
    assert result.quote.ask_quantity == 0
    assert result.quote.bid_quantity > 0


def test_inventory_capacity_clipping(market, intent):
    risk = RiskManager()

    result = risk.validate(
        intent,
        market,
        PortfolioState(9000, 9.75),
    )

    assert result.quote is not None
    assert result.quote.bid_quantity <= 0.25


def test_excess_inventory_halts(market, intent):
    risk = RiskManager()

    result = risk.validate(
        intent,
        market,
        PortfolioState(9000, 11),
    )

    assert result.halted
    assert result.quote is None


def test_maximum_order_quantity(market, intent):
    risk = RiskManager()

    oversized = replace(
        intent,
        bid_quantity=100,
        ask_quantity=100,
    )

    result = risk.validate(
        oversized,
        market,
        PortfolioState(10000, 0),
    )

    assert result.quote is not None
    assert result.quote.bid_quantity <= 1
    assert result.quote.ask_quantity <= 1


def test_order_notional_limit(market, intent):
    risk = RiskManager(
        RiskConfig(max_order_notional=25)
    )

    result = risk.validate(
        intent,
        market,
        PortfolioState(10000, 0),
    )

    quote = result.quote

    assert quote is not None

    assert quote.bid * quote.bid_quantity <= 25
    assert quote.ask * quote.ask_quantity <= 25


def test_marketable_bid_is_clipped(market, intent):
    risk = RiskManager()

    aggressive = replace(
        intent,
        bid_price=100.10,
        ask_price=100.20,
    )

    result = risk.validate(
        aggressive,
        market,
        PortfolioState(10000, 0),
    )

    assert result.quote is not None
    assert result.quote.bid < market.ask


def test_marketable_ask_is_clipped(market, intent):
    risk = RiskManager()

    aggressive = replace(
        intent,
        bid_price=99.70,
        ask_price=99.80,
    )

    result = risk.validate(
        aggressive,
        market,
        PortfolioState(10000, 0),
    )

    assert result.quote is not None
    assert result.quote.ask > market.bid


def test_crossed_intent_rejected(market, intent):
    risk = RiskManager()

    crossed = replace(
        intent,
        bid_price=101,
        ask_price=99,
    )

    result = risk.validate(
        crossed,
        market,
        PortfolioState(10000, 0),
    )

    assert result.quote is None


def test_nonfinite_intent_rejected(market, intent):
    risk = RiskManager()

    invalid = replace(
        intent,
        bid_price=float("nan"),
    )

    result = risk.validate(
        invalid,
        market,
        PortfolioState(10000, 0),
    )

    assert result.quote is None


def test_drawdown_kill_switch_is_sticky(
    market, intent
):
    risk = RiskManager(
        RiskConfig(max_drawdown=25)
    )

    first = risk.validate(
        intent,
        market,
        PortfolioState(10000, 0),
    )

    assert not first.halted

    loss = risk.validate(
        intent,
        market,
        PortfolioState(9970, 0),
    )

    assert loss.halted
    assert loss.quote is None
    assert loss.drawdown == pytest.approx(30)

    recovered = risk.validate(
        intent,
        market,
        PortfolioState(10100, 0),
    )

    assert recovered.halted
    assert recovered.quote is None


def test_manual_halt(market, intent):
    risk = RiskManager()

    risk.halt("Emergency test")

    result = risk.validate(
        intent,
        market,
        PortfolioState(10000, 0),
    )

    assert risk.halted
    assert result.halted
    assert result.quote is None


def test_zero_quantity_quote_rejected(
    market, intent
):
    risk = RiskManager()

    empty = replace(
        intent,
        bid_quantity=0,
        ask_quantity=0,
    )

    result = risk.validate(
        empty,
        market,
        PortfolioState(10000, 0),
    )

    assert result.quote is None