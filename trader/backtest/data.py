from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Protocol

from trader.models import MarketTick


@dataclass(slots=True, frozen=True)
class HistoricalTick:
    ts: datetime
    symbol: str
    price: float
    volume: float | None = None

    def to_market_tick(self) -> MarketTick:
        return MarketTick(symbol=self.symbol, price=self.price, ts=self.ts)


class HistoricalDataSource(Protocol):
    def iter_ticks(self) -> Iterable[HistoricalTick]:
        ...


class CsvHistoricalDataSource:
    REQUIRED_COLUMNS = {"ts", "symbol", "price"}

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def iter_ticks(self) -> Iterable[HistoricalTick]:
        with self._path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            missing = self.REQUIRED_COLUMNS - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"csv missing required columns: {sorted(missing)}")
            for row in reader:
                ts = _parse_ts(row["ts"])
                symbol = row["symbol"].strip()
                price = float(row["price"])
                volume_raw = row.get("volume")
                volume = float(volume_raw) if volume_raw not in (None, "") else None
                yield HistoricalTick(ts=ts, symbol=symbol, price=price, volume=volume)


class ParquetHistoricalDataSource:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def iter_ticks(self) -> Iterable[HistoricalTick]:
        try:
            import pandas as pd  # type: ignore
        except ImportError as exc:
            raise RuntimeError("pandas is required for parquet backtest data") from exc
        df = pd.read_parquet(self._path)
        for col in ("ts", "symbol", "price"):
            if col not in df.columns:
                raise ValueError(f"parquet missing required column: {col}")
        for _, row in df.iterrows():
            ts = _parse_ts(row["ts"])
            symbol = str(row["symbol"])
            price = float(row["price"])
            volume = float(row["volume"]) if "volume" in df.columns and row["volume"] is not None else None
            yield HistoricalTick(ts=ts, symbol=symbol, price=price, volume=volume)


def build_data_source(path: str | Path, data_format: str = "auto") -> HistoricalDataSource:
    file_path = Path(path)
    fmt = data_format.lower()
    if fmt == "auto":
        suffix = file_path.suffix.lower()
        if suffix == ".csv":
            fmt = "csv"
        elif suffix in {".parquet", ".pq"}:
            fmt = "parquet"
        else:
            raise ValueError(f"cannot infer data format from extension: {file_path.suffix}")
    if fmt == "csv":
        return CsvHistoricalDataSource(file_path)
    if fmt == "parquet":
        return ParquetHistoricalDataSource(file_path)
    raise ValueError(f"unsupported backtest data format: {data_format}")


def _parse_ts(raw: object) -> datetime:
    if isinstance(raw, datetime):
        return raw
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)

