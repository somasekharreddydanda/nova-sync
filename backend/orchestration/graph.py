"""Stateful LangGraph multi-agent orchestrator coordinating Planner, API, Browser, Billing HITL & Verifier."""

import time
from typing import Any, TypedDict
from uuid import uuid4
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from prometheus_client import Counter, Histogram
from configs.settings import Settings, get_settings
from backend.connectors.schema_mapper import SemanticSchemaMapper
from backend.domain.models import (
    AgentStatus,
    ApprovalDecision,
    AuditEntry,
    CallerRole,
    FieldMapping,
    PlanStep,
    ReconciliationReport,
    SyncRequest,
    SyncResponse,
    TraceSpan,
)
from backend.knowledge.rag import PolicyHybridRAG
from backend.reconciliation.reconciler import StateReconciliationEngine
from backend.recovery.resilience import IdempotencyLedger, SagaRecoveryCoordinator, execute_with_retry
from backend.recovery.self_healing import SelfHealingBrowserAgent
from backend.routing.model_router import MultiModelRouter
from backend.security.guardrails import SecurityGovernanceLayer
from sandbox_apps.apps import SandboxEnterpriseSuite


NOVA_WORKFLOWS_TOTAL = Counter(
    "nova_sync_workflows_total",
    "Total cross-application sync workflows executed",
    ["status", "caller_role"],
)
NOVA_LATENCY_SECONDS = Histogram(
    "nova_sync_latency_seconds",
    "End-to-end Nova Sync workflow latency",
)


class NovaState(TypedDict, total=False):
    thread_id: str
    request: dict[str, Any]
    masked_instruction: str
    status: str
    initial_reconciliation: dict[str, Any] | None
    final_reconciliation: dict[str, Any] | None
    field_mappings: list[dict[str, Any]]
    policy_citations: list[dict[str, Any]]
    execution_plan: list[dict[str, Any]]
    pending_approval: dict[str, Any] | None
    undo_stack: list[dict[str, Any]]
    recovery_events: list[str]
    spans: list[dict[str, Any]]
    total_cost_usd: float


