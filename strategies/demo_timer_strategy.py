from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from trader.config import Settings
from trader.models import MarketTick, OrderIntent, Side
from trader.observability import LoggerStub, MetricsStub

PLUGIN_NAME = "demo_timer_strategy"


@dataclass(slots=True)
class DemoTimerStrategy:
    strategy_id: str
    symbol: str
    emit_interval_sec: int
    side: Side
    quantity: float
    logger: LoggerStub
    metrics: MetricsStub
    _last_emit_at: datetime | None = None

    async def on_market_tick(self, tick: MarketTick) -> list[OrderIntent]:
        if tick.symbol != self.symbol:
            return []
        if self._last_emit_at is not None:
            elapsed = (tick.ts - self._last_emit_at).total_seconds()
            if elapsed < self.emit_interval_sec:
                return []

        self._last_emit_at = tick.ts
        intent = OrderIntent(
            strategy_id=self.strategy_id,
            symbol=tick.symbol,
            side=self.side,
            quantity=self.quantity,
            limit_price=tick.price,
        )
        self.metrics.inc("strategy.intent_total", strategy=self.strategy_id)
        self.logger.info(
            "strategy_emit_order_intent",
            strategy_id=self.strategy_id,
            client_order_id=intent.client_order_id,
            trace_id=intent.trace_id,
            side=intent.side.value,
            qty=intent.quantity,
            limit_price=intent.limit_price,
        )
        return [intent]


def build_strategy(settings: Settings, logger: LoggerStub, metrics: MetricsStub) -> DemoTimerStrategy:
    side = Side.BUY if settings.demo_side == "buy" else Side.SELL
    return DemoTimerStrategy(
        strategy_id=PLUGIN_NAME,
        symbol=settings.symbol,
        emit_interval_sec=settings.demo_emit_interval_sec,
        side=side,
        quantity=settings.demo_quantity,
        logger=logger,
        metrics=metrics,
    )
