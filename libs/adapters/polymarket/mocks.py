from __future__ import annotations

import asyncio
from collections import deque
from typing import Any

from libs.adapters.polymarket.interfaces import HttpTransport, PolymarketTradingGateway, WebSocketConnection, WebSocketTransport


class MockHttpTransport(HttpTransport):
    def __init__(self, responses: dict[tuple[str, str], Any]) -> None:
        self._responses = responses

    async def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        return self._responses[("GET", path)]

    async def post_json(
        self,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        return self._responses[("POST", path)]

    async def close(self) -> None:
        return None


class MockWebSocketConnection(WebSocketConnection):
    def __init__(self, messages: list[Any]) -> None:
        self._messages = deque(messages)
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, payload: dict[str, Any]) -> None:
        self.sent.append(payload)

    async def receive_json(self) -> Any:
        if not self._messages:
            await asyncio.sleep(0.01)
            return {}
        return self._messages.popleft()

    async def close(self) -> None:
        return None


class MockWebSocketTransport(WebSocketTransport):
    def __init__(self, connection: MockWebSocketConnection) -> None:
        self._connection = connection

    async def connect(self, url: str) -> WebSocketConnection:
        return self._connection


class MockTradingGateway(PolymarketTradingGateway):
    def __init__(self) -> None:
        self.orders: dict[str, dict[str, Any]] = {}

    async def place_limit_order(
        self,
        *,
        token_id: str,
        side: str,
        price: float,
        size: float,
        client_order_id: str,
    ) -> dict[str, Any]:
        order_id = f"MOCK-{client_order_id[:8]}"
        self.orders[order_id] = {
            "orderID": order_id,
            "status": "live",
            "asset_id": token_id,
            "side": side,
            "price": price,
            "original_size": size,
        }
        return self.orders[order_id]

    async def cancel_order(self, order_id: str) -> dict[str, Any]:
        order = self.orders.get(order_id, {"orderID": order_id, "status": "not_found"})
        order["status"] = "canceled"
        return order

    async def get_order(self, order_id: str) -> dict[str, Any]:
        return self.orders.get(order_id, {"orderID": order_id, "status": "not_found"})
