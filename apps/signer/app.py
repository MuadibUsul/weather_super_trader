from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, status

from apps.signer.audit import AuditLogger
from apps.signer.auth import verify_bearer_token
from apps.signer.config import SignerSettings
from apps.signer.crypto import OrderSigner, build_decryptor
from apps.signer.rate_limit import SlidingWindowRateLimiter
from libs.signer.models import SignOrderRequest, SignOrderResponse


def create_app(settings: SignerSettings | None = None) -> FastAPI:
    cfg = settings or SignerSettings()
    app = FastAPI(title="external-order-signer", version="0.1.0")

    decryptor = build_decryptor(cfg.key_provider)
    private_key = decryptor.decrypt(
        cfg.private_key_ciphertext,
        context=cfg.key_decrypt_context,
    )
    signer = OrderSigner(private_key_hex=private_key)
    rate_limiter = SlidingWindowRateLimiter(limit_per_minute=cfg.rate_limit_per_minute)
    audit_logger = AuditLogger(path=cfg.audit_log_path)

    app.state.settings = cfg
    app.state.order_signer = signer
    app.state.rate_limiter = rate_limiter
    app.state.audit_logger = audit_logger

    async def auth_dependency(authorization: str | None = Header(default=None)) -> str:
        return verify_bearer_token(authorization=authorization, expected_token=cfg.auth_token)

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": cfg.signer_name,
            "address": signer.address,
            "ts": datetime.now(tz=timezone.utc).isoformat(),
        }

    @app.post("/v1/sign/order", response_model=SignOrderResponse)
    async def sign_order(
        request: SignOrderRequest,
        subject: str = Depends(auth_dependency),
    ) -> SignOrderResponse:
        if not rate_limiter.allow(subject):
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="rate limit exceeded")
        try:
            signature, payload_hash = signer.sign_order(request)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        audit_id = audit_logger.log(
            {
                "event": "sign_order",
                "subject": subject,
                "payload_kind": request.payload_kind,
                "request_id": request.request_id,
                "payload_hash": payload_hash,
                "metadata": request.metadata,
                "signer_address": signer.address,
            }
        )
        return SignOrderResponse(
            signature=signature,
            signer_address=signer.address,
            payload_hash=payload_hash,
            signed_at=datetime.now(tz=timezone.utc),
            audit_id=audit_id,
        )

    return app

