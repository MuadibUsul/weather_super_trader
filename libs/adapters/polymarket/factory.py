from __future__ import annotations

from typing import Any

from libs.adapters.polymarket.interfaces import HttpTransport, PolymarketTradingGateway, WebSocketTransport
from libs.adapters.polymarket.market_data_feed import PolymarketMarketDataFeed
from libs.adapters.polymarket.read_only import PolymarketReadOnlyClient
from libs.adapters.polymarket.resilience import AsyncRateLimiter, CircuitBreaker, ResilientCaller, RetryPolicy
from libs.adapters.polymarket.trading import (
    ExternalSignerTradingGateway,
    PolymarketExecutionAdapter,
    PyClobTradingGateway,
)
from libs.adapters.polymarket.transports import HttpxTransport, WebsocketsTransport
from libs.signer.client import ExternalSignerClient
from libs.signer.transports import HttpxSignerTransport
from trader.config import Settings
from trader.event_bus import InMemoryEventBus
from trader.execution.base import ExecutionAdapter
from trader.market_data import MarketDataFeed
from trader.observability import LoggerStub, MetricsStub


def build_polymarket_market_data_feed(
    *,
    settings: Settings,
    bus: InMemoryEventBus,
    logger: LoggerStub,
    metrics: MetricsStub,
    gamma_http: HttpTransport | None = None,
    clob_http: HttpTransport | None = None,
    ws_transport: WebSocketTransport | None = None,
) -> MarketDataFeed:
    resilient = _build_resilient_caller(settings=settings, logger=logger, metrics=metrics)
    read_only_client = PolymarketReadOnlyClient(
        gamma_http=gamma_http or HttpxTransport(base_url=settings.polymarket_gamma_base_url),
        clob_http=clob_http or HttpxTransport(base_url=settings.polymarket_clob_base_url),
        resilient=resilient,
        logger=logger,
        metrics=metrics,
    )
    ws = ws_transport
    if ws is None and settings.polymarket_ws_enabled:
        ws = WebsocketsTransport()
    return PolymarketMarketDataFeed(
        settings=settings,
        bus=bus,
        read_only_client=read_only_client,
        resilient=resilient,
        logger=logger,
        metrics=metrics,
        ws_transport=ws,
    )


def build_polymarket_execution_adapter(
    *,
    settings: Settings,
    logger: LoggerStub,
    metrics: MetricsStub,
    trading_gateway: PolymarketTradingGateway | None = None,
    sdk_client: Any | None = None,
) -> ExecutionAdapter:
    resilient = _build_resilient_caller(settings=settings, logger=logger, metrics=metrics)
    gateway = trading_gateway or _build_trading_gateway(
        settings=settings,
        logger=logger,
        metrics=metrics,
        resilient=resilient,
        sdk_client=sdk_client,
    )
    return PolymarketExecutionAdapter(
        settings=settings,
        trading_gateway=gateway,
        logger=logger,
        metrics=metrics,
    )


def _build_resilient_caller(*, settings: Settings, logger: LoggerStub, metrics: MetricsStub) -> ResilientCaller:
    rate_limiter = AsyncRateLimiter(rate_per_sec=settings.polymarket_rate_limit_per_sec)
    breaker = CircuitBreaker(
        failure_threshold=settings.polymarket_breaker_fail_threshold,
        reset_timeout_sec=settings.polymarket_breaker_reset_timeout_sec,
        half_open_max_calls=settings.polymarket_breaker_half_open_max_calls,
        logger=logger,
        metrics=metrics,
    )
    retry = RetryPolicy(
        max_retries=settings.polymarket_max_retries,
        backoff_sec=settings.polymarket_retry_backoff_sec,
    )
    return ResilientCaller(
        timeout_sec=settings.polymarket_timeout_sec,
        retry=retry,
        rate_limiter=rate_limiter,
        breaker=breaker,
        logger=logger,
        metrics=metrics,
    )


