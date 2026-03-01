from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import logging
import re
from typing import Any, DefaultDict


def _utc_iso() -> str:
    return datetime.now(tz=timezone.utc).isoformat()


class LoggerStub:
    def __init__(self, name: str, level: str = "INFO", json_logging: bool = True) -> None:
        logging.basicConfig(
            level=getattr(logging, level.upper(), logging.INFO),
            format="%(message)s",
        )
        self._logger = logging.getLogger(name)
        self._name = name
        self._json_logging = json_logging

    def info(self, message: str, **fields: object) -> None:
        self._emit(logging.INFO, message, fields)

    def warning(self, message: str, **fields: object) -> None:
        self._emit(logging.WARNING, message, fields)

    def error(self, message: str, **fields: object) -> None:
        self._emit(logging.ERROR, message, fields)

    def _emit(self, level: int, message: str, fields: dict[str, object]) -> None:
        if not self._json_logging:
            self._logger.log(level, self._format_plain(message, fields))
            return
        payload = {
            "ts": _utc_iso(),
            "level": logging.getLevelName(level).lower(),
            "logger": self._name,
            "message": message,
            **fields,
        }
        self._logger.log(level, json.dumps(payload, ensure_ascii=True, default=str))

    @staticmethod
    def _format_plain(message: str, fields: dict[str, object]) -> str:
        if not fields:
            return message
        return f"{message} | {json.dumps(fields, ensure_ascii=True, default=str)}"


class MetricsStub:
    def __init__(self) -> None:
        self._counters: DefaultDict[str, float] = defaultdict(float)

    def inc(self, name: str, value: float = 1.0, **labels: object) -> None:
        key = self._metric_key(name=name, labels=labels)
        self._counters[key] += value

    def observe(self, name: str, value: float, **labels: object) -> None:
        key = self._metric_key(name=f"{name}.last", labels=labels)
        self._counters[key] = value

    def snapshot(self) -> dict[str, float]:
        return dict(self._counters)

    @staticmethod
    def _metric_key(name: str, labels: dict[str, object]) -> str:
        if not labels:
            return name
        label_str = ",".join(f"{k}={labels[k]}" for k in sorted(labels))
        return f"{name}{{{label_str}}}"


class PrometheusMetrics(MetricsStub):
    def __init__(self, *, port: int | None = None) -> None:
        super().__init__()
        try:
            from prometheus_client import Counter, Gauge, Histogram, start_http_server  # type: ignore
        except ImportError as exc:
            raise RuntimeError("prometheus-client is required for PrometheusMetrics") from exc
        self._Counter = Counter
        self._Gauge = Gauge
        self._Histogram = Histogram
        self._metric_objs: dict[tuple[str, str, tuple[str, ...]], Any] = {}
        if port is not None:
            start_http_server(port)

    def inc(self, name: str, value: float = 1.0, **labels: object) -> None:
        super().inc(name, value, **labels)
        label_keys = tuple(sorted(labels))
        metric = self._get_metric(kind="counter", name=name, label_keys=label_keys)
        if label_keys:
            metric.labels(**_stringify_labels(labels)).inc(value)
        else:
            metric.inc(value)

    def observe(self, name: str, value: float, **labels: object) -> None:
        super().observe(name, value, **labels)
        label_keys = tuple(sorted(labels))
        kind = "histogram" if name in {"api_latency"} else "gauge"
        metric = self._get_metric(kind=kind, name=name, label_keys=label_keys)
        if kind == "histogram":
            if label_keys:
                metric.labels(**_stringify_labels(labels)).observe(value)
            else:
                metric.observe(value)
        else:
            if label_keys:
                metric.labels(**_stringify_labels(labels)).set(value)
            else:
                metric.set(value)

    def _get_metric(self, *, kind: str, name: str, label_keys: tuple[str, ...]) -> Any:
        metric_name = _sanitize_metric_name(name)
        key = (kind, metric_name, label_keys)
        if key in self._metric_objs:
            return self._metric_objs[key]
        if kind == "counter":
            metric = self._Counter(metric_name, f"{metric_name} counter", labelnames=label_keys)
        elif kind == "histogram":
            metric = self._Histogram(metric_name, f"{metric_name} histogram", labelnames=label_keys)
        else:
            metric = self._Gauge(metric_name, f"{metric_name} gauge", labelnames=label_keys)
        self._metric_objs[key] = metric
        return metric


def _sanitize_metric_name(name: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_]", "_", name)
    if not base:
        base = "metric"
    if not re.match(r"[a-zA-Z_]", base):
        base = f"m_{base}"
    return base


def _stringify_labels(labels: dict[str, object]) -> dict[str, str]:
    return {k: str(v) for k, v in labels.items()}
