from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from trader.config import Settings
from trader.models import ExecutionReport, OrderIntent, OrderStatus, RiskAction, RiskDecision, Side, utc_now
from trader.observability import LoggerStub, MetricsStub


class RiskRuleSet(BaseModel):
    max_position_per_market: float = Field(gt=0)
    max_total_exposure: float = Field(gt=0)
    max_orders_per_min: int = Field(ge=1)
    price_deviation_guard: float = Field(ge=0)
    max_open_orders: int = Field(ge=1)
    daily_loss_limit: float = Field(gt=0)
    circuit_consecutive_failures: int = Field(ge=1)
    circuit_ws_disconnect_sec: float = Field(gt=0)


class RiskConfig(BaseModel):
    rules: RiskRuleSet


class RiskConfigLoader:
    def __init__(
        self,
        *,
        path: str | None,
        defaults: RiskConfig,
        reload_interval_sec: float,
        logger: LoggerStub,
    ) -> None:
        self._path = Path(path) if path else None
        self._defaults = defaults
        self._reload_interval = timedelta(seconds=reload_interval_sec)
        self._logger = logger
        self._last_checked_at: datetime | None = None
        self._last_content_hash: str | None = None
        self._current = defaults

    def current(self) -> RiskConfig:
        return self._current

    def refresh_if_needed(self, now: datetime | None = None) -> RiskConfig:
        ts = now or utc_now()
        if self._last_checked_at is not None and ts - self._last_checked_at < self._reload_interval:
            return self._current
        self._last_checked_at = ts
        if self._path is None:
            return self._current
        if not self._path.exists():
            return self._current

        content = self._path.read_text(encoding="utf-8")
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if self._last_content_hash is not None and content_hash == self._last_content_hash:
            return self._current
        self._last_content_hash = content_hash

        loaded = self._load_config_file(self._path, content)
        self._current = loaded
        self._logger.info(
            "risk_config_reloaded",
            path=str(self._path),
            max_position_per_market=loaded.rules.max_position_per_market,
            max_total_exposure=loaded.rules.max_total_exposure,
            max_orders_per_min=loaded.rules.max_orders_per_min,
            price_deviation_guard=loaded.rules.price_deviation_guard,
            max_open_orders=loaded.rules.max_open_orders,
            daily_loss_limit=loaded.rules.daily_loss_limit,
        )
        return self._current

    def _load_config_file(self, path: Path, content: str) -> RiskConfig:
        ext = path.suffix.lower()
        if ext == ".json":
            data = json.loads(content)
        elif ext in {".yaml", ".yml"}:
            try:
                import yaml  # type: ignore
            except ImportError as exc:
                raise RuntimeError("PyYAML is required for YAML risk config files") from exc
            data = yaml.safe_load(content)
        else:
            raise ValueError(f"unsupported risk config extension: {path.suffix}")
        if data is None:
            data = {}
        if "rules" not in data:
            data = {"rules": data}
        return RiskConfig.model_validate(data)


@dataclass(slots=True)
class PositionState:
    quantity: float = 0.0
    average_price: float = 0.0


@dataclass(slots=True)
class CircuitState:
    is_open: bool = False
    reason: str | None = None
    opened_at: datetime | None = None