def _build_trading_gateway(
    *,
    settings: Settings,
    logger: LoggerStub,
    metrics: MetricsStub,
    resilient: ResilientCaller,
    sdk_client: Any | None = None,
) -> PolymarketTradingGateway:
    if settings.external_signer_enabled:
        signer_resilient = _build_signer_resilient_caller(settings=settings, logger=logger, metrics=metrics)
        signer_client = ExternalSignerClient(
            transport=HttpxSignerTransport(base_url=settings.external_signer_base_url),
            resilient=signer_resilient,
            logger=logger,
            metrics=metrics,
            auth_token=settings.external_signer_token,
        )
        headers = _build_clob_rest_headers(settings=settings)
        return ExternalSignerTradingGateway(
            clob_http=HttpxTransport(base_url=settings.polymarket_clob_base_url),
            signer_client=signer_client,
            resilient=resilient,
            logger=logger,
            metrics=metrics,
            auth_headers=headers,
        )
    return PyClobTradingGateway(
        sdk_client=sdk_client or _build_default_sdk_client(settings),
        resilient=resilient,
        logger=logger,
        metrics=metrics,
    )


def _build_signer_resilient_caller(*, settings: Settings, logger: LoggerStub, metrics: MetricsStub) -> ResilientCaller:
    rate_limiter = AsyncRateLimiter(rate_per_sec=settings.external_signer_rate_limit_per_sec)
    breaker = CircuitBreaker(
        failure_threshold=settings.external_signer_breaker_fail_threshold,
        reset_timeout_sec=settings.external_signer_breaker_reset_timeout_sec,
        half_open_max_calls=settings.external_signer_breaker_half_open_max_calls,
        logger=logger,
        metrics=metrics,
    )
    retry = RetryPolicy(
        max_retries=settings.external_signer_max_retries,
        backoff_sec=settings.external_signer_retry_backoff_sec,
    )
    return ResilientCaller(
        timeout_sec=settings.external_signer_timeout_sec,
        retry=retry,
        rate_limiter=rate_limiter,
        breaker=breaker,
        logger=logger,
        metrics=metrics,
    )


def _build_clob_rest_headers(*, settings: Settings) -> dict[str, str]:
    headers: dict[str, str] = {}
    if settings.polymarket_api_key:
        headers["POLY_API_KEY"] = settings.polymarket_api_key
    if settings.polymarket_api_secret:
        headers["POLY_API_SECRET"] = settings.polymarket_api_secret
    if settings.polymarket_api_passphrase:
        headers["POLY_API_PASSPHRASE"] = settings.polymarket_api_passphrase
    return headers


def _build_default_sdk_client(settings: Settings) -> Any:
    if not settings.polymarket_private_key:
        raise ValueError("TRADER_POLYMARKET_PRIVATE_KEY is required when execution_adapter=polymarket")
    try:
        from py_clob_client.client import ClobClient  # type: ignore
    except ImportError as exc:
        raise RuntimeError("py-clob-client is required for polymarket trade adapter") from exc

    kwargs: dict[str, Any] = {
        "host": settings.polymarket_clob_base_url,
        "key": settings.polymarket_private_key,
        "chain_id": settings.polymarket_chain_id,
        "signature_type": settings.polymarket_signature_type,
    }
    if settings.polymarket_funder:
        kwargs["funder"] = settings.polymarket_funder
    client = ClobClient(**kwargs)

    if settings.polymarket_api_key and settings.polymarket_api_secret and settings.polymarket_api_passphrase:
        try:
            from py_clob_client.clob_types import ApiCreds  # type: ignore

            client.set_api_creds(
                ApiCreds(
                    api_key=settings.polymarket_api_key,
                    api_secret=settings.polymarket_api_secret,
                    api_passphrase=settings.polymarket_api_passphrase,
                )
            )
        except Exception as exc:
            raise RuntimeError("failed to apply TRADER_POLYMARKET_API_* credentials to py-clob-client") from exc
    else:
        create_creds = getattr(client, "create_or_derive_api_creds", None)
        if callable(create_creds):
            creds = create_creds()
            set_creds = getattr(client, "set_api_creds", None)
            if callable(set_creds):
                set_creds(creds)

    return client
