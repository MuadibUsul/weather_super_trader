from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from trader.config import Settings
from trader.execution.base import ExecutionAdapter
from trader.models import ExecutionReport, MarketTick, OrderIntent, OrderStatus, Side
from trader.observability import LoggerStub, MetricsStub


@dataclass(slots=True)
class PendingOrder:
    intent: OrderIntent
    remaining_qty: float
    submitted_at: datetime


class SimulatedExecutionAdapter(ExecutionAdapter):
    def __init__(self, settings: Settings, logger: LoggerStub, metrics: MetricsStub) -> None:
        self._settings = settings
        self._logger = logger
        self._metrics = metrics
        self._last_price_by_symbol: dict[str, float] = {}
        self._pending_orders: dict[str, PendingOrder] = {}

    async def place_order(self, intent: OrderIntent) -> ExecutionReport:
        last_price = self._last_price_by_symbol.get(intent.symbol)
        if last_price is None:
            return ExecutionReport(
                client_order_id=intent.client_order_id,
                venue_order_id=f"SIM-{intent.client_order_id[:8]}",
                status=OrderStatus.REJECTED,
                filled_qty=0.0,
                avg_price=0.0,
                reason="no market data price",
                trace_id=intent.trace_id,
            )

        if self._is_marketable(intent=intent, market_price=last_price):
            fill_qty = self._effective_fill_qty(intent.quantity)
            fill_price = self._fill_price(
                side=intent.side,
                limit_price=intent.limit_price,
                market_price=last_price,
            )
            status = OrderStatus.FILLED if fill_qty >= intent.quantity else OrderStatus.SUBMITTED
            report = ExecutionReport(
                client_order_id=intent.client_order_id,
                venue_order_id=f"SIM-{intent.client_order_id[:8]}",
                status=status,
                filled_qty=fill_qty,
                avg_price=fill_price,
                reason=None,
                trace_id=intent.trace_id,
            )
            self._metrics.inc("execution.simulated.place_total", status=status.value)
            if status == OrderStatus.SUBMITTED:
                self._pending_orders[intent.client_order_id] = PendingOrder(
                    intent=intent,
                    remaining_qty=max(intent.quantity - fill_qty, 0.0),
                    submitted_at=intent.created_at,
                )
            self._logger.info(
                "simulated_order_placed",
                client_order_id=intent.client_order_id,
                trace_id=intent.trace_id,
                status=status.value,
                filled_qty=report.filled_qty,
                price=report.avg_price,
            )
            return report

        self._pending_orders[intent.client_order_id] = PendingOrder(
            intent=intent,
            remaining_qty=intent.quantity,
            submitted_at=intent.created_at,
        )
        self._metrics.inc("execution.simulated.place_total", status=OrderStatus.SUBMITTED.value)
        self._logger.info("simulated_order_submitted", client_order_id=intent.client_order_id, trace_id=intent.trace_id)
        return ExecutionReport(
            client_order_id=intent.client_order_id,
            venue_order_id=f"SIM-{intent.client_order_id[:8]}",
            status=OrderStatus.SUBMITTED,
            filled_qty=0.0,
            avg_price=0.0,
            trace_id=intent.trace_id,
        )

    async def on_market_tick(self, tick: MarketTick) -> list[ExecutionReport]:
        self._last_price_by_symbol[tick.symbol] = tick.price
        reports: list[ExecutionReport] = []
        to_remove: list[str] = []

        for order_id, pending in list(self._pending_orders.items()):
            if pending.intent.symbol != tick.symbol:
                continue
            if not self._is_marketable(intent=pending.intent, market_price=tick.price):
                continue
            fill_qty = pending.remaining_qty if not self._settings.simulated_allow_partial_fills else max(
                min(
                    pending.remaining_qty,
                    pending.intent.quantity * self._settings.simulated_partial_fill_ratio,
                ),
                0.0,
            )
            if fill_qty <= 0:
                continue
            pending.remaining_qty -= fill_qty
            status = OrderStatus.FILLED if pending.remaining_qty <= 1e-12 else OrderStatus.SUBMITTED
            fill_price = self._fill_price(
                side=pending.intent.side,
                limit_price=pending.intent.limit_price,
                market_price=tick.price,
            )
            report = ExecutionReport(
                client_order_id=pending.intent.client_order_id,
                venue_order_id=f"SIM-{pending.intent.client_order_id[:8]}",
                status=status,
                filled_qty=fill_qty,
                avg_price=fill_price,
                trace_id=pending.intent.trace_id,
            )
            reports.append(report)
            self._metrics.inc("execution.simulated.tick_fill_total", status=status.value)
            if status == OrderStatus.FILLED:
                to_remove.append(order_id)

        for order_id in to_remove:
            self._pending_orders.pop(order_id, None)
        return reports

    @property
    def pending_order_count(self) -> int:
        return len(self._pending_orders)

    def _is_marketable(self, *, intent: OrderIntent, market_price: float) -> bool:
        if intent.limit_price is None:
            return True
        if intent.side == Side.BUY:
            return market_price <= intent.limit_price if self._settings.simulated_force_fill_on_touch else market_price < intent.limit_price
        return market_price >= intent.limit_price if self._settings.simulated_force_fill_on_touch else market_price > intent.limit_price

    def _fill_price(self, *, side: Side, limit_price: float | None, market_price: float) -> float:
        slip = market_price * (self._settings.simulated_slippage_bps / 10000.0)
        raw = market_price + slip if side == Side.BUY else market_price - slip
        if limit_price is None:
            return raw
        if side == Side.BUY:
            return min(raw, limit_price)
        return max(raw, limit_price)

    def _effective_fill_qty(self, quantity: float) -> float:
        if not self._settings.simulated_allow_partial_fills:
            return quantity
        return max(min(quantity * self._settings.simulated_partial_fill_ratio, quantity), 0.0)
