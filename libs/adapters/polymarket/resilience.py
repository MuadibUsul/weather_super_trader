from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Awaitable, Callable, TypeVar

from trader.observability import LoggerStub, MetricsStub

T = TypeVar("T")


class CircuitOpenError(RuntimeError):
    pass


class BreakerState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(slots=True)
class CircuitBreaker:
    failure_threshold: int
    reset_timeout_sec: float
    half_open_max_calls: int
    logger: LoggerStub
    metrics: MetricsStub
    _state: BreakerState = BreakerState.CLOSED
    _failure_count: int = 0
    _opened_at: datetime | None = None
    _half_open_calls: int = 0

    def before_call(self) -> None:
        now = datetime.utcnow()
        if self._state == BreakerState.OPEN:
            if self._opened_at is None:
                self._opened_at = now
            if now - self._opened_at >= timedelta(seconds=self.reset_timeout_sec):
                self._state = BreakerState.HALF_OPEN
                self._half_open_calls = 0
                self.logger.warning("circuit_half_open")
            else:
                self.metrics.inc("polymarket.breaker.blocked_total")
                raise CircuitOpenError("circuit is open")
        if self._state == BreakerState.HALF_OPEN:
            if self._half_open_calls >= self.half_open_max_calls:
                self.metrics.inc("polymarket.breaker.blocked_total")
                raise CircuitOpenError("circuit half-open call limit reached")
            self._half_open_calls += 1

    def on_success(self) -> None:
        if self._state != BreakerState.CLOSED:
            self.logger.info("circuit_closed")
        self._state = BreakerState.CLOSED
        self._failure_count = 0
        self._opened_at = None
        self._half_open_calls = 0

    def on_failure(self, error: Exception) -> None:
        self._failure_count += 1
        self.metrics.inc("polymarket.breaker.failure_total")
        self.logger.warning("circuit_failure", count=self._failure_count, error=str(error))
        if self._failure_count >= self.failure_threshold:
            self._state = BreakerState.OPEN
            self._opened_at = datetime.utcnow()
            self.logger.error("circuit_opened", failure_threshold=self.failure_threshold)


@dataclass(slots=True, frozen=True)
class RetryPolicy:
    max_retries: int
    backoff_sec: float


class AsyncRateLimiter:
    def __init__(self, rate_per_sec: float) -> None:
        self._min_interval = 1.0 / rate_per_sec
        self._lock = asyncio.Lock()
        self._last_time = 0.0

    async def acquire(self) -> None:
        loop = asyncio.get_running_loop()
        async with self._lock:
            now = loop.time()
            delay = self._last_time + self._min_interval - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_time = loop.time()


class ResilientCaller:
    def __init__(
        self,
        *,
        timeout_sec: float,
        retry: RetryPolicy,
        rate_limiter: AsyncRateLimiter,
        breaker: CircuitBreaker,
        logger: LoggerStub,
        metrics: MetricsStub,
    ) -> None:
        self._timeout_sec = timeout_sec
        self._retry = retry
        self._rate_limiter = rate_limiter
        self._breaker = breaker
        self._logger = logger
        self._metrics = metrics

    async def run(self, op_name: str, fn: Callable[[], Awaitable[T]]) -> T:
        attempt = 0
        while True:
            attempt += 1
            await self._rate_limiter.acquire()
            self._breaker.before_call()
            try:
                started = asyncio.get_running_loop().time()
                result = await asyncio.wait_for(fn(), timeout=self._timeout_sec)
                latency = asyncio.get_running_loop().time() - started
                self._breaker.on_success()
                self._metrics.inc("polymarket.call.success_total", operation=op_name)
                self._metrics.observe("api_latency", latency, operation=op_name)
                return result
            except Exception as exc:
                self._breaker.on_failure(exc)
                self._metrics.inc("polymarket.call.error_total", operation=op_name)
                if attempt > self._retry.max_retries:
                    self._logger.error("polymarket_call_failed", operation=op_name, attempts=attempt, error=str(exc))
                    raise
                backoff = self._retry.backoff_sec * attempt
                self._logger.warning(
                    "polymarket_call_retrying",
                    operation=op_name,
                    attempt=attempt,
                    backoff_sec=backoff,
                    error=str(exc),
                )
                await asyncio.sleep(backoff)
