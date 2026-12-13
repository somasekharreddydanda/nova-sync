"""FastAPI backend API, Sandbox App mounts, Prometheus metrics & live Dashboard server."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from configs.settings import PROJECT_ROOT, Settings, get_settings
from backend.domain.models import ApprovalDecision, SyncRequest, SyncResponse
from backend.orchestration.graph import NovaSyncOrchestrator
from sandbox_apps.apps import build_sandbox_router


FRONTEND_INDEX = PROJECT_ROOT / "frontend" / "index.html"


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or get_settings()
    orchestrator = NovaSyncOrchestrator(settings=active_settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.orchestrator = orchestrator
        yield

    application = FastAPI(
        title="NOVA SYNC — Intelligent Cross-Application Automation Platform",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.orchestrator = orchestrator
    application.include_router(build_sandbox_router(orchestrator.suite))

    @application.get("/", response_class=HTMLResponse)
    async def dashboard() -> HTMLResponse:
        if FRONTEND_INDEX.exists():
            return HTMLResponse(FRONTEND_INDEX.read_text(encoding="utf-8"))
        return HTMLResponse("<h1>NOVA SYNC API</h1><p>Visit /docs for OpenAPI Swagger.</p>")

    @application.get("/health")
    async def health() -> dict[str, Any]:
        orch: NovaSyncOrchestrator = application.state.orchestrator
        return {
            "status": "healthy",
            "connected_apps": 3,
            "policy_chunks": len(orch.rag.chunks),
            "entities": orch.suite.list_entities(),
        }

    @application.get("/metrics")
    async def metrics() -> Response:
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @application.post("/api/v1/sync", response_model=SyncResponse)
    async def run_sync_workflow(request: SyncRequest) -> SyncResponse:
        orch: NovaSyncOrchestrator = application.state.orchestrator
        return await orch.run_sync(request)

    @application.post("/api/v1/workflows/{thread_id}/approve", response_model=SyncResponse)
    async def approve_workflow(thread_id: str, decision: ApprovalDecision) -> SyncResponse:
        orch: NovaSyncOrchestrator = application.state.orchestrator
        try:
            return await orch.resume_approval(thread_id=thread_id, decision=decision)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.get("/api/v1/reconcile/{entity_id}")
    async def preview_reconciliation(entity_id: str) -> dict[str, Any]:
        orch: NovaSyncOrchestrator = application.state.orchestrator
        try:
            return orch.reconciler.reconcile(entity_id=entity_id).model_dump()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.get("/api/v1/schemas/discover")
    async def discover_schemas() -> dict[str, Any]:
        orch: NovaSyncOrchestrator = application.state.orchestrator
        maps = orch.reconciler.discover_all_mappings()
        return {app: [m.model_dump() for m in lst] for app, lst in maps.items()}

    @application.get("/api/v1/audit")
    async def get_audit_history(limit: int = 25) -> dict[str, Any]:
        orch: NovaSyncOrchestrator = application.state.orchestrator
        return {"audit_history": [a.model_dump() for a in orch.security.list_audit_events(limit=limit)]}

    return application


app = create_app()
