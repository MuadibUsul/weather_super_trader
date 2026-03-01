from __future__ import annotations

import asyncio

from apps.trader.factory import build_event_bus, build_execution_adapter, build_market_data_feed
from apps.trader.service import TraderService
from trader.config import Settings
from trader.observability import LoggerStub, MetricsStub, PrometheusMetrics
from trader.strategy.loader import StrategyPluginLoader


def main() -> None:
    settings = Settings()
    logger = LoggerStub(name="trader", level=settings.log_level, json_logging=settings.json_logging)
    metrics: MetricsStub
    if settings.metrics_backend == "prometheus":
        metrics = PrometheusMetrics(port=settings.metrics_port)
    else:
        metrics = MetricsStub()
    bus = build_event_bus()

    plugin_loader = StrategyPluginLoader(package_name=settings.strategy_package, logger=logger)
    strategy = plugin_loader.load(
        plugin_name=settings.strategy_name,
        settings=settings,
        logger=logger,
        metrics=metrics,
    )
    market_feed = build_market_data_feed(settings=settings, bus=bus, logger=logger, metrics=metrics)
    execution_adapter = build_execution_adapter(settings=settings, logger=logger, metrics=metrics)
    service = TraderService(
        settings=settings,
        strategy=strategy,
        execution_adapter=execution_adapter,
        market_feed=market_feed,
        bus=bus,
        logger=logger,
        metrics=metrics,
    )
    asyncio.run(service.run())


if __name__ == "__main__":
    main()
