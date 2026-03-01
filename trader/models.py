from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
import uuid


def utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


class Side(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(StrEnum):
    CREATED = "created"
    RISK_REJECTED = "risk_rejected"
    SUBMITTED = "submitted"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELED = "canceled"


class RiskAction(StrEnum):
    ALLOW = "allow"
    REJECT = "reject"
    ADJUST = "adjust"


@dataclass(slots=True, frozen=True)
class MarketTick:
    symbol: str
    price: float
    ts: datetime = field(default_factory=utc_now)


@dataclass(slots=True, frozen=True)
class OrderIntent:
    strategy_id: str
    symbol: str
    side: Side
    quantity: float
    limit_price: float | None = None
    client_order_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: datetime = field(default_factory=utc_now)


@dataclass(slots=True, frozen=True)
class RiskDecision:
    action: RiskAction
    allowed: bool
    reason: str | None = None
    adjusted_quantity: float | None = None
    adjusted_price: float | None = None


@dataclass(slots=True, frozen=True)
class ExecutionReport:
    client_order_id: str
    venue_order_id: str
    status: OrderStatus
    filled_qty: float
    avg_price: float
    reason: str | None = None
    trace_id: str | None = None
    ts: datetime = field(default_factory=utc_now)


@dataclass(slots=True)
class OrderRecord:
    client_order_id: str
    trace_id: str
    strategy_id: str
    symbol: str
    side: Side
    quantity: float
    status: OrderStatus
    limit_price: float | None
    venue_order_id: str | None = None
    filled_qty: float = 0.0
    avg_price: float | None = None
    reason: str | None = None
    updated_at: datetime = field(default_factory=utc_now)
