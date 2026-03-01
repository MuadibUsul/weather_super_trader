from __future__ import annotations

from typing import Any, Protocol


class HttpTransport(Protocol):
    async def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        ...

    async def post_json(
        self,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        ...

    async def close(self) -> None:
        ...


class WebSocketConnection(Protocol):
    async def send_json(self, payload: dict[str, Any]) -> None:
        ...

    async def receive_json(self) -> Any:
        ...

    async def close(self) -> None:
        ...


class WebSocketTransport(Protocol):
    async def connect(self, url: str) -> WebSocketConnection:
        ...


class PolymarketTradingGateway(Protocol):
    async def place_limit_order(
        self,
        *,
        token_id: str,
        side: str,
        price: float,
        size: float,
        client_order_id: str,
    ) -> dict[str, Any]:
        ...

    async def cancel_order(self, order_id: str) -> dict[str, Any]:
        ...

    async def get_order(self, order_id: str) -> dict[str, Any]:
        ...
