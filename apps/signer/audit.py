from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import uuid
from typing import Any


@dataclass(slots=True)
class AuditLogger:
    path: Path
    _lock: threading.Lock = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def log(self, event: dict[str, Any]) -> str:
        audit_id = str(uuid.uuid4())
        line = {
            "audit_id": audit_id,
            "ts": datetime.now(tz=timezone.utc).isoformat(),
            **event,
        }
        payload = json.dumps(line, ensure_ascii=True, sort_keys=True)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(payload + "\n")
        return audit_id
