"""End-to-end tests for HITL billing sync, v2 UI self-healing, transient 503 recovery, Saga rollback & FastAPI."""

from pathlib import Path
from fastapi.testclient import TestClient
from configs.settings import PROJECT_ROOT, Settings
from backend.api.app import create_app


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        artifacts_dir=tmp_path,
        knowledge_dir=PROJECT_ROOT / "data" / "knowledge",
        db_path=tmp_path / "nova.db",
        checkpoint_db_path=tmp_path / "ckpt.db",
        sandbox_db_path=tmp_path / "sandbox.db",
    )


def test_e2e_c102_hitl_self_healing_and_retry_recovery(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path))
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/health").json()["connected_apps"] == 3

        # Sync C-102 with v2 drifted Support DOM + transient 503 retry recovery
        paused = client.post(
            "/api/v1/sync",
            json={
                "instruction": "Synchronise customer C-102 across CRM, billing and support.",
                "entity_id": "C-102",
                "ui_version": "v2",
                "simulate_transient_failure": True,
            },
        )
        assert paused.status_code == 200
        p = paused.json()
        assert p["status"] == "awaiting_approval"
        assert p["changes_found"] == 5
        assert p["conflicts_found"] >= 1
        assert any("self_healing" in e for e in p["recovery_events"])

        # Approve sensitive billing address & tier update
        done = client.post(
            f"/api/v1/workflows/{p['thread_id']}/approve",
            json={"approved": True, "approver_id": "fin-01", "approver_role": "finance_approver"},
        )
        assert done.status_code == 200
        d = done.json()
        assert d["status"] == "completed"
        assert d["final_reconciliation"]["is_consistent"] is True
        assert any("retry_recovery" in e for e in d["recovery_events"])
        assert client.get("/metrics").status_code == 200


def test_e2e_saga_rollback_restores_consistency(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path))
    with TestClient(app) as client:
        before = client.get("/sandbox/snapshot/C-102").json()
        rb = client.post(
            "/api/v1/sync",
            json={
                "instruction": "Update C-102 city across CRM and Support",
                "entity_id": "C-102",
                "desired_overrides": {"city": "Hyderabad"},
                "simulate_fatal_failure": True,
            },
        )
        assert rb.status_code == 200
        body = rb.json()
        assert body["status"] == "rolled_back"
        assert any("saga_rollback" in e for e in body["recovery_events"])
        after = client.get("/sandbox/snapshot/C-102").json()
        assert after["crm"] == before["crm"]
        assert after["support"] == before["support"]
