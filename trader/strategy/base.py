from __future__ import annotations

from typing import Protocol

from trader.models import MarketTick, OrderIntent


class Strategy(Protocol):
    strategy_id: str

    async def on_market_tick(self, tick: MarketTick) -> list[OrderIntent]:
        ...

