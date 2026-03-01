# Backtest and Paper Mode

## Strategy Reuse

The same strategy plugin interface is reused in all modes:

- `backtest`: `python -m apps.backtester`
- `paper`: `python -m apps.trader` with simulated execution
- `live`: `python -m apps.trader` with polymarket execution

No strategy code changes are required.

## Backtester CLI

Run with sample CSV:

```bash
python -m apps.backtester --data data/sample_ticks.csv --format csv --strategy demo_timer_strategy --output reports/backtest_report.json
```

Optional:

- `--max-ticks 10000`

Output report:

- JSON summary metrics
- chart data (`equity_curve`, `drawdown_curve`)

## Paper Mode

Paper mode uses real-time market data + simulated matcher:

```env
TRADER_MODE=paper
TRADER_MARKET_DATA_ADAPTER=polymarket
TRADER_EXECUTION_ADAPTER=simulated
```

Or if `TRADER_EXECUTION_ADAPTER=polymarket` while `TRADER_MODE=paper`, trader factory automatically switches to simulated execution.

## Simulated Matcher

Controls:

```env
TRADER_SIMULATED_SLIPPAGE_BPS=3
TRADER_SIMULATED_ALLOW_PARTIAL_FILLS=false
TRADER_SIMULATED_PARTIAL_FILL_RATIO=1.0
TRADER_SIMULATED_FORCE_FILL_ON_TOUCH=true
```

## Historical Data Format

CSV required columns:

- `ts` (ISO8601 timestamp, e.g. `2026-02-28T00:00:00+00:00`)
- `symbol`
- `price`

Optional:

- `volume`

Parquet supports the same columns.

