from __future__ import annotations

import json
from typing import Any

from libs.adapters.polymarket.interfaces import HttpTransport, WebSocketConnection, WebSocketTransport


class HttpxTransport(HttpTransport):
    def __init__(
        self,
        *,
        base_url: str,
        default_headers: dict[str, str] | None = None,
        client: Any | None = None,
    ) -> None:
        try:
            import httpx  # type: ignore
        except ImportError as exc:
            raise RuntimeError("httpx is required for Polymarket HTTP transport") from exc

        self._httpx = httpx
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=default_headers,
        )

    async def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        response = await self._client.get(path, params=params, headers=headers)
        response.raise_for_status()
        return response.json()

    async def post_json(
        self,
        path: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        response = await self._client.post(path, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


class WebsocketsConnection(WebSocketConnection):
    def __init__(self, ws: Any) -> None:
        self._ws = ws

    async def send_json(self, payload: dict[str, Any]) -> None:
        await self._ws.send(json.dumps(payload, ensure_ascii=True))

    async def receive_json(self) -> Any:
        raw = await self._ws.recv()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        if isinstance(raw, str):
            return json.loads(raw)
        return raw

    async def close(self) -> None:
        await self._ws.close()


class WebsocketsTransport(WebSocketTransport):
    async def connect(self, url: str) -> WebSocketConnection:
        try:
            import websockets  # type: ignore
        except ImportError as exc:
            raise RuntimeError("websockets is required for Polymarket websocket transport") from exc
        ws = await websockets.connect(
            url,
            open_timeout=10,
            ping_interval=20,
            ping_timeout=20,
            max_size=None,
        )
        return WebsocketsConnection(ws)
