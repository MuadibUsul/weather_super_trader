from __future__ import annotations

from typing import Any

from libs.adapters.polymarket.interfaces import HttpTransport
from libs.adapters.polymarket.models import BookLevel, MarketRef, OrderBookSnapshot
from libs.adapters.polymarket.resilience import ResilientCaller
from trader.observability import LoggerStub, MetricsStub


class PolymarketReadOnlyClient:
    def __init__(
        self,
        *,
        gamma_http: HttpTransport,
        clob_http: HttpTransport,
        resilient: ResilientCaller,
        logger: LoggerStub,
        metrics: MetricsStub,
    ) -> None:
        self._gamma_http = gamma_http
        self._clob_http = clob_http
        self._resilient = resilient
        self._logger = logger
        self._metrics = metrics

    async def list_markets(self, *, limit: int = 100, active: bool | None = None) -> list[MarketRef]:
        params: dict[str, Any] = {"limit": limit}
        if active is not None:
            params["active"] = str(active).lower()

        payload = await self._resilient.run(
            "gamma.list_markets",
            lambda: self._gamma_http.get_json("/markets", params=params),
        )
        markets: list[MarketRef] = []
        for item in self._extract_items(payload):
            market_id = str(item.get("id") or item.get("market_id") or "")
            if not market_id:
                continue
            markets.append(
                MarketRef(
                    market_id=market_id,
                    slug=item.get("slug"),
                    active=item.get("active"),
                )
            )
        self._metrics.inc("polymarket.read.markets_total")
        return markets

    async def get_orderbook_snapshot(self, token_id: str) -> OrderBookSnapshot:
        payload = await self._resilient.run(
            "clob.get_book",
            lambda: self._clob_http.get_json("/book", params={"token_id": token_id}),
        )
        snapshot = self._parse_snapshot(payload, default_token_id=token_id)
        self._metrics.inc("polymarket.read.book_total", token_id=snapshot.token_id)
        return snapshot

    async def close(self) -> None:
        await self._gamma_http.close()
        await self._clob_http.close()

    @staticmethod
    def _extract_items(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            for key in ("data", "markets", "items"):
                value = payload.get(key)
                if isinstance(value, list):
                    return [item for item in value if isinstance(item, dict)]
            return [payload]
        return []

    def _parse_snapshot(self, payload: Any, default_token_id: str) -> OrderBookSnapshot:
        if not isinstance(payload, dict):
            self._logger.warning("unexpected_orderbook_payload", payload_type=type(payload).__name__)
            return OrderBookSnapshot(token_id=default_token_id, bids=[], asks=[])

        token_id = str(payload.get("asset_id") or payload.get("token_id") or default_token_id)
        bids = self._parse_levels(payload.get("bids"))
        asks = self._parse_levels(payload.get("asks"))
        bids.sort(key=lambda x: x.price, reverse=True)
        asks.sort(key=lambda x: x.price)
        return OrderBookSnapshot(token_id=token_id, bids=bids, asks=asks)

    @staticmethod
    def _parse_levels(levels: Any) -> list[BookLevel]:
        if not isinstance(levels, list):
            return []
        parsed: list[BookLevel] = []
        for level in levels:
            if not isinstance(level, dict):
                continue
            price_raw = level.get("price")
            size_raw = level.get("size")
            try:
                price = float(price_raw)
                size = float(size_raw)
            except (TypeError, ValueError):
                continue
            parsed.append(BookLevel(price=price, size=size))
        return parsed

