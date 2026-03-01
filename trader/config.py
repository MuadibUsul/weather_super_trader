from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRADER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "polymarket-trader-mvp"
    log_level: str = "INFO"
    json_logging: bool = True
    mode: Literal["backtest", "paper", "live"] = "paper"
    metrics_backend: Literal["stub", "prometheus"] = "stub"
    metrics_port: int = Field(default=9100, ge=1, le=65535)

    run_seconds: int = Field(default=20, ge=1)
    symbol: str = "POLY_DEMO"
    market_tick_interval_sec: float = Field(default=1.0, gt=0)
    market_start_price: float = Field(default=0.5, gt=0)
    market_price_jitter: float = Field(default=0.01, ge=0)

    strategy_package: str = "strategies"
    strategy_name: str = "demo_timer_strategy"

    demo_emit_interval_sec: int = Field(default=5, ge=1)
    demo_side: Literal["buy", "sell"] = "buy"
    demo_quantity: float = Field(default=10.0, gt=0)

    max_order_qty: float = Field(default=100.0, gt=0)
    max_order_notional: float = Field(default=500.0, gt=0)
    risk_config_path: str | None = None
    risk_reload_interval_sec: float = Field(default=2.0, gt=0)
    risk_default_max_position_per_market: float = Field(default=100.0, gt=0)
    risk_default_max_total_exposure: float = Field(default=2000.0, gt=0)
    risk_default_max_orders_per_min: int = Field(default=120, ge=1)
    risk_default_price_deviation_guard: float = Field(default=0.05, ge=0)
    risk_default_max_open_orders: int = Field(default=50, ge=1)
    risk_default_daily_loss_limit: float = Field(default=500.0, gt=0)
    risk_circuit_consecutive_failures: int = Field(default=3, ge=1)
    risk_circuit_ws_disconnect_sec: float = Field(default=30.0, gt=0)

    market_data_adapter: Literal["mock", "polymarket"] = "mock"
    execution_adapter: Literal["mock", "polymarket", "simulated"] = "mock"

    simulated_slippage_bps: float = Field(default=3.0, ge=0)
    simulated_partial_fill_ratio: float = Field(default=1.0, gt=0, le=1.0)
    simulated_allow_partial_fills: bool = False
    simulated_force_fill_on_touch: bool = True

    backtest_data_path: str | None = None
    backtest_data_format: Literal["csv", "parquet", "auto"] = "auto"
    backtest_initial_equity: float = Field(default=10000.0, gt=0)
    backtest_report_path: str = "reports/backtest_report.json"
    backtest_max_ticks: int | None = None

    polymarket_gamma_base_url: str = "https://gamma-api.polymarket.com"
    polymarket_clob_base_url: str = "https://clob.polymarket.com"
    polymarket_ws_url: str = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
    polymarket_ws_enabled: bool = True
    polymarket_poll_interval_sec: float = Field(default=2.0, gt=0)

    polymarket_asset_ids: list[str] = Field(default_factory=list)

    polymarket_timeout_sec: float = Field(default=5.0, gt=0)
    polymarket_max_retries: int = Field(default=2, ge=0)
    polymarket_retry_backoff_sec: float = Field(default=0.5, ge=0)
    polymarket_rate_limit_per_sec: float = Field(default=10.0, gt=0)

    polymarket_breaker_fail_threshold: int = Field(default=5, ge=1)
    polymarket_breaker_reset_timeout_sec: float = Field(default=15.0, gt=0)
    polymarket_breaker_half_open_max_calls: int = Field(default=1, ge=1)

    polymarket_private_key: str | None = None
    polymarket_chain_id: int = 137
    polymarket_signature_type: int = 2
    polymarket_funder: str | None = None
    polymarket_api_key: str | None = None
    polymarket_api_secret: str | None = None
    polymarket_api_passphrase: str | None = None

    external_signer_enabled: bool = False
    external_signer_base_url: str = "http://127.0.0.1:8600"
    external_signer_token: str | None = None
    external_signer_timeout_sec: float = Field(default=3.0, gt=0)
    external_signer_max_retries: int = Field(default=1, ge=0)
    external_signer_retry_backoff_sec: float = Field(default=0.2, ge=0)
    external_signer_rate_limit_per_sec: float = Field(default=20.0, gt=0)
    external_signer_breaker_fail_threshold: int = Field(default=3, ge=1)
    external_signer_breaker_reset_timeout_sec: float = Field(default=10.0, gt=0)
    external_signer_breaker_half_open_max_calls: int = Field(default=1, ge=1)

    @field_validator("polymarket_asset_ids", mode="before")
    @classmethod
    def _parse_asset_ids(cls, value: object) -> object:
        if isinstance(value, str):
            if not value.strip():
                return []
            return [item.strip() for item in value.split(",") if item.strip()]
        return value
