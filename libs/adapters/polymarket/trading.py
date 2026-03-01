from __future__ import annotations

import asyncio
from typing import Any

from libs.adapters.polymarket.interfaces import HttpTransport, PolymarketTradingGateway
from libs.adapters.polymarket.resilience import ResilientCaller
from libs.signer.client import ExternalSignerClient
from trader.config import Settings
from trader.execution.base import ExecutionAdapter
from trader.models import ExecutionReport, OrderIntent, OrderStatus
from trader.observability import LoggerStub, MetricsStub


class PyClobTradingGateway(PolymarketTradingGateway):
    def __init__(
        self,
        *,
        sdk_client: Any,
        resilient: ResilientCaller,
        logger: LoggerStub,
        metrics: MetricsStub,
    ) -> None:
        self._sdk_client = sdk_client
        self._resilient = resilient
        self._logger = logger
        self._metrics = metrics

    async def place_limit_order(
        self,
        *,
        token_id: str,
        side: str,
        price: float,
        size: float,
        client_order_id: str,
    ) -> dict[str, Any]:
        def call_sync() -> dict[str, Any]:
            return self._place_limit_order_sync(
                token_id=token_id,
                side=side,
                price=price,
                size=size,
                client_order_id=client_order_id,
            )

        payload = await self._resilient.run("clob.place_order", lambda: asyncio.to_thread(call_sync))
        self._metrics.inc("polymarket.trade.place_total")
        return payload

    async def cancel_order(self, order_id: str) -> dict[str, Any]:
        payload = await self._resilient.run(
            "clob.cancel_order",
            lambda: asyncio.to_thread(self._cancel_sync, order_id),
        )
        self._metrics.inc("polymarket.trade.cancel_total")
        return payload

    async def get_order(self, order_id: str) -> dict[str, Any]:
        payload = await self._resilient.run(
            "clob.get_order",
            lambda: asyncio.to_thread(self._get_order_sync, order_id),
        )
        self._metrics.inc("polymarket.trade.get_order_total")
        return payload

    def _place_limit_order_sync(
        self,
        *,
        token_id: str,
        side: str,
        price: float,
        size: float,
        client_order_id: str,
    ) -> dict[str, Any]:
        create_order = self._pick_method("create_order")
        post_order = self._pick_method("post_order")

        order_args = self._build_order_args(
            token_id=token_id,
            side=side,
            price=price,
            size=size,
            client_order_id=client_order_id,
        )
        signed_order = create_order(order_args)
        try:
            order_type = self._resolve_order_type_gtc()
            response = post_order(signed_order, order_type)
        except TypeError:
            response = post_order(signed_order)
        if not isinstance(response, dict):
            return {"raw": response}
        return response

    def _cancel_sync(self, order_id: str) -> dict[str, Any]:
        method = self._pick_method("cancel", "cancel_order", "cancel_orders")
        try:
            response = method(order_id)
        except TypeError:
            response = method([order_id])
        if isinstance(response, dict):
            return response
        return {"raw": response}

    def _get_order_sync(self, order_id: str) -> dict[str, Any]:
        method = self._pick_method("get_order", "fetch_order", "order")
        response = method(order_id)
        if isinstance(response, dict):
            return response
        return {"raw": response}

    def _build_order_args(
        self,
        *,
        token_id: str,
        side: str,
        price: float,
        size: float,
        client_order_id: str,
    ) -> Any:
        try:
            from py_clob_client.clob_types import OrderArgs  # type: ignore
            from py_clob_client.order_builder.constants import BUY, SELL  # type: ignore

            side_value = BUY if side.lower() == "buy" else SELL
            kwargs = {
                "price": price,
                "size": size,
                "side": side_value,
                "token_id": token_id,
            }
            # Some SDK versions support client_order_id; inject only when available.
            if "client_order_id" in getattr(OrderArgs, "__annotations__", {}):
                kwargs["client_order_id"] = client_order_id
            return OrderArgs(**kwargs)
        except Exception:
            return {
                "price": price,
                "size": size,
                "side": side.lower(),
                "token_id": token_id,
                "client_order_id": client_order_id,
            }

    @staticmethod
    def _resolve_order_type_gtc() -> Any:
        try:
            from py_clob_client.clob_types import OrderType  # type: ignore

            return OrderType.GTC
        except Exception:
            return "GTC"

    def _pick_method(self, *names: str) -> Any:
        for name in names:
            method = getattr(self._sdk_client, name, None)
            if callable(method):
                return method
        raise AttributeError(f"sdk client does not implement required methods: {names}")


