from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone


@dataclass(slots=True)
class SlidingWindowRateLimiter:
    limit_per_minute: int
    _windows: dict[str, deque[datetime]] = field(default_factory=dict)

    def allow(self, subject: str) -> bool:
        now = datetime.now(tz=timezone.utc)
        start = now - timedelta(minutes=1)
        window = self._windows.setdefault(subject, deque())
        while window and window[0] < start:
            window.popleft()
        if len(window) >= self.limit_per_minute:
            return False
        window.append(now)
        return True

