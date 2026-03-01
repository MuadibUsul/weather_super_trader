from __future__ import annotations

import argparse
import asyncio

from trader.backtest.data import build_data_source
from trader.backtest.engine import BacktestEngine
from trader.backtest.report import write_backtest_report
from trader.config import Settings
from trader.observability import LoggerStub, MetricsStub, PrometheusMetrics
from trader.strategy.loader import StrategyPluginLoader


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run backtest with local CSV/Parquet data.")
    parser.add_argument("--data", dest="data_path", required=False, help="Path to CSV/Parquet historical data.")
    parser.add_argument("--format", dest="data_format", default=None, choices=["csv", "parquet", "auto"])
    parser.add_argument("--strategy", dest="strategy_name", default=None, help="Strategy plugin name.")
    parser.add_argument("--output", dest="output_path", default=None, help="Backtest report output JSON path.")
    parser.add_argument("--max-ticks", dest="max_ticks", type=int, default=None, help="Optional max ticks to process.")
    return parser.parse_args()


async def async_main() -> int:
    args = parse_args()
    settings = Settings(
        mode="backtest",
        market_data_adapter="mock",
        execution_adapter="simulated",
    )
    if args.data_path:
        settings = settings.model_copy(update={"backtest_data_path": args.data_path})
    if args.data_format:
        settings = settings.model_copy(update={"backtest_data_format": args.data_format})
    if args.strategy_name:
        settings = settings.model_copy(update={"strategy_name": args.strategy_name})
    if args.output_path:
        settings = settings.model_copy(update={"backtest_report_path": args.output_path})
    if args.max_ticks is not None:
        settings = settings.model_copy(update={"backtest_max_ticks": args.max_ticks})

    if not settings.backtest_data_path:
        raise ValueError("backtest data path is required: pass --data or set TRADER_BACKTEST_DATA_PATH")

    logger = LoggerStub(name="backtester", level=settings.log_level, json_logging=settings.json_logging)
    metrics: MetricsStub
    if settings.metrics_backend == "prometheus":
        metrics = PrometheusMetrics(port=settings.metrics_port)
    else:
        metrics = MetricsStub()
    source = build_data_source(settings.backtest_data_path, settings.backtest_data_format)
    loader = StrategyPluginLoader(package_name=settings.strategy_package, logger=logger)
    strategy = loader.load(
        plugin_name=settings.strategy_name,
        settings=settings,
        logger=logger,
        metrics=metrics,
    )

    engine = BacktestEngine(
        settings=settings,
        data_source=source,
        strategy=strategy,
        logger=logger,
        metrics=metrics,
    )
    report = await engine.run(max_ticks=settings.backtest_max_ticks)
    write_backtest_report(report, settings.backtest_report_path)
    logger.info(
        "backtest_completed",
        output=settings.backtest_report_path,
        final_equity=report["summary"]["final_equity"],
        total_return=report["summary"]["total_return"],
        max_drawdown=report["summary"]["max_drawdown"],
        win_rate=report["summary"]["win_rate"],
    )
    return 0


def main() -> None:
    asyncio.run(async_main())


if __name__ == "__main__":
    main()
