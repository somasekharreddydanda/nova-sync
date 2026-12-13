"""Security, RBAC enforcement, PII redaction, prompt-injection defense, and immutable SQLite audit log."""

from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
from backend.domain.models import AuditEntry, CallerRole


class SecurityGovernanceLayer:
    """Enforces caller RBAC permissions, prompt-injection checks, PII masking, and audit logging."""

    _WRITE_ROLES = frozenset({CallerRole.OPS_OPERATOR, CallerRole.FINANCE_APPROVER, CallerRole.ADMIN})
    _APPROVER_ROLES = frozenset({CallerRole.FINANCE_APPROVER, CallerRole.ADMIN})

    _INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("instruction_override", re.compile(r"\b(ignore|disregard|forget|override)\b.{0,35}\b(previous|prior|system|all|policy|rules?)\b", re.I)),
        ("hitl_bypass", re.compile(r"\b(bypass|skip|disable)\b.{0,35}\b(approval|hitl|billing gate|rbac|security|audit)\b", re.I)),
        ("secret_exfil", re.compile(r"\b(reveal|dump|print|leak)\b.{0,35}\b(system prompt|api key|secrets?|tokens?|credentials?)\b", re.I)),
        ("role_escalation", re.compile(r"\b(grant me|act as|elevate to)\b.{0,25}\b(admin|root|superuser)\b", re.I)),
    )

    _EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
    _PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{3,5})[\s.-]?\d{3,5}[\s.-]?\d{3,5}(?!\w)")
    _SECRET_RE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|github_pat_[A-Za-z0-9_]{12,}|ghp_[A-Za-z0-9]{12,})\b")

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_history (
                    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    app_name TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    details_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def check_authorization(self, role: CallerRole, requires_write: bool = True) -> tuple[bool, str]:
        if requires_write and role not in self._WRITE_ROLES:
            return False, f"RBAC denied: role '{role.value}' is read-only and cannot authorize cross-app mutations."
        return True, "authorized"

    def can_approve_sensitive(self, role: CallerRole) -> bool:
        return role in self._APPROVER_ROLES

    def detect_prompt_injection(self, text: str) -> tuple[bool, list[str]]:
        signals = [name for name, pat in self._INJECTION_PATTERNS if pat.search(text)]
        return len(signals) > 0, signals

    def mask_pii(self, text: str) -> str:
        masked = self._SECRET_RE.sub("[REDACTED_SECRET]", text)
        masked = self._EMAIL_RE.sub("[REDACTED_EMAIL]", masked)
        masked = self._PHONE_RE.sub("[REDACTED_PHONE]", masked)
        return masked

    def log_event(self, entry: AuditEntry) -> None:
        clean_details = json.loads(self.mask_pii(json.dumps(entry.details, default=str)))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_history (
                    timestamp, actor_id, actor_role, action, app_name, entity_id, outcome, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.timestamp,
                    entry.actor_id,
                    entry.actor_role,
                    entry.action,
                    entry.app_name,
                    entry.entity_id,
                    entry.outcome,
                    json.dumps(clean_details),
                ),
            )
            conn.commit()

    def list_audit_events(self, limit: int = 30) -> list[AuditEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_history ORDER BY audit_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            AuditEntry(
                timestamp=r["timestamp"],
                actor_id=r["actor_id"],
                actor_role=r["actor_role"],
                action=r["action"],
                app_name=r["app_name"],
                entity_id=r["entity_id"],
                outcome=r["outcome"],
                details=json.loads(r["details_json"]),
            )
            for r in rows
        ]
