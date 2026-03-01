from __future__ import annotations

import asyncio
from collections import defaultdict
import inspect
from typing import Any, Awaitable, Callable, DefaultDict

EventHandler = Callable[[Any], Awaitable[None] | None]


class InMemoryEventBus:
    def __init__(self) -> None:
        self._subscribers: DefaultDict[str, list[EventHandler]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def subscribe(self, topic: str, handler: EventHandler) -> None:
        async with self._lock:
            self._subscribers[topic].append(handler)

    async def publish(self, topic: str, event: Any) -> None:
        handlers = list(self._subscribers.get(topic, []))
        if not handlers:
            return
        await asyncio.gather(*(self._invoke(handler, event) for handler in handlers))

    @staticmethod
    async def _invoke(handler: EventHandler, event: Any) -> None:
        result = handler(event)
        if inspect.isawaitable(result):
            await result

