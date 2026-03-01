from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import tempfile
import time
import unittest
from uuid import uuid4

from trader.config import Settings
from trader.models import ExecutionReport, OrderIntent, OrderStatus, RiskAction, Side
from trader.observability import LoggerStub, MetricsStub
from trader.risk import PositionState, RiskManager


def make_intent(
    *,
    symbol: str = "MKT1",
    side: Side = Side.BUY,
    quantity: float = 10.0,
    limit_price: float | None = 1.0,
) -> OrderIntent:
    return OrderIntent(
        strategy_id="s1",
        symbol=symbol,
        side=side,
        quantity=quantity,
        limit_price=limit_price,
        client_order_id=str(uuid4()),
    )


class RiskManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.logger = LoggerStub("risk-test")
        self.metrics = MetricsStub()

    def _build_manager(self, **kwargs: object) -> RiskManager:
        settings = Settings(**kwargs)
        return RiskManager(settings=settings, logger=self.logger, metrics=self.metrics)

    def test_adjusts_price_by_price_deviation_guard(self) -> None:
        manager = self._build_manager(risk_default_price_deviation_guard=0.05)
        intent = make_intent(limit_price=1.2)
        decision = manager.evaluate_pre_trade(intent=intent, market_price=1.0)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.action, RiskAction.ADJUST)
        self.assertAlmostEqual(decision.adjusted_price or 0.0, 1.05, places=6)

    def test_adjusts_quantity_by_max_position_per_market(self) -> None:
        manager = self._build_manager(risk_default_max_position_per_market=100.0)
        manager._positions["MKT1"] = PositionState(quantity=95.0, average_price=1.0)
        intent = make_intent(quantity=20.0, limit_price=1.0)
        decision = manager.evaluate_pre_trade(intent=intent, market_price=1.0)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.action, RiskAction.ADJUST)
        self.assertAlmostEqual(decision.adjusted_quantity or 0.0, 5.0, places=6)

    def test_rejects_when_max_open_orders_exceeded(self) -> None:
        manager = self._build_manager(risk_default_max_open_orders=1)
        first = make_intent()
        dec1 = manager.evaluate_pre_trade(intent=first, market_price=1.0)
        self.assertTrue(dec1.allowed)
        manager.on_order_submitted(first, effective_quantity=first.quantity, effective_price=1.0)

        second = make_intent()
        dec2 = manager.evaluate_pre_trade(intent=second, market_price=1.0)
        self.assertFalse(dec2.allowed)
        self.assertEqual(dec2.action, RiskAction.REJECT)
        self.assertIn("max_open_orders", dec2.reason or "")

    def test_rejects_when_max_orders_per_min_exceeded(self) -> None:
        manager = self._build_manager(risk_default_max_orders_per_min=1)
        first = make_intent()
        dec1 = manager.evaluate_pre_trade(intent=first, market_price=1.0)
        self.assertTrue(dec1.allowed)
        manager.on_order_submitted(first, effective_quantity=first.quantity, effective_price=1.0)

        second = make_intent()
        dec2 = manager.evaluate_pre_trade(intent=second, market_price=1.0)
        self.assertFalse(dec2.allowed)
        self.assertIn("max_orders_per_min", dec2.reason or "")

    def test_trips_circuit_after_consecutive_failures(self) -> None:
        manager = self._build_manager(risk_circuit_consecutive_failures=2)
        manager.on_order_failure("network")
        self.assertFalse(manager.circuit_open)
        manager.on_order_failure("network")
        self.assertTrue(manager.circuit_open)

    def test_trips_circuit_on_ws_disconnect_timeout(self) -> None:
        manager = self._build_manager(risk_circuit_ws_disconnect_sec=0.1)
        manager.on_ws_disconnect(datetime.now(tz=UTC) - timedelta(seconds=1))
        manager.check_health()
        self.assertTrue(manager.circuit_open)
        self.assertIn("ws_disconnected", manager.circuit_reason or "")

    def test_trips_circuit_on_reconciliation_failure(self) -> None:
        manager = self._build_manager()
        manager.report_reconciliation(ok=False, reason="mismatch")
        self.assertTrue(manager.circuit_open)
        self.assertIn("mismatch", manager.circuit_reason or "")

    def test_daily_loss_limit_blocks_new_orders(self) -> None:
        manager = self._build_manager(risk_default_daily_loss_limit=50.0)
        buy_intent = make_intent(side=Side.BUY, quantity=10.0, limit_price=10.0)
        manager.on_order_submitted(buy_intent, effective_quantity=10.0, effective_price=10.0)
        manager.on_execution_report(
            buy_intent,
            ExecutionReport(
                client_order_id=buy_intent.client_order_id,
                venue_order_id="v1",
                status=OrderStatus.FILLED,
                filled_qty=10.0,
                avg_price=10.0,
            ),
        )
        sell_intent = make_intent(side=Side.SELL, quantity=10.0, limit_price=1.0)
        manager.on_order_submitted(sell_intent, effective_quantity=10.0, effective_price=1.0)
        manager.on_execution_report(
            sell_intent,
            ExecutionReport(
                client_order_id=sell_intent.client_order_id,
                venue_order_id="v2",
                status=OrderStatus.FILLED,
                filled_qty=10.0,
                avg_price=1.0,
            ),
        )
        blocked = manager.evaluate_pre_trade(intent=make_intent(), market_price=1.0)
        self.assertFalse(blocked.allowed)
        self.assertIn("daily_loss_limit", blocked.reason or "")

    def test_hot_reload_json_config(self) -> None:
        with tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False) as f:
            path = f.name
            json.dump(
                {
                    "rules": {
                        "max_position_per_market": 100.0,
                        "max_total_exposure": 1000.0,
                        "max_orders_per_min": 100,
                        "price_deviation_guard": 0.05,
                        "max_open_orders": 1,
                        "daily_loss_limit": 500.0,
                        "circuit_consecutive_failures": 3,
                        "circuit_ws_disconnect_sec": 60.0,
                    }
                },
                f,
            )
            f.flush()

        manager = self._build_manager(
            risk_config_path=path,
            risk_reload_interval_sec=0.1,
            risk_default_max_open_orders=100,
        )
        first = make_intent()
        first_decision = manager.evaluate_pre_trade(intent=first, market_price=1.0)
        self.assertTrue(first_decision.allowed)
        manager.on_order_submitted(first, effective_quantity=first.quantity, effective_price=1.0)

        blocked = manager.evaluate_pre_trade(intent=make_intent(), market_price=1.0)
        self.assertFalse(blocked.allowed)
        self.assertIn("max_open_orders", blocked.reason or "")

        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "rules": {
                        "max_position_per_market": 100.0,
                        "max_total_exposure": 1000.0,
                        "max_orders_per_min": 100,
                        "price_deviation_guard": 0.05,
                        "max_open_orders": 5,
                        "daily_loss_limit": 500.0,
                        "circuit_consecutive_failures": 3,
                        "circuit_ws_disconnect_sec": 60.0,
                    }
                },
                f,
            )
        time.sleep(0.2)
        allowed = manager.evaluate_pre_trade(intent=make_intent(), market_price=1.0)
        self.assertTrue(allowed.allowed)


if __name__ == "__main__":
    unittest.main()
