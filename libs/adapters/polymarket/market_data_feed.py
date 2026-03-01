from __future__ import annotations

import asyncio
from typing import Any

from libs.adapters.polymarket.interfaces import WebSocketTransport
from libs.adapters.polymarket.read_only import PolymarketReadOnlyClient
from libs.adapters.polymarket.resilience import ResilientCaller
from trader.config import Settings
from trader.event_bus import InMemoryEventBus
from trader.market_data import MARKET_TICK_TOPIC, MarketDataFeed
from trader.models import MarketTick
from trader.observability import LoggerStub, MetricsStub


class PolymarketMarketDataFeed(MarketDataFeed):
    def __init__(
        self,
        *,
        settings: Settings,
        bus: InMemoryEventBus,
        read_only_client: PolymarketReadOnlyClient,
        resilient: ResilientCaller,
        logger: LoggerStub,
        metrics: MetricsStub,
        ws_transport: WebSocketTransport | None = None,
    ) -> None:
        self._settings = settings
        self._bus = bus
        self._client = read_only_client
        self._resilient = resilient
        self._logger = logger
        self._metrics = metrics
        self._ws_transport = ws_transport

    async def run(self, stop_event: asyncio.Event) -> None:
        if not self._settings.polymarket_asset_ids:
            raise ValueError("TRADER_POLYMARKET_ASSET_IDS must be set for polymarket market data adapter")

        if self._settings.polymarket_ws_enabled and self._ws_transport is not None:
            try:
                await self._run_ws(stop_event)
                return
            except Exception as exc:
                self._metrics.inc("ws_disconnects")
                self._logger.warning("polymarket_ws_failed_fallback_polling", error=str(exc))

        await self._run_polling(stop_event)

    async def _run_ws(self, stop_event: asyncio.Event) -> None:
        self._logger.info(
            "polymarket_ws_start",
            ws_url=self._settings.polymarket_ws_url,
            asset_ids=self._settings.polymarket_asset_ids,
        )
        connection = await self._resilient.run(
            "ws.connect",
            lambda: self._ws_transport.connect(self._settings.polymarket_ws_url),  # type: ignore[union-attr]
        )
        try:
            await connection.send_json(
                {
                    "assets_ids": self._settings.polymarket_asset_ids,
                    "type": "market",
                }
            )
            while not stop_event.is_set():
                message = await self._resilient.run("ws.receive", connection.receive_json)
                await self._handle_ws_message(message)
        finally:
            await connection.close()
            self._metrics.inc("ws_disconnects")
            self._logger.info("polymarket_ws_stopped")

    async def _run_polling(self, stop_event: asyncio.Event) -> None:
        self._logger.info(
            "polymarket_polling_start",
            poll_interval_sec=self._settings.polymarket_poll_interval_sec,
            asset_ids=self._settings.polymarket_asset_ids,
        )
        while not stop_event.is_set():
            for token_id in self._settings.polymarket_asset_ids:
                snapshot = await self._client.get_orderbook_snapshot(token_id)
                price = snapshot.mid_price
                if price is None:
                    continue
                await self._publish_tick(token_id=token_id, price=price)
            await asyncio.sleep(self._settings.polymarket_poll_interval_sec)
        self._logger.info("polymarket_polling_stopped")

    async def _handle_ws_message(self, message: Any) -> None:
        if isinstance(message, list):
            for item in message:
                await self._handle_ws_message(item)
            return
        if not isinstance(message, dict):
            return

        token_id = str(message.get("asset_id") or message.get("token_id") or "")
        if not token_id:
            return
        price = self._extract_price(message)
        if price is None:
            return
        await self._publish_tick(token_id=token_id, price=price)

    async def _publish_tick(self, *, token_id: str, price: float) -> None:
        symbol = self._map_symbol(token_id)
        tick = MarketTick(symbol=symbol, price=price)
        self._metrics.inc("polymarket.market.tick_total", symbol=symbol, token_id=token_id)
        await self._bus.publish(MARKET_TICK_TOPIC, tick)

    def _map_symbol(self, token_id: str) -> str:
        if len(self._settings.polymarket_asset_ids) == 1:
            return self._settings.symbol
        return token_id

    @staticmethod
    def _extract_price(message: dict[str, Any]) -> float | None:
        if "price" in message:
            try:
                return float(message["price"])
            except (TypeError, ValueError):
                return None

        best_bid = PolymarketMarketDataFeed._to_float(message.get("best_bid"))
        best_ask = PolymarketMarketDataFeed._to_float(message.get("best_ask"))
        if best_bid is not None and best_ask is not None:
            return (best_bid + best_ask) / 2
        if best_bid is not None:
            return best_bid
        if best_ask is not None:
            return best_ask

        bids = message.get("bids")
        asks = message.get("asks")
        bid0 = PolymarketMarketDataFeed._book_price(bids, 0)
        ask0 = PolymarketMarketDataFeed._book_price(asks, 0)
        if bid0 is not None and ask0 is not None:
            return (bid0 + ask0) / 2
        return bid0 or ask0

    @staticmethod
    def _book_price(levels: Any, index: int) -> float | None:
        if not isinstance(levels, list) or len(levels) <= index:
            return None
        level = levels[index]
        if isinstance(level, dict):
            return PolymarketMarketDataFeed._to_float(level.get("price"))
        if isinstance(level, (list, tuple)) and level:
            return PolymarketMarketDataFeed._to_float(level[0])
        return None

    @staticmethod
    def _to_float(raw: Any) -> float | None:
        try:
            if raw is None:
                return None
            return float(raw)
        except (TypeError, ValueError):
            return None
