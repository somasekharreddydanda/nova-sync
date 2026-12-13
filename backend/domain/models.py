"""Core domain schemas for Nova Sync planning, semantic mapping, reconciliation, recovery & audit."""

from datetime import UTC, datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class CallerRole(str, Enum):
    VIEWER = "viewer"
    OPS_OPERATOR = "ops_operator"
    FINANCE_APPROVER = "finance_approver"
    ADMIN = "admin"


class AgentStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    VERIFIED = "verified"
    SYNCHRONISED = "synchronised"
    REQUIRES_APPROVAL = "requires_approval"
    WAITING = "waiting"
    HEALED = "healed"
    ROLLED_BACK = "rolled_back"
    BLOCKED = "blocked"
    FAILED = "failed"


class FieldMapping(BaseModel):
    canonical_field: str
    app_name: str
    app_field: str
    confidence: float = Field(ge=0.0, le=1.0)
    strategy: str


class StateDiffItem(BaseModel):
    canonical_field: str
    desired_value: Any
    app_values: dict[str, Any]
    drifted_apps: list[str]
    has_conflict: bool = False


class ReconciliationReport(BaseModel):
    entity_id: str
    connected_apps: int = 3
    changes_found: int = 0
    conflicts_found: int = 0
    diffs: list[StateDiffItem] = Field(default_factory=list)
    is_consistent: bool = False


class PlanStep(BaseModel):
    step_id: str
    agent_name: str  # crm_agent | billing_agent | support_agent | verifier_agent
    app_name: str
    action: str
    target_fields: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    idempotency_key: str
    status: AgentStatus = AgentStatus.PENDING
    detail: str = ""
    attempts: int = 0
    healed_selector: bool = False


class SyncRequest(BaseModel):
    instruction: str = Field(min_length=5, max_length=2000)
    entity_id: str = Field(default="C-102")
    source_app: str = Field(default="crm")
    caller_id: str = Field(default="ops-user-01")
    caller_role: CallerRole = Field(default=CallerRole.OPS_OPERATOR)
    desired_overrides: dict[str, Any] = Field(default_factory=dict)
    ui_version: str = Field(default="v1")  # v1 | v2 (triggers Support DOM drift & self-healing)
    simulate_transient_failure: bool = False
    simulate_fatal_failure: bool = False
    thread_id: str | None = None


class ApprovalDecision(BaseModel):
    approved: bool
    approver_id: str = Field(min_length=2)
    approver_role: CallerRole = Field(default=CallerRole.FINANCE_APPROVER)
    comment: str = ""


class TraceSpan(BaseModel):
    span_id: str
    step_name: str
    model_tier: str = "deterministic"
    duration_ms: float = 0.0
    cost_usd: float = 0.0
    status: str = "ok"
    detail: str = ""


class AuditEntry(BaseModel):
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    actor_id: str
    actor_role: str
    action: str
    app_name: str
    entity_id: str
    outcome: str
    details: dict[str, Any] = Field(default_factory=dict)


class SyncResponse(BaseModel):
    thread_id: str
    entity_id: str
    status: str  # completed | awaiting_approval | rolled_back | blocked | rejected
    instruction: str
    masked_instruction: str
    connected_apps: int = 3
    changes_found: int = 0
    conflicts_found: int = 0
    execution_plan: list[PlanStep] = Field(default_factory=list)
    initial_reconciliation: ReconciliationReport | None = None
    final_reconciliation: ReconciliationReport | None = None
    field_mappings: list[FieldMapping] = Field(default_factory=list)
    policy_citations: list[dict[str, Any]] = Field(default_factory=list)
    pending_approval: PlanStep | None = None
    recovery_events: list[str] = Field(default_factory=list)
    total_cost_usd: float = 0.0
    total_latency_ms: float = 0.0
    spans: list[TraceSpan] = Field(default_factory=list)
    audit_history: list[AuditEntry] = Field(default_factory=list)