class NovaSyncOrchestrator:
    """Coordinates semantic schema discovery, RAG policy planning, multi-agent sync, HITL, healing & Saga recovery."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.suite = SandboxEnterpriseSuite(db_path=self.settings.sandbox_db_path)
        self.mapper = SemanticSchemaMapper()
        self.rag = PolicyHybridRAG(knowledge_dir=self.settings.knowledge_dir)
        self.security = SecurityGovernanceLayer(db_path=self.settings.db_path)
        self.reconciler = StateReconciliationEngine(suite=self.suite, mapper=self.mapper)
        self.idempotency = IdempotencyLedger(db_path=self.settings.db_path)
        self.saga = SagaRecoveryCoordinator(suite=self.suite)
        self.browser_agent = SelfHealingBrowserAgent(suite=self.suite, mapper=self.mapper)
        self.model_router = MultiModelRouter()

    def _build_graph(self, checkpointer: AsyncSqliteSaver):
        builder = StateGraph(NovaState)
        builder.add_node("guard_and_plan", self._node_guard_and_plan)
        builder.add_node("execute_crm_and_support", self._node_execute_crm_and_support)
        builder.add_node("billing_hitl_gate", self._node_billing_hitl_gate)
        builder.add_node("verify_and_finalize", self._node_verify_and_finalize)

        builder.add_edge(START, "guard_and_plan")
        builder.add_conditional_edges(
            "guard_and_plan",
            lambda s: "blocked" if s.get("status") == "blocked" else "execute",
            {"blocked": END, "execute": "execute_crm_and_support"},
        )
        builder.add_conditional_edges(
            "execute_crm_and_support",
            lambda s: (
                "rolled_back"
                if s.get("status") == "rolled_back"
                else ("hitl" if s.get("pending_approval") is not None else "verify")
            ),
            {
                "rolled_back": END,
                "hitl": "billing_hitl_gate",
                "verify": "verify_and_finalize",
            },
        )
        builder.add_edge("billing_hitl_gate", "verify_and_finalize")
        builder.add_edge("verify_and_finalize", END)
        return builder.compile(checkpointer=checkpointer)

    async def _node_guard_and_plan(self, state: NovaState) -> dict[str, Any]:
        t0 = time.perf_counter()
        req = SyncRequest.model_validate(state["request"])
        masked_instr = self.security.mask_pii(req.instruction)
        spans = list(state.get("spans", []))

        is_inj, signals = self.security.detect_prompt_injection(req.instruction)
        if is_inj:
            self.security.log_event(
                AuditEntry(
                    actor_id=req.caller_id,
                    actor_role=req.caller_role.value,
                    action="prompt_injection_blocked",
                    app_name="nova_sync",
                    entity_id=req.entity_id,
                    outcome="blocked",
                    details={"signals": signals},
                )
            )
            spans.append(
                TraceSpan(
                    span_id=f"sp-{uuid4().hex[:6]}",
                    step_name="security_guardrail",
                    status="blocked",
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    detail=f"Blocked prompt injection: {signals}",
                ).model_dump(mode="json")
            )
            return {"masked_instruction": masked_instr, "status": "blocked", "spans": spans}

        auth_ok, auth_msg = self.security.check_authorization(req.caller_role, requires_write=True)
        if not auth_ok:
            self.security.log_event(
                AuditEntry(
                    actor_id=req.caller_id,
                    actor_role=req.caller_role.value,
                    action="unauthorized_write_blocked",
                    app_name="nova_sync",
                    entity_id=req.entity_id,
                    outcome="blocked",
                    details={"reason": auth_msg},
                )
            )
            spans.append(
                TraceSpan(
                    span_id=f"sp-{uuid4().hex[:6]}",
                    step_name="rbac_guardrail",
                    status="blocked",
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    detail=auth_msg,
                ).model_dump(mode="json")
            )
            return {"masked_instruction": masked_instr, "status": "blocked", "spans": spans}

        citations = self.rag.retrieve(
            f"{masked_instr} billing address approval self-healing recovery", top_k=3
        )
        all_maps = self.reconciler.discover_all_mappings()
        flat_maps = [m.model_dump(mode="json") for mlist in all_maps.values() for m in mlist]
        rec = self.reconciler.reconcile(
            entity_id=req.entity_id,
            source_app=req.source_app,
            desired_overrides=req.desired_overrides,
        )

        # Build target canonical updates per drifted app
        app_targets: dict[str, dict[str, Any]] = {"crm": {}, "billing": {}, "support": {}}
        for diff in rec.diffs:
            for app in diff.drifted_apps:
                app_targets[app][diff.canonical_field] = diff.desired_value

        billing_sensitive = any(
            k in {"street_address", "city", "postal_code", "country", "subscription_tier"}
            for k in app_targets["billing"]
        )
        thread_id = state["thread_id"]
        plan = [
            PlanStep(
                step_id="step-crm",
                agent_name="crm_agent",
                app_name="crm",
                action="verify_or_update_crm",
                target_fields=app_targets["crm"],
                requires_approval=False,
                idempotency_key=f"{thread_id}:crm:{req.entity_id}",
                status=AgentStatus.PENDING,
            ),
            PlanStep(
                step_id="step-support",
                agent_name="support_agent",
                app_name="support",
                action="sync_support_browser_form",
                target_fields=app_targets["support"],
                requires_approval=False,
                idempotency_key=f"{thread_id}:support:{req.entity_id}",
                status=AgentStatus.PENDING,
            ),
            PlanStep(
                step_id="step-billing",
                agent_name="billing_agent",
                app_name="billing",
                action="update_billing_ledger",
                target_fields=app_targets["billing"],
                requires_approval=bool(app_targets["billing"]) and billing_sensitive,
                idempotency_key=f"{thread_id}:billing:{req.entity_id}",
                status=AgentStatus.PENDING,
            ),
            PlanStep(
                step_id="step-verify",
                agent_name="verifier_agent",
                app_name="all",
                action="verify_cross_app_state",
                target_fields={},
                requires_approval=False,
                idempotency_key=f"{thread_id}:verify:{req.entity_id}",
                status=AgentStatus.PENDING,
            ),
        ]

        model_name, cost = self.model_router.select_tier(rec.conflicts_found, rec.changes_found)
        spans.append(
            TraceSpan(
                span_id=f"sp-{uuid4().hex[:6]}",
                step_name="planner_and_reconcile",
                model_tier=model_name,
                cost_usd=cost,
                duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                detail=f"changes_found={rec.changes_found}, conflicts={rec.conflicts_found}",
            ).model_dump(mode="json")
        )
        return {
            "masked_instruction": masked_instr,
            "status": "planned",
            "initial_reconciliation": rec.model_dump(mode="json"),
            "field_mappings": flat_maps,
            "policy_citations": citations,
            "execution_plan": [p.model_dump(mode="json") for p in plan],
            "spans": spans,
            "total_cost_usd": cost,
            "undo_stack": [],
            "recovery_events": [],
        }

    async def _node_execute_crm_and_support(self, state: NovaState) -> dict[str, Any]:
        req = SyncRequest.model_validate(state["request"])
        plan = [PlanStep.model_validate(p) for p in state["execution_plan"]]
        all_maps = self.reconciler.discover_all_mappings()
        undo_stack = list(state.get("undo_stack", []))
        recovery_events = list(state.get("recovery_events", []))
        spans = list(state.get("spans", []))
        total_cost = float(state.get("total_cost_usd", 0.0))

        # 1. Execute CRM Agent
        t_crm = time.perf_counter()
        crm_step = plan[0]
        if crm_step.target_fields:
            before_crm = self.suite.read_record("crm", req.entity_id)
            assert before_crm is not None
            native_crm = self.mapper.to_app_updates(crm_step.target_fields, all_maps["crm"])
            cached = self.idempotency.get(crm_step.idempotency_key)
            if cached is None:
                res, attempts = execute_with_retry(
                    lambda: self.suite.update_record(
                        "crm",
                        req.entity_id,
                        native_crm,
                        simulate_transient_key=(
                            crm_step.idempotency_key if req.simulate_transient_failure else None
                        ),
                    )
                )
                self.idempotency.put(crm_step.idempotency_key, "crm", res)
                undo_stack.append(self.saga.build_undo_entry("crm", req.entity_id, before_crm))
                if attempts > 1:
                    recovery_events.append(f"retry_recovery: crm succeeded on attempt {attempts} after transient 503")
                crm_step.attempts = attempts
            crm_step.status = AgentStatus.SYNCHRONISED
            crm_step.detail = f"Updated CRM fields: {list(native_crm.keys())}"
        else:
            crm_step.status = AgentStatus.VERIFIED
            crm_step.detail = "Customer record verified"
            crm_step.attempts = 1

        self.security.log_event(
            AuditEntry(
                actor_id=req.caller_id,
                actor_role=req.caller_role.value,
                action="crm_agent_sync",
                app_name="crm",
                entity_id=req.entity_id,
                outcome=crm_step.status.value,
                details={"detail": crm_step.detail},
            )
        )
        spans.append(
            TraceSpan(
                span_id=f"sp-{uuid4().hex[:6]}",
                step_name="crm_agent",
                duration_ms=round((time.perf_counter() - t_crm) * 1000, 2),
                detail=crm_step.detail,
            ).model_dump(mode="json")
        )

        # 2. Execute Support Agent (Browser HTML Form + Self-Healing + Saga Rollback on fatal error)
        t_sup = time.perf_counter()
        sup_step = plan[1]
        if sup_step.target_fields or req.simulate_fatal_failure:
            before_sup = self.suite.read_record("support", req.entity_id)
            assert before_sup is not None
            try:
                updated_sup, healed, detail = self.browser_agent.sync_via_html_form(
                    entity_id=req.entity_id,
                    canonical_updates=sup_step.target_fields or {"email": before_sup["support_email"]},
                    ui_version=req.ui_version,
                    simulate_fatal=req.simulate_fatal_failure,
                )
                undo_stack.append(self.saga.build_undo_entry("support", req.entity_id, before_sup))
                sup_step.healed_selector = healed
                sup_step.status = AgentStatus.HEALED if healed else AgentStatus.SYNCHRONISED
                sup_step.detail = (
                    detail if healed else f"Contact details synchronised ({list(sup_step.target_fields.keys())})"
                )
                sup_step.attempts = 1
                if healed:
                    recovery_events.append(f"self_healing: {detail}")
                    _, heal_cost = self.model_router.select_tier(0, 1, ui_healed=True)
                    total_cost += heal_cost
            except Exception as exc:
                # Execute compensating Saga rollbacks across all previously mutated apps
                rb_events = self.saga.rollback(undo_stack)
                recovery_events.extend(rb_events)
                sup_step.status = AgentStatus.ROLLED_BACK
                sup_step.detail = f"Fatal fault ({exc}); executed Saga rollback."
                if crm_step.target_fields:
                    crm_step.status = AgentStatus.ROLLED_BACK
                self.security.log_event(
                    AuditEntry(
                        actor_id=req.caller_id,
                        actor_role=req.caller_role.value,
                        action="saga_compensating_rollback",
                        app_name="support",
                        entity_id=req.entity_id,
                        outcome="rolled_back",
                        details={"error": str(exc), "rollback_events": rb_events},
                    )
                )
                spans.append(
                    TraceSpan(
                        span_id=f"sp-{uuid4().hex[:6]}",
                        step_name="saga_rollback",
                        status="rolled_back",
                        duration_ms=round((time.perf_counter() - t_sup) * 1000, 2),
                        detail=str(exc),
                    ).model_dump(mode="json")
                )
                return {
                    "status": "rolled_back",
                    "execution_plan": [p.model_dump(mode="json") for p in plan],
                    "undo_stack": [],
                    "recovery_events": recovery_events,
                    "spans": spans,
                    "total_cost_usd": round(total_cost, 4),
                }
        else:
            sup_step.status = AgentStatus.VERIFIED
            sup_step.detail = "Support contact details verified"

        self.security.log_event(
            AuditEntry(
                actor_id=req.caller_id,
                actor_role=req.caller_role.value,
                action="support_browser_sync",
                app_name="support",
                entity_id=req.entity_id,
                outcome=sup_step.status.value,
                details={"detail": sup_step.detail, "healed": sup_step.healed_selector},
            )
        )
        spans.append(
            TraceSpan(
                span_id=f"sp-{uuid4().hex[:6]}",
                step_name="support_agent",
                duration_ms=round((time.perf_counter() - t_sup) * 1000, 2),
                detail=sup_step.detail,
            ).model_dump(mode="json")
        )

        # 3. Check Billing Agent HITL Gate
        bil_step = plan[2]
        ver_step = plan[3]
        pending_approval: dict[str, Any] | None = None

        if bil_step.target_fields and bil_step.requires_approval:
            bil_step.status = AgentStatus.REQUIRES_APPROVAL
            bil_step.detail = "Address/tier update requires approval"
            ver_step.status = AgentStatus.WAITING
            ver_step.detail = "Waiting for billing update"
            pending_approval = bil_step.model_dump(mode="json")
        elif bil_step.target_fields:
            native_bil = self.mapper.to_app_updates(bil_step.target_fields, all_maps["billing"])
            res, attempts = execute_with_retry(
                lambda: self.suite.update_record(
                    "billing",
                    req.entity_id,
                    native_bil,
                    simulate_transient_key=(
                        bil_step.idempotency_key if req.simulate_transient_failure else None
                    ),
                )
            )
            self.idempotency.put(bil_step.idempotency_key, "billing", res)
            bil_step.status = AgentStatus.SYNCHRONISED
            bil_step.attempts = attempts
            bil_step.detail = f"Billing updated: {list(native_bil.keys())}"
        else:
            bil_step.status = AgentStatus.VERIFIED
            bil_step.detail = "Billing record already consistent"

        return {
            "status": "awaiting_approval" if pending_approval else "executing",
            "execution_plan": [p.model_dump(mode="json") for p in plan],
            "pending_approval": pending_approval,
            "undo_stack": undo_stack,
            "recovery_events": recovery_events,
            "spans": spans,
            "total_cost_usd": round(total_cost, 4),
        }

    async def _node_billing_hitl_gate(self, state: NovaState) -> dict[str, Any]:
        req = SyncRequest.model_validate(state["request"])
        plan = [PlanStep.model_validate(p) for p in state["execution_plan"]]
        bil_step = plan[2]
        recovery_events = list(state.get("recovery_events", []))
        spans = list(state.get("spans", []))

        raw_decision = interrupt({"entity_id": req.entity_id, "pending_approval": state["pending_approval"]})
        decision = ApprovalDecision.model_validate(raw_decision)
        t0 = time.perf_counter()

        if not decision.approved or not self.security.can_approve_sensitive(decision.approver_role):
            bil_step.status = AgentStatus.BLOCKED if not self.security.can_approve_sensitive(decision.approver_role) else AgentStatus.FAILED
            bil_step.detail = (
                f"Approval denied or unauthorized role '{decision.approver_role.value}'."
            )
            self.security.log_event(
                AuditEntry(
                    actor_id=decision.approver_id,
                    actor_role=decision.approver_role.value,
                    action="billing_hitl_rejected",
                    app_name="billing",
                    entity_id=req.entity_id,
                    outcome="rejected",
                    details={"comment": decision.comment},
                )
            )
            return {
                "status": "rejected",
                "execution_plan": [p.model_dump(mode="json") for p in plan],
                "pending_approval": None,
                "spans": spans,
            }

        all_maps = self.reconciler.discover_all_mappings()
        native_bil = self.mapper.to_app_updates(bil_step.target_fields, all_maps["billing"])
        before_bil = self.suite.read_record("billing", req.entity_id)
        assert before_bil is not None

        cached = self.idempotency.get(bil_step.idempotency_key)
        if cached is None:
            res, attempts = execute_with_retry(
                lambda: self.suite.update_record(
                    "billing",
                    req.entity_id,
                    native_bil,
                    simulate_transient_key=(
                        bil_step.idempotency_key if req.simulate_transient_failure else None
                    ),
                )
            )
            self.idempotency.put(bil_step.idempotency_key, "billing", res)
            if attempts > 1:
                recovery_events.append(f"retry_recovery: billing succeeded on attempt {attempts} after transient 503")
            bil_step.attempts = attempts

        bil_step.status = AgentStatus.SYNCHRONISED
        bil_step.detail = f"Approved by {decision.approver_id}; updated {list(native_bil.keys())}"
        self.security.log_event(
            AuditEntry(
                actor_id=decision.approver_id,
                actor_role=decision.approver_role.value,
                action="billing_hitl_approved",
                app_name="billing",
                entity_id=req.entity_id,
                outcome="synchronised",
                details={"updated_fields": list(native_bil.keys()), "comment": decision.comment},
            )
        )
        spans.append(
            TraceSpan(
                span_id=f"sp-{uuid4().hex[:6]}",
                step_name="billing_agent_post_hitl",
                duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                detail=bil_step.detail,
            ).model_dump(mode="json")
        )
        return {
            "status": "approved_executed",
            "execution_plan": [p.model_dump(mode="json") for p in plan],
            "pending_approval": None,
            "recovery_events": recovery_events,
            "spans": spans,
        }

    async def _node_verify_and_finalize(self, state: NovaState) -> dict[str, Any]:
        t0 = time.perf_counter()
        req = SyncRequest.model_validate(state["request"])
        plan = [PlanStep.model_validate(p) for p in state["execution_plan"]]
        ver_step = plan[3]
        spans = list(state.get("spans", []))

        final_rec = self.reconciler.reconcile(
            entity_id=req.entity_id,
            source_app=req.source_app,
            desired_overrides=req.desired_overrides,
        )
        if state.get("status") == "rejected":
            ver_step.status = AgentStatus.WAITING
            ver_step.detail = f"Residual drift ({final_rec.changes_found} changes) because billing approval was rejected."
            final_status = "rejected"
        elif final_rec.is_consistent:
            ver_step.status = AgentStatus.VERIFIED
            ver_step.detail = "All 3 connected applications verified consistent (0 residual diffs)."
            final_status = "completed"
        else:
            ver_step.status = AgentStatus.FAILED
            ver_step.detail = f"Verification detected {final_rec.changes_found} unresolved diffs."
            final_status = "completed_with_drift"

        self.security.log_event(
            AuditEntry(
                actor_id="verifier-agent",
                actor_role="system",
                action="cross_app_verification",
                app_name="all",
                entity_id=req.entity_id,
                outcome=ver_step.status.value,
                details={"is_consistent": final_rec.is_consistent, "residual_changes": final_rec.changes_found},
            )
        )
        spans.append(
            TraceSpan(
                span_id=f"sp-{uuid4().hex[:6]}",
                step_name="verifier_agent",
                duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                detail=ver_step.detail,
            ).model_dump(mode="json")
        )
        return {
            "status": final_status,
            "final_reconciliation": final_rec.model_dump(mode="json"),
            "execution_plan": [p.model_dump(mode="json") for p in plan],
            "spans": spans,
        }

    async def run_sync(self, request: SyncRequest) -> SyncResponse:
        t0 = time.perf_counter()
        thread_id = request.thread_id or f"sync-{uuid4().hex[:10]}"
        init_state: NovaState = {
            "thread_id": thread_id,
            "request": request.model_dump(mode="json"),
            "spans": [],
            "recovery_events": [],
            "total_cost_usd": 0.0,
        }
        config = {"configurable": {"thread_id": thread_id}}
        async with AsyncSqliteSaver.from_conn_string(str(self.settings.checkpoint_db_path)) as saver:
            graph = self._build_graph(saver)
            result = await graph.ainvoke(init_state, config=config)
            snap = await graph.aget_state(config)

        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return self._to_response(request, result, snap.next, latency_ms)

    async def resume_approval(self, thread_id: str, decision: ApprovalDecision) -> SyncResponse:
        t0 = time.perf_counter()
        config = {"configurable": {"thread_id": thread_id}}
        async with AsyncSqliteSaver.from_conn_string(str(self.settings.checkpoint_db_path)) as saver:
            graph = self._build_graph(saver)
            snap_before = await graph.aget_state(config)
            if not snap_before.values:
                raise KeyError(f"No paused Nova Sync workflow found for thread_id='{thread_id}'.")
            result = await graph.ainvoke(Command(resume=decision.model_dump(mode="json")), config=config)
            snap_after = await graph.aget_state(config)

        req = SyncRequest.model_validate(result["request"])
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return self._to_response(req, result, snap_after.next, latency_ms)

    def _to_response(
        self,
        request: SyncRequest,
        state: dict[str, Any],
        next_nodes: tuple[str, ...],
        latency_ms: float,
    ) -> SyncResponse:
        pending = (
            PlanStep.model_validate(state["pending_approval"]) if state.get("pending_approval") else None
        )
        status = "awaiting_approval" if (next_nodes and pending is not None) else state.get("status", "completed")
        init_rec = (
            ReconciliationReport.model_validate(state["initial_reconciliation"])
            if state.get("initial_reconciliation")
            else None
        )
        final_rec = (
            ReconciliationReport.model_validate(state["final_reconciliation"])
            if state.get("final_reconciliation")
            else None
        )
        NOVA_WORKFLOWS_TOTAL.labels(status=status, caller_role=request.caller_role.value).inc()
        NOVA_LATENCY_SECONDS.observe(latency_ms / 1000.0)

        return SyncResponse(
            thread_id=state["thread_id"],
            entity_id=request.entity_id,
            status=status,
            instruction=request.instruction,
            masked_instruction=state.get("masked_instruction", request.instruction),
            connected_apps=3,
            changes_found=init_rec.changes_found if init_rec else 0,
            conflicts_found=init_rec.conflicts_found if init_rec else 0,
            execution_plan=[PlanStep.model_validate(p) for p in state.get("execution_plan", [])],
            initial_reconciliation=init_rec,
            final_reconciliation=final_rec,
            field_mappings=[FieldMapping.model_validate(m) for m in state.get("field_mappings", [])],
            policy_citations=state.get("policy_citations", []),
            pending_approval=pending,
            recovery_events=state.get("recovery_events", []),
            total_cost_usd=float(state.get("total_cost_usd", 0.0)),
            total_latency_ms=latency_ms,
            spans=[TraceSpan.model_validate(s) for s in state.get("spans", [])],
            audit_history=self.security.list_audit_events(limit=15),
        )
