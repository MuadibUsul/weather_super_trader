# Polymarket Adapter Usage

## Install Dependencies

```bash
pip install httpx websockets py-clob-client pydantic-settings
```

## Configure Environment

Copy `.env.polymarket.example` into `.env` and fill real values:

- `TRADER_MARKET_DATA_ADAPTER=polymarket`
- `TRADER_EXECUTION_ADAPTER=polymarket`
- `TRADER_POLYMARKET_ASSET_IDS=<token_id_1>,<token_id_2>`
- `TRADER_POLYMARKET_PRIVATE_KEY=<private_key_hex>`

If using external signer (recommended for key isolation):

- `TRADER_EXTERNAL_SIGNER_ENABLED=true`
- `TRADER_EXTERNAL_SIGNER_BASE_URL=http://127.0.0.1:8600`
- `TRADER_EXTERNAL_SIGNER_TOKEN=<same_token_as_signer_service>`
- Omit `TRADER_POLYMARKET_PRIVATE_KEY` in trader process.

Recommended:

- Keep `TRADER_POLYMARKET_WS_ENABLED=true` for websocket streaming.
- When websocket is unavailable, adapter automatically falls back to polling.

## Run

```bash
python -m apps.trader
```

Run signer service separately:

```bash
python -m apps.signer
```

## Adapter Entry Points

- Read-only REST:
  - `PolymarketReadOnlyClient.list_markets()`
  - `PolymarketReadOnlyClient.get_orderbook_snapshot(token_id)`
- Market stream:
  - `PolymarketMarketDataFeed` (WS first, polling fallback)
- Trading:
  - `PolymarketExecutionAdapter` through `PyClobTradingGateway`
  - Supports place order / cancel order / query order methods