class ExternalSignerTradingGateway(PolymarketTradingGateway):
    """CLOB trading via REST, with signature delegated to external signer service."""

    def __init__(
        self,
        *,
        clob_http: HttpTransport,
        signer_client: ExternalSignerClient,
        resilient: ResilientCaller,
        logger: LoggerStub,
        metrics: MetricsStub,
        auth_headers: dict[str, str] | None = None,
    ) -> None:
        self._clob_http = clob_http
        self._signer_client = signer_client
        self._resilient = resilient
        self._logger = logger
        self._metrics = metrics
        self._auth_headers = auth_headers or {}

    async def place_limit_order(
        self,
        *,
        token_id: str,
        side: str,
        price: float,
        size: float,
        client_order_id: str,
    ) -> dict[str, Any]:
        order_payload = {
            "token_id": token_id,
            "side": side.lower(),
            "price": price,
            "size": size,
            "client_order_id": client_order_id,
        }
        sign_result = await self._signer_client.sign_clob_order(
            order_payload=order_payload,
            request_id=client_order_id,
            metadata={"source": "trader", "operation": "place_limit_order"},
        )
        body = {
            "order": order_payload,
            "signature": sign_result.signature,
            "signature_scheme": "eip191",
            "signer": sign_result.signer_address,
        }
        payload = await self._resilient.run(
            "clob.rest.place_order",
            lambda: self._clob_http.post_json(
                "/order",
                payload=body,
                headers=self._auth_headers,
            ),
        )
        self._metrics.inc("polymarket.trade.place_total")
        return payload if isinstance(payload, dict) else {"raw": payload}

    async def cancel_order(self, order_id: str) -> dict[str, Any]:
        payload = await self._resilient.run(
            "clob.rest.cancel_order",
            lambda: self._clob_http.post_json(
                "/cancel",
                payload={"order_id": order_id},
                headers=self._auth_headers,
            ),
        )
        self._metrics.inc("polymarket.trade.cancel_total")
        return payload if isinstance(payload, dict) else {"raw": payload}

    async def get_order(self, order_id: str) -> dict[str, Any]:
        payload = await self._resilient.run(
            "clob.rest.get_order",
            lambda: self._clob_http.get_json(
                "/order",
                params={"order_id": order_id},
                headers=self._auth_headers,
            ),
        )
        self._metrics.inc("polymarket.trade.get_order_total")
        return payload if isinstance(payload, dict) else {"raw": payload}


class PolymarketExecutionAdapter(ExecutionAdapter):
    def __init__(
        self,
        *,
        settings: Settings,
        trading_gateway: PolymarketTradingGateway,
        logger: LoggerStub,
        metrics: MetricsStub,
    ) -> None:
        self._settings = settings
        self._gateway = trading_gateway
        self._logger = logger
        self._metrics = metrics

    async def place_order(self, intent: OrderIntent) -> ExecutionReport:
        token_id = self._resolve_token_id(intent.symbol)
        price = intent.limit_price if intent.limit_price is not None else 0.5
        payload = await self._gateway.place_limit_order(
            token_id=token_id,
            side=intent.side.value,
            price=price,
            size=intent.quantity,
            client_order_id=intent.client_order_id,
        )
        report = self._to_execution_report(intent=intent, payload=payload, fallback_price=price)
        self._metrics.inc("execution.polymarket.report_total", status=report.status.value)
        self._logger.info(
            "polymarket_order_result",
            client_order_id=report.client_order_id,
            trace_id=intent.trace_id,
            venue_order_id=report.venue_order_id,
            status=report.status.value,
            filled_qty=report.filled_qty,
            avg_price=report.avg_price,
        )
        return report

    async def cancel_order(self, order_id: str) -> dict[str, Any]:
        return await self._gateway.cancel_order(order_id)

    async def get_order(self, order_id: str) -> dict[str, Any]:
        return await self._gateway.get_order(order_id)

    def _resolve_token_id(self, symbol: str) -> str:
        if len(self._settings.polymarket_asset_ids) == 1:
            return self._settings.polymarket_asset_ids[0]
        if symbol in self._settings.polymarket_asset_ids:
            return symbol
        if self._settings.polymarket_asset_ids:
            return self._settings.polymarket_asset_ids[0]
        raise ValueError("TRADER_POLYMARKET_ASSET_IDS must be configured for polymarket execution adapter")

    def _to_execution_report(self, *, intent: OrderIntent, payload: dict[str, Any], fallback_price: float) -> ExecutionReport:
        raw_status = str(
            payload.get("status")
            or payload.get("state")
            or payload.get("orderStatus")
            or "submitted"
        ).lower()
        if "fill" in raw_status or "match" in raw_status:
            status = OrderStatus.FILLED
        elif "cancel" in raw_status:
            status = OrderStatus.CANCELED
        elif "reject" in raw_status or "fail" in raw_status:
            status = OrderStatus.REJECTED
        else:
            status = OrderStatus.SUBMITTED

        order_id = str(
            payload.get("orderID")
            or payload.get("id")
            or payload.get("order_id")
            or intent.client_order_id
        )
        filled_qty = self._to_float(
            payload.get("filled_size")
            or payload.get("filled")
            or payload.get("size_matched")
            or (intent.quantity if status == OrderStatus.FILLED else 0.0)
        )
        avg_price = self._to_float(payload.get("avg_price") or payload.get("price") or fallback_price)
        return ExecutionReport(
            client_order_id=intent.client_order_id,
            venue_order_id=order_id,
            status=status,
            filled_qty=filled_qty,
            avg_price=avg_price,
            reason=None if status != OrderStatus.REJECTED else raw_status,
            trace_id=intent.trace_id,
        )

    @staticmethod
    def _to_float(raw: Any) -> float:
        try:
            return float(raw)
        except (TypeError, ValueError):
            return 0.0
