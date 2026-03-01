from __future__ import annotations

from typing import Any

from libs.signer.interfaces import SignerHttpTransport


class HttpxSignerTransport(SignerHttpTransport):
    def __init__(
        self,
        *,
        base_url: str,
        client: Any | None = None,
        default_headers: dict[str, str] | None = None,
    ) -> None:
        try:
            import httpx  # type: ignore
        except ImportError as exc:
            raise RuntimeError("httpx is required for signer HTTP client transport") from exc
        self._httpx = httpx
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=default_headers,
        )

    async def post_json(
        self,
        path: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> Any:
        response = await self._client.post(path, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

