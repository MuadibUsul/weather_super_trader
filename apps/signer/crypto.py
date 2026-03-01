from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Protocol

from libs.signer.models import SignOrderRequest


class KeyDecryptor(Protocol):
    def decrypt(self, ciphertext: str, *, context: str | None = None) -> str:
        ...


class LocalEnvDecryptor:
    """Prototype decryptor.

    Accepted ciphertext formats:
    - base64:<base64_encoded_plain_key>
    - plain:<hex_key>
    - <hex_key> (fallback)
    """

    def decrypt(self, ciphertext: str, *, context: str | None = None) -> str:
        value = ciphertext.strip()
        if not value:
            raise ValueError("empty private key ciphertext")
        if value.startswith("base64:"):
            raw = value.split(":", 1)[1]
            decoded = base64.b64decode(raw).decode("utf-8")
            return decoded.strip()
        if value.startswith("plain:"):
            return value.split(":", 1)[1].strip()
        return value


class KmsDecryptor:
    def decrypt(self, ciphertext: str, *, context: str | None = None) -> str:
        raise NotImplementedError("KMS decryptor placeholder: integrate cloud KMS SDK here")


class VaultTransitDecryptor:
    def decrypt(self, ciphertext: str, *, context: str | None = None) -> str:
        raise NotImplementedError("Vault decryptor placeholder: integrate hvac transit decrypt API here")


def build_decryptor(provider: str) -> KeyDecryptor:
    if provider == "local":
        return LocalEnvDecryptor()
    if provider == "kms":
        return KmsDecryptor()
    if provider == "vault":
        return VaultTransitDecryptor()
    raise ValueError(f"unsupported key provider: {provider}")


@dataclass(slots=True)
class OrderSigner:
    private_key_hex: str
    _account: Any = field(init=False, repr=False)

    def __post_init__(self) -> None:
        try:
            from eth_account import Account  # type: ignore
        except ImportError as exc:
            raise RuntimeError("eth-account is required for signer service") from exc
        self._account = Account.from_key(self.private_key_hex)

    @property
    def address(self) -> str:
        return self._account.address

    def sign_order(self, request: SignOrderRequest) -> tuple[str, str]:
        if request.payload_kind == "eip712_typed_data":
            return self._sign_eip712(request.payload)
        if request.payload_kind == "order_hash":
            return self._sign_order_hash(request.payload)
        if request.payload_kind == "clob_order":
            return self._sign_clob_order(request.payload)
        raise ValueError(f"unsupported payload kind: {request.payload_kind}")

    def _sign_eip712(self, payload: dict[str, Any] | str) -> tuple[str, str]:
        if not isinstance(payload, dict):
            raise ValueError("eip712 payload must be object")
        try:
            from eth_account.messages import encode_typed_data  # type: ignore
        except ImportError as exc:
            raise RuntimeError("eth-account does not support typed-data encoding") from exc
        signable = encode_typed_data(full_message=payload)
        signed = self._account.sign_message(signable)
        payload_hash = "0x" + signed.message_hash.hex()
        signature = signed.signature.hex()
        return _ensure_hex_prefix(signature), payload_hash

    def _sign_order_hash(self, payload: dict[str, Any] | str) -> tuple[str, str]:
        if not isinstance(payload, str):
            raise ValueError("order_hash payload must be hex string")
        normalized = _normalize_hex(payload)
        try:
            from eth_account.messages import encode_defunct  # type: ignore
        except ImportError as exc:
            raise RuntimeError("eth-account is required for order hash signing") from exc
        signable = encode_defunct(hexstr=normalized)
        signed = self._account.sign_message(signable)
        payload_hash = "0x" + signed.message_hash.hex()
        signature = signed.signature.hex()
        return _ensure_hex_prefix(signature), payload_hash

    def _sign_clob_order(self, payload: dict[str, Any] | str) -> tuple[str, str]:
        if not isinstance(payload, dict):
            raise ValueError("clob_order payload must be object")
        canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
        digest_hex = "0x" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        signature, _ = self._sign_order_hash(digest_hex)
        return signature, digest_hex


def _normalize_hex(value: str) -> str:
    text = value.strip()
    if not text.startswith("0x"):
        text = "0x" + text
    if len(text) != 66:
        raise ValueError("expected 32-byte hex hash")
    int(text[2:], 16)
    return text


def _ensure_hex_prefix(value: str) -> str:
    return value if value.startswith("0x") else "0x" + value
