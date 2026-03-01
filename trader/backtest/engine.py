from __future__ import annotations

from dataclasses import replace
from typing import Any

from trader.backtest.data import HistoricalDataSource
from trader.backtest.portfolio import PortfolioTracker
from trader.config import Settings
from trader.models import ExecutionReport, OrderIntent, OrderStatus, RiskAction
from trader.observability import LoggerStub, MetricsStub
from trader.order_state_machine import OrderStateMachine
from trader.risk import RiskManager
from trader.strategy.base import Strategy
from trader.execution.simulated import SimulatedExecutionAdapter


class BacktestEngine:
    def __init__(
        self,
        *,
        settings: Settings,
        data_source: HistoricalDataSource,
        strategy: Strategy,
        logger: LoggerStub,
        metrics: MetricsStub,
    ) -> None:
        self._settings = settings
        self._data_source = data_source
        self._strategy = strategy
        self._logger = logger
        self._metrics = metrics
        self._risk_manager = RiskManager(settings=settings, logger=logger, metrics=metrics)
        self._execution = SimulatedExecutionAdapter(settings=settings, logger=logger, metrics=metrics)
        self._orders = OrderStateMachine()
        self._portfolio = PortfolioTracker(initial_equity=settings.backtest_initial_equity)
        self._pending_intents: dict[str, OrderIntent] = {}
        self._last_prices: dict[str, float] = {}

    async def run(self, max_ticks: int | None = None) -> dict[str, Any]:
        tick_count = 0
        for tick in self._data_source.iter_ticks():
            tick_count += 1
            if max_ticks is not None and tick_count > max_ticks:
                break
            market_tick = tick.to_market_tick()
            self._last_prices[market_tick.symbol] = market_tick.price
            self._risk_manager.on_market_data_heartbeat(market_tick.ts)
            self._risk_manager.check_health(now=market_tick.ts)

            reports = await self._execution.on_market_tick(market_tick)
            for report in reports:
                self._apply_execution_report(report)

            intents = await self._strategy.on_market_tick(market_tick)
            for intent in intents:
                aligned_intent = replace(intent, created_at=market_tick.ts)
                self._orders.create(aligned_intent)
                decision = self._risk_manager.evaluate_pre_trade(intent=aligned_intent, market_price=market_tick.price)
                if not decision.allowed:
                    self._orders.transition(aligned_intent.client_order_id, OrderStatus.RISK_REJECTED, reason=decision.reason)
                    continue
                effective_intent = aligned_intent
                if decision.action == RiskAction.ADJUST:
                    effective_intent = replace(
                        aligned_intent,
                        quantity=decision.adjusted_quantity if decision.adjusted_quantity is not None else aligned_intent.quantity,
                        limit_price=decision.adjusted_price if decision.adjusted_price is not None else aligned_intent.limit_price,
                    )
                self._orders.transition(aligned_intent.client_order_id, OrderStatus.SUBMITTED)
                self._risk_manager.on_order_submitted(
                    intent=effective_intent,
                    effective_quantity=effective_intent.quantity,
                    effective_price=effective_intent.limit_price if effective_intent.limit_price is not None else market_tick.price,
                )
                self._metrics.inc("orders_sent")
                self._pending_intents[effective_intent.client_order_id] = effective_intent
                try:
                    report = await self._execution.place_order(effective_intent)
                except Exception as exc:
                    self._risk_manager.on_order_failure(f"execution_exception:{type(exc).__name__}")
                    self._orders.transition(
                        effective_intent.client_order_id,
                        OrderStatus.REJECTED,
                        reason=str(exc),
                    )
                    continue
                self._apply_execution_report(report)

            self._portfolio.mark_to_market(ts=market_tick.ts, prices=self._last_prices)

        report = self._portfolio.snapshot()
        report["meta"] = {
            "ticks": tick_count,
            "strategy_id": self._strategy.strategy_id,
            "mode": "backtest",
            "risk_circuit_open": self._risk_manager.circuit_open,
            "risk_circuit_reason": self._risk_manager.circuit_reason,
        }
        return report

    def _apply_execution_report(self, report: ExecutionReport) -> None:
        self._orders.apply_execution_report(report)
        intent = self._pending_intents.get(report.client_order_id)
        if intent is None:
            return
        self._risk_manager.on_execution_report(intent, report)
        if report.filled_qty > 0 and report.status in {OrderStatus.FILLED, OrderStatus.SUBMITTED}:
            self._metrics.inc("orders_filled")
            self._portfolio.on_fill(
                ts=report.ts,
                symbol=intent.symbol,
                side=intent.side,
                quantity=report.filled_qty,
                price=report.avg_price,
                client_order_id=report.client_order_id,
            )
        if report.status in {OrderStatus.FILLED, OrderStatus.CANCELED, OrderStatus.REJECTED}:
            self._pending_intents.pop(report.client_order_id, None)
