from __future__ import annotations

from typing import Any

from libs.signer.interfaces import SignerHttpTransport


class MockSignerTransport(SignerHttpTransport):
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.requests: list[dict[str, Any]] = []

    async def post_json(
        self,
        path: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> Any:
        self.requests.append({"path": path, "payload": payload, "headers": headers or {}})
        return self.response

    async def close(self) -> None:
        return None

