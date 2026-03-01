# External Signer Protocol

Base URL:

- `http://<host>:<port>`

Auth:

- `Authorization: Bearer <token>`

## Health Check

`GET /healthz`

Response:

```json
{
  "status": "ok",
  "service": "order-signer",
  "address": "0x....",
  "ts": "2026-03-01T09:00:00.000000+00:00"
}
```

## Sign Order

`POST /v1/sign/order`

Request schema:

```json
{
  "payload_kind": "eip712_typed_data | order_hash | clob_order",
  "payload": {},
  "request_id": "optional-client-id",
  "metadata": {
    "source": "trader",
    "operation": "place_limit_order"
  }
}
```

Rules:

- Only order-related signatures are allowed.
- `payload_kind=eip712_typed_data` requires `primaryType` in allowlist: `Order`, `ClobOrder`, `OrderArgs`.
- Arbitrary message signing is not exposed.

Response schema:

```json
{
  "signature": "0x...",
  "signer_address": "0x...",
  "algorithm": "secp256k1",
  "payload_hash": "0x...",
  "signed_at": "2026-03-01T09:00:00.000000+00:00",
  "audit_id": "uuid"
}
```

Error codes:

- `400`: invalid payload
- `401`: auth failed
- `429`: rate limit exceeded

