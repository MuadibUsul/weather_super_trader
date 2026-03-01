from __future__ import annotations

from trader.config import Settings
from trader.event_bus import InMemoryEventBus
from trader.execution.base import ExecutionAdapter
from trader.execution.mock import MockExecutionAdapter
from trader.execution.simulated import SimulatedExecutionAdapter
from trader.market_data import MarketDataFeed, MockMarketDataFeed
from trader.observability import LoggerStub, MetricsStub


def build_event_bus() -> InMemoryEventBus:
    return InMemoryEventBus()


def build_market_data_feed(
    *,
    settings: Settings,
    bus: InMemoryEventBus,
    logger: LoggerStub,
    metrics: MetricsStub,
) -> MarketDataFeed:
    if settings.market_data_adapter == "mock":
        return MockMarketDataFeed(settings=settings, bus=bus, logger=logger, metrics=metrics)
    if settings.market_data_adapter == "polymarket":
        from libs.adapters.polymarket.factory import build_polymarket_market_data_feed

        return build_polymarket_market_data_feed(
            settings=settings,
            bus=bus,
            logger=logger,
            metrics=metrics,
        )
    raise ValueError(f"unsupported market_data_adapter: {settings.market_data_adapter}")


def build_execution_adapter(
    *,
    settings: Settings,
    logger: LoggerStub,
    metrics: MetricsStub,
) -> ExecutionAdapter:
    if settings.mode == "paper" and settings.execution_adapter == "polymarket":
        return SimulatedExecutionAdapter(settings=settings, logger=logger, metrics=metrics)
    if settings.execution_adapter == "mock":
        return MockExecutionAdapter(logger=logger, metrics=metrics)
    if settings.execution_adapter == "simulated":
        return SimulatedExecutionAdapter(settings=settings, logger=logger, metrics=metrics)
    if settings.execution_adapter == "polymarket":
        from libs.adapters.polymarket.factory import build_polymarket_execution_adapter

        return build_polymarket_execution_adapter(settings=settings, logger=logger, metrics=metrics)
    raise ValueError(f"unsupported execution_adapter: {settings.execution_adapter}")
