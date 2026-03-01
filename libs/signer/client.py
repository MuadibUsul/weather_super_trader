from __future__ import annotations

from typing import Any

from libs.adapters.polymarket.resilience import ResilientCaller
from libs.signer.interfaces import SignerHttpTransport
from libs.signer.models import SignOrderRequest, SignOrderResponse
from trader.observability import LoggerStub, MetricsStub


class ExternalSignerClient:
    def __init__(
        self,
        *,
        transport: SignerHttpTransport,
        resilient: ResilientCaller,
        logger: LoggerStub,
        metrics: MetricsStub,
        auth_token: str | None = None,
    ) -> None:
        self._transport = transport
        self._resilient = resilient
        self._logger = logger
        self._metrics = metrics
        self._auth_token = auth_token

    async def sign_order_eip712(
        self,
        *,
        typed_data: dict[str, Any],
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SignOrderResponse:
        request = SignOrderRequest(
            payload_kind="eip712_typed_data",
            payload=typed_data,
            request_id=request_id,
            metadata=metadata or {},
        )
        return await self._sign_order(request)

    async def sign_order_hash(
        self,
        *,
        order_hash: str,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SignOrderResponse:
        request = SignOrderRequest(
            payload_kind="order_hash",
            payload=order_hash,
            request_id=request_id,
            metadata=metadata or {},
        )
        return await self._sign_order(request)

    async def sign_clob_order(
        self,
        *,
        order_payload: dict[str, Any],
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SignOrderResponse:
        request = SignOrderRequest(
            payload_kind="clob_order",
            payload=order_payload,
            request_id=request_id,
            metadata=metadata or {},
        )
        return await self._sign_order(request)

    async def close(self) -> None:
        await self._transport.close()

    async def _sign_order(self, request: SignOrderRequest) -> SignOrderResponse:
        headers: dict[str, str] = {}
        if self._auth_token:
            headers["Authorization"] = f"Bearer {self._auth_token}"
        payload = await self._resilient.run(
            "signer.sign_order",
            lambda: self._transport.post_json(
                "/v1/sign/order",
                payload=request.model_dump(mode="json"),
                headers=headers,
            ),
        )
        response = SignOrderResponse.model_validate(payload)
        self._metrics.inc("signer.client.sign_total")
        self._logger.info(
            "signer_signed_order",
            audit_id=response.audit_id,
            signer=response.signer_address,
        )
        return response

