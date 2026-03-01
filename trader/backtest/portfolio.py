from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from trader.models import Side


@dataclass(slots=True)
class Position:
    quantity: float = 0.0
    avg_price: float = 0.0


@dataclass(slots=True)
class FillRecord:
    ts: datetime
    symbol: str
    side: Side
    quantity: float
    price: float
    client_order_id: str


@dataclass(slots=True)
class PortfolioTracker:
    initial_equity: float
    _positions: dict[str, Position] = field(default_factory=dict, init=False, repr=False)
    _realized_pnl: float = field(default=0.0, init=False, repr=False)
    _closed_trade_pnls: list[float] = field(default_factory=list, init=False, repr=False)
    fills: list[FillRecord] = field(default_factory=list, init=False)
    equity_curve: list[dict[str, Any]] = field(default_factory=list, init=False)

    def on_fill(
        self,
        *,
        ts: datetime,
        symbol: str,
        side: Side,
        quantity: float,
        price: float,
        client_order_id: str,
    ) -> None:
        self.fills.append(
            FillRecord(
                ts=ts,
                symbol=symbol,
                side=side,
                quantity=quantity,
                price=price,
                client_order_id=client_order_id,
            )
        )
        state = self._positions.setdefault(symbol, Position())
        signed_qty = quantity if side == Side.BUY else -quantity
        prev_qty = state.quantity
        prev_avg = state.avg_price
        new_qty = prev_qty + signed_qty

        if prev_qty == 0 or prev_qty * signed_qty > 0:
            combined_abs = abs(prev_qty) + abs(signed_qty)
            state.avg_price = ((abs(prev_qty) * prev_avg) + (abs(signed_qty) * price)) / combined_abs if combined_abs > 0 else 0.0
            state.quantity = new_qty
            return

        closed = min(abs(prev_qty), abs(signed_qty))
        direction = 1.0 if prev_qty > 0 else -1.0
        realized = closed * (price - prev_avg) * direction
        self._realized_pnl += realized
        self._closed_trade_pnls.append(realized)

        if new_qty == 0:
            state.quantity = 0.0
            state.avg_price = 0.0
        elif prev_qty * new_qty > 0:
            state.quantity = new_qty
        else:
            state.quantity = new_qty
            state.avg_price = price

    def mark_to_market(self, *, ts: datetime, prices: dict[str, float]) -> float:
        unrealized = 0.0
        for symbol, state in self._positions.items():
            px = prices.get(symbol)
            if px is None:
                continue
            unrealized += state.quantity * (px - state.avg_price)
        equity = self.initial_equity + self._realized_pnl + unrealized
        self.equity_curve.append({"ts": ts.isoformat(), "equity": equity})
        return equity

    def snapshot(self) -> dict[str, Any]:
        if not self.equity_curve:
            equity = self.initial_equity + self._realized_pnl
            self.equity_curve.append({"ts": "", "equity": equity})

        equities = [float(point["equity"]) for point in self.equity_curve]
        peak = equities[0]
        max_drawdown = 0.0
        drawdown_curve: list[dict[str, Any]] = []
        for point in self.equity_curve:
            eq = float(point["equity"])
            peak = max(peak, eq)
            dd = peak - eq
            max_drawdown = max(max_drawdown, dd)
            drawdown_curve.append({"ts": point["ts"], "drawdown": dd})

        closed = self._closed_trade_pnls
        wins = [x for x in closed if x > 0]
        win_rate = (len(wins) / len(closed)) if closed else 0.0
        total_return = equities[-1] - self.initial_equity

        return {
            "summary": {
                "initial_equity": self.initial_equity,
                "final_equity": equities[-1],
                "total_return": total_return,
                "realized_pnl": self._realized_pnl,
                "max_drawdown": max_drawdown,
                "win_rate": win_rate,
                "closed_trades": len(closed),
                "fills": len(self.fills),
            },
            "chart_data": {
                "equity_curve": self.equity_curve,
                "drawdown_curve": drawdown_curve,
            },
            "fills": [
                {
                    "ts": f.ts.isoformat(),
                    "symbol": f.symbol,
                    "side": f.side.value,
                    "quantity": f.quantity,
                    "price": f.price,
                    "client_order_id": f.client_order_id,
                }
                for f in self.fills
            ],
        }

