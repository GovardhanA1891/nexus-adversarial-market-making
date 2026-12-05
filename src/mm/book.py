"""Top-of-book state and market feature extraction."""

from dataclasses import dataclass
from threading import RLock

from mm.types import MarketSnapshot


@dataclass(frozen=True, slots=True)
class BookFeatures:
    mid_price: float
    microprice: float
    spread: float
    imbalance: float
    order_flow_imbalance: float
    mid_change: float


class OrderBook:
    """Thread-safe top-of-book market state."""

    def __init__(self) -> None:
        self._current: MarketSnapshot | None = None
        self._previous: MarketSnapshot | None = None
        self._updates = 0
        self._lock = RLock()

    def update(self, snapshot: MarketSnapshot) -> BookFeatures:
        if not isinstance(snapshot, MarketSnapshot):
            raise TypeError("Expected MarketSnapshot")

        with self._lock:
            if self._current is not None:
                if snapshot.timestamp < self._current.timestamp:
                    raise ValueError("Out-of-order market update")

            self._previous = self._current
            self._current = snapshot
            self._updates += 1

            return self.features()

    @property
    def current(self) -> MarketSnapshot:
        with self._lock:
            if self._current is None:
                raise RuntimeError("Order book is empty")

            return self._current

    @property
    def update_count(self) -> int:
        with self._lock:
            return self._updates

    @staticmethod
    def _imbalance(snapshot: MarketSnapshot) -> float:
        scale = max(snapshot.bid_size, snapshot.ask_size)

        if scale == 0:
            return 0.0

        bid = snapshot.bid_size / scale
        ask = snapshot.ask_size / scale

        imbalance = (bid - ask) / (bid + ask)

        return round(imbalance, 12)

    @staticmethod
    def _ofi(
        previous: MarketSnapshot,
        current: MarketSnapshot,
    ) -> float:

        scale = max(
            previous.bid_size,
            previous.ask_size,
            current.bid_size,
            current.ask_size,
        )

        if scale == 0:
            return 0.0

        pb = previous.bid_size / scale
        pa = previous.ask_size / scale
        cb = current.bid_size / scale
        ca = current.ask_size / scale

        bid_flow = (
            (cb if current.bid >= previous.bid else 0.0)
            - (pb if current.bid <= previous.bid else 0.0)
        )

        ask_flow = (
            (pa if current.ask >= previous.ask else 0.0)
            - (ca if current.ask <= previous.ask else 0.0)
        )

        total = pb + pa + cb + ca

        return (bid_flow + ask_flow) / total

    def features(self) -> BookFeatures:
        with self._lock:
            current = self.current
            previous = self._previous

            ofi = 0.0
            mid_change = 0.0

            if previous is not None:
                ofi = self._ofi(previous, current)

                mid_change = (
                    current.mid_price - previous.mid_price
                )

            return BookFeatures(
                mid_price=current.mid_price,
                microprice=current.microprice,
                spread=current.spread,
                imbalance=self._imbalance(current),
                order_flow_imbalance=ofi,
                mid_change=mid_change,
            )

    def reset(self) -> None:
        with self._lock:
            self._current = None
            self._previous = None
            self._updates = 0
