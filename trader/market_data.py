from __future__ import annotations

import asyncio
import random
from typing import Protocol

from trader.config import Settings
from trader.event_bus import InMemoryEventBus
from trader.models import MarketTick
from trader.observability import LoggerStub, MetricsStub

MARKET_TICK_TOPIC = "market.tick"


class MarketDataFeed(Protocol):
    async def run(self, stop_event: asyncio.Event) -> None:
        ...


class MockMarketDataFeed:
    def __init__(
        self,
        settings: Settings,
        bus: InMemoryEventBus,
        logger: LoggerStub,
        metrics: MetricsStub,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._logger = logger
        self._metrics = metrics
        self._price = settings.market_start_price

    async def run(self, stop_event: asyncio.Event) -> None:
        self._logger.info("market_data_started", symbol=self._settings.symbol)
        while not stop_event.is_set():
            self._price = max(0.01, self._price + random.uniform(-self._settings.market_price_jitter, self._settings.market_price_jitter))
            tick = MarketTick(symbol=self._settings.symbol, price=round(self._price, 4))
            self._metrics.inc("market.tick_total", symbol=tick.symbol)
            await self._bus.publish(MARKET_TICK_TOPIC, tick)
            await asyncio.sleep(self._settings.market_tick_interval_sec)
        self._logger.info("market_data_stopped")
