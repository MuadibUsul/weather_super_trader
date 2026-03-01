from __future__ import annotations

from typing import Any, Protocol


class SignerHttpTransport(Protocol):
    async def post_json(
        self,
        path: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> Any:
        ...

    async def close(self) -> None:
        ...

