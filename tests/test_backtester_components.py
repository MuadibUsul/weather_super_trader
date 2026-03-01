from __future__ import annotations

from datetime import UTC, datetime
import tempfile
import unittest

from trader.backtest.data import build_data_source
from trader.backtest.engine import BacktestEngine
from trader.config import Settings
from trader.execution.simulated import SimulatedExecutionAdapter
from trader.models import MarketTick, OrderIntent, OrderStatus, Side
from trader.observability import LoggerStub, MetricsStub
from trader.strategy.base import Strategy


class FixedStrategy:
    strategy_id = "fixed_strategy"

    def __init__(self) -> None:
        self._emitted = False

    async def on_market_tick(self, tick: MarketTick) -> list[OrderIntent]:
        if self._emitted:
            return []
        self._emitted = True
        return [
            OrderIntent(
                strategy_id=self.strategy_id,
                symbol=tick.symbol,
                side=Side.BUY,
                quantity=1.0,
                limit_price=tick.price,
                created_at=tick.ts,
            )
        ]


class BacktesterComponentTests(unittest.IsolatedAsyncioTestCase):
    async def test_csv_data_source(self) -> None:
        with tempfile.NamedTemporaryFile("w+", suffix=".csv", delete=False) as f:
            f.write("ts,symbol,price\n")
            f.write("2026-02-28T00:00:00+00:00,POLY,0.5\n")
            path = f.name
        source = build_data_source(path, "csv")
        ticks = list(source.iter_ticks())
        self.assertEqual(len(ticks), 1)
        self.assertEqual(ticks[0].symbol, "POLY")
        self.assertAlmostEqual(ticks[0].price, 0.5, places=6)

    async def test_simulated_adapter_pending_then_fill(self) -> None:
        settings = Settings(
            execution_adapter="simulated",
            simulated_allow_partial_fills=False,
            simulated_force_fill_on_touch=True,
        )
        logger = LoggerStub("sim-test")
        metrics = MetricsStub()
        adapter = SimulatedExecutionAdapter(settings=settings, logger=logger, metrics=metrics)

        await adapter.on_market_tick(MarketTick(symbol="POLY", price=0.7, ts=datetime.now(tz=UTC)))
        intent = OrderIntent(
            strategy_id="s",
            symbol="POLY",
            side=Side.BUY,
            quantity=1.0,
            limit_price=0.6,
        )
        first = await adapter.place_order(intent)
        self.assertEqual(first.status, OrderStatus.SUBMITTED)
        self.assertEqual(adapter.pending_order_count, 1)

        fills = await adapter.on_market_tick(MarketTick(symbol="POLY", price=0.59, ts=datetime.now(tz=UTC)))
        self.assertTrue(fills)
        self.assertEqual(fills[0].status, OrderStatus.FILLED)
        self.assertEqual(adapter.pending_order_count, 0)

    async def test_backtest_engine_report(self) -> None:
        with tempfile.NamedTemporaryFile("w+", suffix=".csv", delete=False) as f:
            f.write("ts,symbol,price\n")
            f.write("2026-02-28T00:00:00+00:00,POLY,0.5\n")
            f.write("2026-02-28T00:00:01+00:00,POLY,0.5\n")
            path = f.name

        settings = Settings(
            mode="backtest",
            execution_adapter="simulated",
            backtest_data_path=path,
            backtest_data_format="csv",
            backtest_initial_equity=1000,
        )
        logger = LoggerStub("bt-test")
        metrics = MetricsStub()
        source = build_data_source(path, "csv")
        strategy: Strategy = FixedStrategy()  # type: ignore[assignment]
        engine = BacktestEngine(
            settings=settings,
            data_source=source,
            strategy=strategy,
            logger=logger,
            metrics=metrics,
        )
        report = await engine.run()
        self.assertIn("summary", report)
        self.assertIn("chart_data", report)
        self.assertGreaterEqual(report["summary"]["fills"], 1)


if __name__ == "__main__":
    unittest.main()

