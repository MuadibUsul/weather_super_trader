from __future__ import annotations

from collections.abc import Iterable

from trader.models import ExecutionReport, OrderIntent, OrderRecord, OrderStatus, utc_now


class InvalidOrderTransitionError(ValueError):
    pass


_ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.CREATED: {OrderStatus.RISK_REJECTED, OrderStatus.SUBMITTED},
    OrderStatus.SUBMITTED: {OrderStatus.SUBMITTED, OrderStatus.FILLED, OrderStatus.REJECTED, OrderStatus.CANCELED},
    OrderStatus.RISK_REJECTED: set(),
    OrderStatus.FILLED: set(),
    OrderStatus.REJECTED: set(),
    OrderStatus.CANCELED: set(),
}


class OrderStateMachine:
    def __init__(self) -> None:
        self._orders: dict[str, OrderRecord] = {}

    def create(self, intent: OrderIntent) -> OrderRecord:
        if intent.client_order_id in self._orders:
            raise InvalidOrderTransitionError(f"order exists: {intent.client_order_id}")
        record = OrderRecord(
            client_order_id=intent.client_order_id,
            trace_id=intent.trace_id,
            strategy_id=intent.strategy_id,
            symbol=intent.symbol,
            side=intent.side,
            quantity=intent.quantity,
            status=OrderStatus.CREATED,
            limit_price=intent.limit_price,
        )
        self._orders[intent.client_order_id] = record
        return record

    def transition(self, client_order_id: str, next_status: OrderStatus, reason: str | None = None) -> OrderRecord:
        record = self._get(client_order_id)
        allowed = _ALLOWED_TRANSITIONS[record.status]
        if next_status not in allowed:
            raise InvalidOrderTransitionError(f"invalid transition {record.status} -> {next_status}")
        record.status = next_status
        record.reason = reason
        record.updated_at = utc_now()
        return record

    def apply_execution_report(self, report: ExecutionReport) -> OrderRecord:
        record = self._get(report.client_order_id)
        if report.status not in _ALLOWED_TRANSITIONS[record.status]:
            raise InvalidOrderTransitionError(f"invalid execution status {record.status} -> {report.status}")
        record.status = report.status
        record.venue_order_id = report.venue_order_id
        record.filled_qty = report.filled_qty
        record.avg_price = report.avg_price
        record.reason = report.reason
        record.updated_at = report.ts
        return record

    def get(self, client_order_id: str) -> OrderRecord:
        return self._get(client_order_id)

    def all_orders(self) -> Iterable[OrderRecord]:
        return self._orders.values()

    def _get(self, client_order_id: str) -> OrderRecord:
        if client_order_id not in self._orders:
            raise KeyError(f"unknown order: {client_order_id}")
        return self._orders[client_order_id]