@dataclass(slots=True)
class RiskManager:
    settings: Settings
    logger: LoggerStub
    metrics: MetricsStub
    _config_loader: RiskConfigLoader = field(init=False, repr=False)
    _positions: dict[str, PositionState] = field(default_factory=dict, init=False, repr=False)
    _open_orders: dict[str, tuple[str, Side, float, float]] = field(default_factory=dict, init=False, repr=False)
    _order_timestamps: deque[datetime] = field(default_factory=deque, init=False, repr=False)
    _last_prices: dict[str, float] = field(default_factory=dict, init=False, repr=False)
    _realized_pnl_today: float = field(default=0.0, init=False, repr=False)
    _peak_realized_pnl_today: float = field(default=0.0, init=False, repr=False)
    _max_drawdown_today: float = field(default=0.0, init=False, repr=False)
    _active_day: date = field(default_factory=lambda: utc_now().astimezone(UTC).date(), init=False, repr=False)
    _consecutive_order_failures: int = field(default=0, init=False, repr=False)
    _last_market_data_at: datetime | None = field(default=None, init=False, repr=False)
    _ws_disconnected_since: datetime | None = field(default=None, init=False, repr=False)
    _circuit: CircuitState = field(default_factory=CircuitState, init=False, repr=False)

    def __post_init__(self) -> None:
        defaults = RiskConfig(
            rules=RiskRuleSet(
                max_position_per_market=self.settings.risk_default_max_position_per_market,
                max_total_exposure=self.settings.risk_default_max_total_exposure,
                max_orders_per_min=self.settings.risk_default_max_orders_per_min,
                price_deviation_guard=self.settings.risk_default_price_deviation_guard,
                max_open_orders=self.settings.risk_default_max_open_orders,
                daily_loss_limit=self.settings.risk_default_daily_loss_limit,
                circuit_consecutive_failures=self.settings.risk_circuit_consecutive_failures,
                circuit_ws_disconnect_sec=self.settings.risk_circuit_ws_disconnect_sec,
            )
        )
        self._config_loader = RiskConfigLoader(
            path=self.settings.risk_config_path,
            defaults=defaults,
            reload_interval_sec=self.settings.risk_reload_interval_sec,
            logger=self.logger,
        )
        self._config_loader.refresh_if_needed()

    @property
    def circuit_open(self) -> bool:
        return self._circuit.is_open

    @property
    def circuit_reason(self) -> str | None:
        return self._circuit.reason

    @property
    def realized_pnl_today(self) -> float:
        return self._realized_pnl_today

    def evaluate_pre_trade(self, intent: OrderIntent, market_price: float) -> RiskDecision:
        now = intent.created_at
        self._roll_day(now)
        config = self._config_loader.refresh_if_needed(now=now)
        rules = config.rules
        self._last_prices[intent.symbol] = market_price
        self._check_ws_health(now=now, rules=rules)
        if self._circuit.is_open:
            return self._reject(f"circuit_open: {self._circuit.reason}")

        if self._realized_pnl_today <= -rules.daily_loss_limit:
            return self._reject("daily_loss_limit breached")

        self._prune_order_window(now=now)
        if len(self._order_timestamps) >= rules.max_orders_per_min:
            return self._reject("max_orders_per_min exceeded")

        if len(self._open_orders) >= rules.max_open_orders:
            return self._reject("max_open_orders exceeded")

        desired_qty = intent.quantity
        if desired_qty <= 0:
            return self._reject("quantity must be positive")

        desired_price = intent.limit_price if intent.limit_price is not None else market_price
        if desired_price <= 0:
            return self._reject("price must be positive")

        adjusted_qty: float | None = None
        adjusted_price: float | None = None
        reasons: list[str] = []

        if market_price > 0 and rules.price_deviation_guard > 0:
            deviation = abs(desired_price - market_price) / market_price
            if deviation > rules.price_deviation_guard:
                upper = market_price * (1 + rules.price_deviation_guard)
                lower = market_price * (1 - rules.price_deviation_guard)
                bounded = min(max(desired_price, lower), upper)
                adjusted_price = bounded
                desired_price = bounded
                reasons.append("price_deviation_guard adjusted price")

        side_sign = 1.0 if intent.side == Side.BUY else -1.0
        current_position = self._positions.get(intent.symbol, PositionState()).quantity

        qty_by_market_limit = self._max_quantity_for_abs_limit(
            current_position=current_position,
            side_sign=side_sign,
            abs_limit=rules.max_position_per_market,
        )
        if desired_qty > qty_by_market_limit:
            if qty_by_market_limit <= 0:
                return self._reject("max_position_per_market exceeded")
            adjusted_qty = qty_by_market_limit
            desired_qty = qty_by_market_limit
            reasons.append("max_position_per_market adjusted quantity")

        qty_by_total_exposure = self._max_quantity_for_total_exposure(
            symbol=intent.symbol,
            current_position=current_position,
            side_sign=side_sign,
            price=desired_price,
            abs_exposure_limit=rules.max_total_exposure,
        )
        if desired_qty > qty_by_total_exposure:
            if qty_by_total_exposure <= 0:
                return self._reject("max_total_exposure exceeded")
            adjusted_qty = qty_by_total_exposure
            desired_qty = qty_by_total_exposure
            reasons.append("max_total_exposure adjusted quantity")

        if desired_qty <= 0:
            return self._reject("quantity reduced to zero by risk constraints")

        if adjusted_qty is not None or adjusted_price is not None:
            return RiskDecision(
                action=RiskAction.ADJUST,
                allowed=True,
                reason="; ".join(reasons) if reasons else "risk adjusted order",
                adjusted_quantity=adjusted_qty,
                adjusted_price=adjusted_price,
            )
        self.metrics.inc("risk.allow_total")
        return RiskDecision(action=RiskAction.ALLOW, allowed=True)

    def on_order_submitted(self, intent: OrderIntent, effective_quantity: float, effective_price: float) -> None:
        now = utc_now()
        self._open_orders[intent.client_order_id] = (
            intent.symbol,
            intent.side,
            effective_quantity,
            effective_price,
        )
        self._order_timestamps.append(now)
        self._prune_order_window(now)
        self.metrics.inc("risk.order_submitted_total")

    def on_execution_report(self, intent: OrderIntent, report: ExecutionReport) -> None:
        if report.status in {OrderStatus.FILLED, OrderStatus.REJECTED, OrderStatus.CANCELED}:
            self._open_orders.pop(report.client_order_id, None)

        if report.status == OrderStatus.FILLED and report.filled_qty > 0:
            self._apply_fill(
                symbol=intent.symbol,
                side=intent.side,
                quantity=report.filled_qty,
                price=report.avg_price,
            )
            self._consecutive_order_failures = 0
            self.metrics.inc("risk.fill_total")
        elif report.status == OrderStatus.REJECTED:
            self._record_order_failure("execution_rejected")
        elif report.status == OrderStatus.SUBMITTED:
            self._consecutive_order_failures = 0

    def on_order_failure(self, reason: str) -> None:
        self._record_order_failure(reason)

    def on_market_data_heartbeat(self, ts: datetime | None = None) -> None:
        self._last_market_data_at = ts or utc_now()
        self._ws_disconnected_since = None

    def on_ws_disconnect(self, ts: datetime | None = None) -> None:
        self._ws_disconnected_since = ts or utc_now()
        self.metrics.inc("ws_disconnects")

    def on_ws_reconnect(self) -> None:
        self._ws_disconnected_since = None
        self._last_market_data_at = utc_now()

    def report_reconciliation(self, ok: bool, reason: str | None = None) -> None:
        if ok:
            self.metrics.inc("risk.reconcile_ok_total")
            return
        self.metrics.inc("risk.reconcile_fail_total")
        self._trip_circuit(reason or "reconciliation_failed")

    def check_health(self, now: datetime | None = None) -> None:
        config = self._config_loader.refresh_if_needed(now=now or utc_now())
        self._check_ws_health(now=now or utc_now(), rules=config.rules)

    def _check_ws_health(self, *, now: datetime, rules: RiskRuleSet) -> None:
        if self._ws_disconnected_since is not None:
            disconnected_for = now - self._ws_disconnected_since
            if disconnected_for.total_seconds() > rules.circuit_ws_disconnect_sec:
                self._trip_circuit(f"ws_disconnected>{rules.circuit_ws_disconnect_sec}s")
                return
        if self._last_market_data_at is None:
            return
        stale_for = now - self._last_market_data_at
        if stale_for.total_seconds() > rules.circuit_ws_disconnect_sec:
            self._trip_circuit(f"market_data_disconnected>{rules.circuit_ws_disconnect_sec}s")

    def _record_order_failure(self, reason: str) -> None:
        self._consecutive_order_failures += 1
        self.metrics.inc("risk.order_failure_total")
        rules = self._config_loader.current().rules
        if self._consecutive_order_failures >= rules.circuit_consecutive_failures:
            self._trip_circuit(f"consecutive_order_failures:{reason}")

    def _trip_circuit(self, reason: str) -> None:
        if self._circuit.is_open:
            return
        self._circuit.is_open = True
        self._circuit.reason = reason
        self._circuit.opened_at = utc_now()
        self.metrics.inc("risk.circuit_open_total")
        self.logger.error("risk_circuit_open", reason=reason)

    def _roll_day(self, now: datetime) -> None:
        current_day = now.astimezone(UTC).date()
        if current_day != self._active_day:
            self._active_day = current_day
            self._realized_pnl_today = 0.0
            self._peak_realized_pnl_today = 0.0
            self._max_drawdown_today = 0.0
            self.metrics.inc("risk.daily_roll_total")

    def _prune_order_window(self, now: datetime) -> None:
        cutoff = now - timedelta(minutes=1)
        while self._order_timestamps and self._order_timestamps[0] < cutoff:
            self._order_timestamps.popleft()

    def _apply_fill(self, *, symbol: str, side: Side, quantity: float, price: float) -> None:
        state = self._positions.setdefault(symbol, PositionState())
        fill_signed = quantity if side == Side.BUY else -quantity
        prev_qty = state.quantity
        prev_avg = state.average_price
        new_qty = prev_qty + fill_signed

        if prev_qty == 0 or prev_qty * fill_signed > 0:
            combined_abs = abs(prev_qty) + abs(fill_signed)
            if combined_abs > 0:
                state.average_price = ((abs(prev_qty) * prev_avg) + (abs(fill_signed) * price)) / combined_abs
            state.quantity = new_qty
        else:
            closed = min(abs(prev_qty), abs(fill_signed))
            direction = 1.0 if prev_qty > 0 else -1.0
            realized = closed * (price - prev_avg) * direction
            self._realized_pnl_today += realized

            if new_qty == 0:
                state.quantity = 0.0
                state.average_price = 0.0
            elif prev_qty * new_qty > 0:
                state.quantity = new_qty
            else:
                state.quantity = new_qty
                state.average_price = price

        self._last_prices[symbol] = price
        self.metrics.observe("risk.realized_pnl_today", self._realized_pnl_today)
        self.metrics.observe("pnl", self._realized_pnl_today)
        self._peak_realized_pnl_today = max(self._peak_realized_pnl_today, self._realized_pnl_today)
        self._max_drawdown_today = max(self._max_drawdown_today, self._peak_realized_pnl_today - self._realized_pnl_today)
        self.metrics.observe("drawdown", self._max_drawdown_today)

    def _max_quantity_for_abs_limit(
        self,
        *,
        current_position: float,
        side_sign: float,
        abs_limit: float,
    ) -> float:
        if side_sign > 0:
            return max(0.0, abs_limit - current_position)
        return max(0.0, current_position + abs_limit)

    def _max_quantity_for_total_exposure(
        self,
        *,
        symbol: str,
        current_position: float,
        side_sign: float,
        price: float,
        abs_exposure_limit: float,
    ) -> float:
        if price <= 0:
            return 0.0
        exposure_other = 0.0
        for market, state in self._positions.items():
            if market == symbol:
                continue
            px = self._last_prices.get(market, price)
            exposure_other += abs(state.quantity) * px
        remaining = abs_exposure_limit - exposure_other
        if remaining <= 0:
            return 0.0
        max_abs_position_for_symbol = remaining / price
        return self._max_quantity_for_abs_limit(
            current_position=current_position,
            side_sign=side_sign,
            abs_limit=max_abs_position_for_symbol,
        )

    def _reject(self, reason: str) -> RiskDecision:
        self.metrics.inc("risk.deny_total")
        self.metrics.inc("risk_rejects")
        self.logger.warning("risk_denied", reason=reason)
        return RiskDecision(action=RiskAction.REJECT, allowed=False, reason=reason)


class RiskEngine(RiskManager):
    """Backward-compatible alias for existing imports."""
