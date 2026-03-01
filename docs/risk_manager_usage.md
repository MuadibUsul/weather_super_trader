# RiskManager Usage

## 1) Configure risk file

Use JSON or YAML:

- `configs/risk.example.json`
- `configs/risk.example.yaml`

## 2) Enable in trader

Set environment variables:

```env
TRADER_RISK_CONFIG_PATH=configs/risk.example.yaml
TRADER_RISK_RELOAD_INTERVAL_SEC=2
```

`TraderService` already wires `RiskManager`:

- pre-trade: `evaluate_pre_trade(...)`
- order submit: `on_order_submitted(...)`
- execution result: `on_execution_report(...)`
- failure path: `on_order_failure(...)`
- market health monitor: `check_health(...)`

## 3) Runtime hot update

Edit the config file while `python -m apps.trader` is running.
`RiskManager` reloads by mtime polling and applies new limits without restart.

## 4) Circuit breaker triggers

- consecutive order failures: `circuit_consecutive_failures`
- ws disconnect timeout: `circuit_ws_disconnect_sec`
- reconciliation failure: call `report_reconciliation(ok=False, reason=...)`

