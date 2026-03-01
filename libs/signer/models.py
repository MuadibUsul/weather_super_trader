from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

ALLOWED_ORDER_PRIMARY_TYPES = {"Order", "ClobOrder", "OrderArgs"}


class SignOrderRequest(BaseModel):
    payload_kind: Literal["eip712_typed_data", "order_hash", "clob_order"]
    payload: dict[str, Any] | str
    request_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_payload(self) -> "SignOrderRequest":
        if self.payload_kind == "eip712_typed_data":
            if not isinstance(self.payload, dict):
                raise ValueError("payload must be an object for eip712_typed_data")
            primary = str(self.payload.get("primaryType") or "")
            if primary not in ALLOWED_ORDER_PRIMARY_TYPES:
                raise ValueError(f"primaryType not allowed: {primary}")
        elif self.payload_kind == "order_hash":
            if not isinstance(self.payload, str):
                raise ValueError("payload must be hex hash string for order_hash")
        elif self.payload_kind == "clob_order":
            if not isinstance(self.payload, dict):
                raise ValueError("payload must be an object for clob_order")
            required = {"token_id", "side", "price", "size", "client_order_id"}
            missing = [k for k in required if k not in self.payload]
            if missing:
                raise ValueError(f"missing clob_order fields: {missing}")
        return self


class SignOrderResponse(BaseModel):
    signature: str
    signer_address: str
    algorithm: Literal["secp256k1"] = "secp256k1"
    payload_hash: str
    signed_at: datetime
    audit_id: str

    @field_validator("signature")
    @classmethod
    def _validate_signature(cls, value: str) -> str:
        if not value.startswith("0x"):
            raise ValueError("signature must be hex string with 0x prefix")
        return value

