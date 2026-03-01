from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from trader.models import utc_now


@dataclass(slots=True, frozen=True)
class BookLevel:
    price: float
    size: float


@dataclass(slots=True, frozen=True)
class OrderBookSnapshot:
    token_id: str
    bids: list[BookLevel]
    asks: list[BookLevel]
    ts: datetime = field(default_factory=utc_now)

    @property
    def mid_price(self) -> float | None:
        best_bid = self.bids[0].price if self.bids else None
        best_ask = self.asks[0].price if self.asks else None
        if best_bid is not None and best_ask is not None:
            return (best_bid + best_ask) / 2
        if best_bid is not None:
            return best_bid
        if best_ask is not None:
            return best_ask
        return None


@dataclass(slots=True, frozen=True)
class MarketRef:
    market_id: str
    slug: str | None
    active: bool | None

