from __future__ import annotations

import json
import time
from typing import Optional

from app.database import SessionLocal
from app.models.system import SystemLog, SystemState


class StateStore:
    """
    Lớp ghi/đọc system_state và ghi system_logs.
    Web sẽ đọc các bảng này.
    """

    def __init__(self):
        self.db = SessionLocal()

    def get_state(self, key: str) -> Optional[str]:
        row = self.db.get(SystemState, key)
        return row.value if row else None

    def set_state(self, key: str, value: str) -> None:
        now = int(time.time())
        row = self.db.get(SystemState, key)
        if row is None:
            row = SystemState(key=key, value=value, updated_at=now)
            self.db.add(row)
        else:
            row.value = value
            row.updated_at = now
        self.db.commit()

    def log(self, level: str, source: str, message: str, context: dict | None = None) -> None:
        now = int(time.time())
        row = SystemLog(
            time=now,
            level=level.upper(),
            source=source,
            message=message,
            context=json.dumps(context or {}, ensure_ascii=False),
        )
        self.db.add(row)
        self.db.commit()
