from __future__ import annotations

from typing import Protocol

from trader.models import ExecutionReport, MarketTick, OrderIntent


class ExecutionAdapter(Protocol):
    async def place_order(self, intent: OrderIntent) -> ExecutionReport:
        ...


class TickAwareExecutionAdapter(Protocol):
    async def on_market_tick(self, tick: MarketTick) -> list[ExecutionReport]:
        ...
