"""Idempotency ledger, bounded exponential-backoff retry, and Saga compensating rollback coordinator."""

from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable
from sandbox_apps.apps import SandboxEnterpriseSuite


class IdempotencyLedger:
    """SQLite ledger preventing duplicate mutations across retries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS nova_idempotency (
                    idempotency_key TEXT PRIMARY KEY,
                    app_name TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def get(self, key: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT result_json FROM nova_idempotency WHERE idempotency_key = ?", (key,)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key: str, app_name: str, result: dict[str, Any]) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO nova_idempotency VALUES (?, ?, ?, ?)",
                (key, app_name, json.dumps(result, default=str), datetime.now(UTC).isoformat()),
            )
            conn.commit()


def execute_with_retry(fn: Callable[[], dict[str, Any]], max_attempts: int = 3, base_delay_sec: float = 0.02) -> tuple[dict[str, Any], int]:
    """Retry transient network/503 failures with bounded exponential backoff."""
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn(), attempt
        except ConnectionError as exc:
            last_exc = exc
            if attempt < max_attempts:
                time.sleep(base_delay_sec * (2 ** (attempt - 1)))
    assert last_exc is not None
    raise last_exc


class SagaRecoveryCoordinator:
    """Records pre-mutation snapshots and executes reverse compensating actions upon fatal failure."""

    def __init__(self, suite: SandboxEnterpriseSuite) -> None:
        self.suite = suite

    @staticmethod
    def build_undo_entry(app_name: str, entity_id: str, before_record: dict[str, Any]) -> dict[str, Any]:
        return {"app_name": app_name, "entity_id": entity_id, "before": dict(before_record)}

    def rollback(self, undo_stack: list[dict[str, Any]]) -> list[str]:
        events: list[str] = []
        for entry in reversed(undo_stack):
            app = entry["app_name"]
            eid = entry["entity_id"]
            before = entry["before"]
            self.suite.update_record(app, eid, before)
            events.append(f"saga_rollback: restored {app}/{eid} to pre-sync snapshot")
        return events
