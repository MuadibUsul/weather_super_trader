from __future__ import annotations

import asyncio

from trader.execution.base import ExecutionAdapter
from trader.models import ExecutionReport, OrderIntent, OrderStatus
from trader.observability import LoggerStub, MetricsStub


class MockExecutionAdapter(ExecutionAdapter):
    def __init__(self, logger: LoggerStub, metrics: MetricsStub, latency_sec: float = 0.1) -> None:
        self._logger = logger
        self._metrics = metrics
        self._latency_sec = latency_sec

    async def place_order(self, intent: OrderIntent) -> ExecutionReport:
        await asyncio.sleep(self._latency_sec)
        fill_price = intent.limit_price if intent.limit_price is not None else 0.5
        report = ExecutionReport(
            client_order_id=intent.client_order_id,
            venue_order_id=f"MOCK-{intent.client_order_id[:8]}",
            status=OrderStatus.FILLED,
            filled_qty=intent.quantity,
            avg_price=fill_price,
            trace_id=intent.trace_id,
        )
        self._metrics.inc("execution.filled_total")
        self._logger.info(
            "order_filled",
            client_order_id=report.client_order_id,
            trace_id=intent.trace_id,
            venue_order_id=report.venue_order_id,
            qty=report.filled_qty,
            avg_price=report.avg_price,
        )
        return report
