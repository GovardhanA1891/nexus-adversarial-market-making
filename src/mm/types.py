"""Core immutable data structures for NEXUS-MM."""

from dataclasses import dataclass
from enum import Enum
from math import isfinite


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"


def positive(value: float, name: str) -> None:
    if not isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")


def nonnegative(value: float, name: str) -> None:
    if not isfinite(value) or value < 0:
        raise ValueError(f"{name} must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class MarketSnapshot:
    timestamp: float
    bid: float
    ask: float
    bid_size: float
    ask_size: float

    def __post_init__(self) -> None:
        nonnegative(self.timestamp, "timestamp")
        positive(self.bid, "bid")
        positive(self.ask, "ask")
        nonnegative(self.bid_size, "bid_size")
        nonnegative(self.ask_size, "ask_size")

        if self.bid >= self.ask:
            raise ValueError("Market must not be crossed or locked")

    @property
    def mid_price(self) -> float:
        return self.bid + (self.ask - self.bid) / 2

    @property
    def spread(self) -> float:
        return self.ask - self.bid

    @property
    def microprice(self) -> float:
        scale = max(self.bid_size, self.ask_size)

        if scale == 0:
            return self.mid_price

        bid_weight = self.bid_size / scale
        ask_weight = self.ask_size / scale
        weight = bid_weight / (bid_weight + ask_weight)

        return self.bid + self.spread * weight


@dataclass(frozen=True, slots=True)
class Trade:
    timestamp: float
    price: float
    quantity: float
    side: Side

    def __post_init__(self) -> None:
        nonnegative(self.timestamp, "timestamp")
        positive(self.price, "price")
        positive(self.quantity, "quantity")

        if not isinstance(self.side, Side):
            raise ValueError("Invalid trade side")


@dataclass(frozen=True, slots=True)
class Quote:
    bid: float
    ask: float
    bid_quantity: float
    ask_quantity: float

    def __post_init__(self) -> None:
        positive(self.bid, "bid")
        positive(self.ask, "ask")
        nonnegative(self.bid_quantity, "bid_quantity")
        nonnegative(self.ask_quantity, "ask_quantity")

        if self.bid >= self.ask:
            raise ValueError("Quote must not be crossed or locked")


@dataclass(frozen=True, slots=True)
class Fill:
    timestamp: float
    side: Side
    price: float
    quantity: float
    fee: float = 0.0

    def __post_init__(self) -> None:
        nonnegative(self.timestamp, "timestamp")
        positive(self.price, "price")
        positive(self.quantity, "quantity")
        nonnegative(self.fee, "fee")

        if not isinstance(self.side, Side):
            raise ValueError("Invalid fill side")


@dataclass(frozen=True, slots=True)
class PortfolioState:
    cash: float = 0.0
    inventory: float = 0.0

    def __post_init__(self) -> None:
        if not isfinite(self.cash):
            raise ValueError("Cash must be finite")

        if not isfinite(self.inventory):
            raise ValueError("Inventory must be finite")

    def equity(self, mid_price: float) -> float:
        positive(mid_price, "mid_price")
        return self.cash + self.inventory * mid_price
