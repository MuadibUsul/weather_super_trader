# Weather Super Trader

Polymarket-oriented trading framework with:

- plugin strategy runtime
- risk gate + circuit breaker
- external signer service (key isolation)
- backtest / paper / live modes
- Prometheus metrics + JSON structured logs

## 1) Quick Start (Local)

Install:

```bash
pip install -r requirements-dev.txt
```

Run paper mode (safe, no real API orders):

```bash
set TRADER_MODE=paper
set TRADER_MARKET_DATA_ADAPTER=mock
set TRADER_EXECUTION_ADAPTER=simulated
python -m apps.trader
```

Run backtest:

```bash
python -m apps.backtester --data data/sample_ticks.csv --format csv --strategy demo_timer_strategy --output reports/backtest_report.json
```

Run signer service:

```bash
set SIGNER_PRIVATE_KEY_CIPHERTEXT=plain:0x59c6995e998f97a5a0044966f094538e5f8e4d95b5f5a2f9f0d6f0f5d5f8f6b7
set SIGNER_AUTH_TOKEN=dev-signer-token
python -m apps.signer
```

## 2) Docker Compose

Starts `postgres + redis + signer + trader`:

```bash
docker compose up --build
```

Services:

- Postgres: `localhost:5432`
- Redis: `localhost:6379`
- Signer API: `localhost:8600`
- Trader Prometheus metrics: `localhost:9100`

## 3) Mode Switching

Use `TRADER_MODE`:

- `backtest`: use `apps.backtester`
- `paper`: real-time market data + simulated execution
- `live`: real market + real execution adapter

Common examples:

```env
# paper
TRADER_MODE=paper
TRADER_MARKET_DATA_ADAPTER=polymarket
TRADER_EXECUTION_ADAPTER=simulated

# live
TRADER_MODE=live
TRADER_MARKET_DATA_ADAPTER=polymarket
TRADER_EXECUTION_ADAPTER=polymarket
```

## 4) Observability

### Prometheus metrics

Enable:

```env
TRADER_METRICS_BACKEND=prometheus
TRADER_METRICS_PORT=9100
```

Key metrics emitted:

- `orders_sent`
- `orders_filled`
- `pnl`
- `drawdown`
- `api_latency`
- `ws_disconnects`
- `risk_rejects`

### Structured logging

Enable JSON logs:

```env
TRADER_JSON_LOGGING=true
```

`trace_id` is attached to `OrderIntent` and propagated through:

- strategy signal log
- risk decision
- order submission
- execution report

## 5) Risk Configuration (Hot Reload)

Point trader to a YAML/JSON file:

```env
TRADER_RISK_CONFIG_PATH=configs/risk.example.yaml
TRADER_RISK_RELOAD_INTERVAL_SEC=2
```

Supported rules:

- `max_position_per_market`
- `max_total_exposure`
- `max_orders_per_min`
- `price_deviation_guard`
- `max_open_orders`
- `daily_loss_limit`

Circuit triggers:

- consecutive order failures
- ws disconnect timeout
- reconciliation failure

## 6) External Signer

Trader calls signer over HTTP:

- `POST /v1/sign/order`
- bearer token auth
- rate limited
- audit logged
- only order-related signing payloads allowed

Docs:

- `docs/signer_protocol.md`

## 7) Add a New Strategy

Create a new module under `strategies/`, export:

1. `PLUGIN_NAME`
2. `build_strategy(settings, logger, metrics)`
3. strategy class with `async def on_market_tick(self, tick) -> list[OrderIntent]`

Example:

```python
PLUGIN_NAME = "my_strategy"

def build_strategy(settings, logger, metrics):
    return MyStrategy(...)
```

Set:

```env
TRADER_STRATEGY_PACKAGE=strategies
TRADER_STRATEGY_NAME=my_strategy
```

## 8) CI

GitHub Actions workflow (`.github/workflows/ci.yml`) runs:

- `ruff check .`
- `mypy apps trader libs`
- `python -m unittest discover -s tests -p "test_*.py" -v`

