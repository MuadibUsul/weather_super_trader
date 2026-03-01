from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import replace
import inspect

from trader.config import Settings
from trader.event_bus import InMemoryEventBus
from trader.execution.base import ExecutionAdapter
from trader.market_data import MARKET_TICK_TOPIC, MarketDataFeed
from trader.models import ExecutionReport, MarketTick, OrderIntent, OrderStatus, RiskAction
from trader.observability import LoggerStub, MetricsStub
from trader.order_state_machine import OrderStateMachine
from trader.risk import RiskManager
from trader.strategy.base import Strategy


class TraderService:
    def __init__(
        self,
        settings: Settings,
        strategy: Strategy,
        execution_adapter: ExecutionAdapter,
        market_feed: MarketDataFeed,
        bus: InMemoryEventBus,
        logger: LoggerStub,
        metrics: MetricsStub,
    ) -> None:
        self._settings = settings
        self._strategy = strategy
        self._execution_adapter = execution_adapter
        self._market_feed = market_feed
        self._bus = bus
        self._logger = logger
        self._metrics = metrics

        self._order_sm = OrderStateMachine()
        self._risk_manager = RiskManager(settings=settings, logger=logger, metrics=metrics)
        self._pending_intents: dict[str, OrderIntent] = {}

    async def run(self) -> None:
        stop_event = asyncio.Event()
        await self._bus.subscribe(MARKET_TICK_TOPIC, self._on_market_tick)
        producer_task = asyncio.create_task(self._market_feed.run(stop_event))
        risk_monitor_task = asyncio.create_task(self._risk_monitor(stop_event))

        self._logger.info(
            "trader_started",
            app=self._settings.app_name,
            mode=self._settings.mode,
            strategy=self._strategy.strategy_id,
            run_seconds=self._settings.run_seconds,
        )
        try:
            await asyncio.sleep(self._settings.run_seconds)
        finally:
            stop_event.set()
            risk_monitor_task.cancel()
            producer_results = await asyncio.gather(producer_task, return_exceptions=True)
            monitor_results = await asyncio.gather(risk_monitor_task, return_exceptions=True)
            for result in producer_results + monitor_results:
                if isinstance(result, Exception) and not isinstance(result, asyncio.CancelledError):
                    self._logger.error("background_task_failed", error=str(result))
        self._log_summary()

    async def _on_market_tick(self, tick: MarketTick) -> None:
        self._metrics.observe("market.last_price", tick.price, symbol=tick.symbol)
        self._risk_manager.on_market_data_heartbeat(tick.ts)
        await self._drain_execution_reports_from_tick(tick)
        intents = await self._strategy.on_market_tick(tick)
        if not intents:
            return

        for intent in intents:
            self._order_sm.create(intent)
            self._logger.info(
                "order_intent_received",
                client_order_id=intent.client_order_id,
                trace_id=intent.trace_id,
                symbol=intent.symbol,
                side=intent.side.value,
                quantity=intent.quantity,
                limit_price=intent.limit_price,
            )
            decision = self._risk_manager.evaluate_pre_trade(intent=intent, market_price=tick.price)
            if not decision.allowed:
                self._order_sm.transition(
                    client_order_id=intent.client_order_id,
                    next_status=OrderStatus.RISK_REJECTED,
                    reason=decision.reason,
                )
                self._logger.warning(
                    "order_blocked_by_risk",
                    client_order_id=intent.client_order_id,
                    trace_id=intent.trace_id,
                    reason=decision.reason,
                )
                continue

            effective_intent = intent
            if decision.action == RiskAction.ADJUST:
                effective_intent = replace(
                    intent,
                    quantity=decision.adjusted_quantity if decision.adjusted_quantity is not None else intent.quantity,
                    limit_price=decision.adjusted_price if decision.adjusted_price is not None else intent.limit_price,
                )
                self._logger.info(
                    "order_adjusted_by_risk",
                    client_order_id=intent.client_order_id,
                    trace_id=intent.trace_id,
                    adjusted_quantity=effective_intent.quantity,
                    adjusted_price=effective_intent.limit_price,
                    reason=decision.reason,
                )

            self._order_sm.transition(
                client_order_id=intent.client_order_id,
                next_status=OrderStatus.SUBMITTED,
            )
            self._risk_manager.on_order_submitted(
                intent=effective_intent,
                effective_quantity=effective_intent.quantity,
                effective_price=effective_intent.limit_price if effective_intent.limit_price is not None else tick.price,
            )
            self._metrics.inc("orders_sent")
            self._logger.info(
                "order_submitted",
                client_order_id=effective_intent.client_order_id,
                trace_id=effective_intent.trace_id,
            )
            try:
                report = await self._execution_adapter.place_order(effective_intent)
            except Exception as exc:
                self._risk_manager.on_order_failure(f"execution_exception:{type(exc).__name__}")
                self._order_sm.transition(
                    client_order_id=intent.client_order_id,
                    next_status=OrderStatus.REJECTED,
                    reason=str(exc),
                )
                self._logger.error(
                    "order_execution_failed",
                    client_order_id=intent.client_order_id,
                    trace_id=intent.trace_id,
                    error=str(exc),
                )
                continue
            self._pending_intents[effective_intent.client_order_id] = effective_intent
            self._apply_execution_report(report)

    async def _risk_monitor(self, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            self._risk_manager.check_health()
            await asyncio.sleep(1.0)

    async def _drain_execution_reports_from_tick(self, tick: MarketTick) -> None:
        handler = getattr(self._execution_adapter, "on_market_tick", None)
        if handler is None:
            return
        reports = handler(tick)
        if inspect.isawaitable(reports):
            reports = await reports
        if not isinstance(reports, list):
            return
        for report in reports:
            self._apply_execution_report(report)

    def _apply_execution_report(self, report: ExecutionReport) -> None:
        self._order_sm.apply_execution_report(report)
        intent_obj = self._pending_intents.get(report.client_order_id)
        self._logger.info(
            "order_report",
            client_order_id=report.client_order_id,
            trace_id=report.trace_id or (intent_obj.trace_id if intent_obj is not None else None),
            status=report.status.value,
            filled_qty=report.filled_qty,
            avg_price=report.avg_price,
        )
        if intent_obj is not None:
            self._risk_manager.on_execution_report(intent_obj, report)
            if report.status == OrderStatus.FILLED and report.filled_qty > 0:
                self._metrics.inc("orders_filled")
            if report.status in {OrderStatus.FILLED, OrderStatus.CANCELED, OrderStatus.REJECTED}:
                self._pending_intents.pop(report.client_order_id, None)

    def _log_summary(self) -> None:
        all_orders = list(self._order_sm.all_orders())
        counts = Counter(order.status for order in all_orders)
        self._logger.info(
            "trader_stopped",
            total_orders=len(all_orders),
            status_counts={status.value: counts[status] for status in counts},
            metrics=self._metrics.snapshot(),
            risk_circuit_open=self._risk_manager.circuit_open,
            risk_circuit_reason=self._risk_manager.circuit_reason,
            realized_pnl_today=self._risk_manager.realized_pnl_today,
        )
