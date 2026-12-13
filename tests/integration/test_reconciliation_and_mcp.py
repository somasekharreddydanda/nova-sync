"""Integration tests for desired-state reconciliation and MCPServer 6-tool registration."""

from pathlib import Path
import pytest
from backend.mcp_servers.sync_mcp import create_nova_mcp_server
from backend.reconciliation.reconciler import StateReconciliationEngine
from sandbox_apps.apps import SandboxEnterpriseSuite


def test_c102_reconciliation_detects_five_changes_and_tier_conflict(tmp_path: Path) -> None:
    suite = SandboxEnterpriseSuite(db_path=tmp_path / "sandbox.db")
    rec = StateReconciliationEngine(suite).reconcile("C-102")
    assert rec.connected_apps == 3
    assert rec.changes_found == 5
    assert rec.conflicts_found >= 1
    assert rec.is_consistent is False


@pytest.mark.asyncio
async def test_mcp_server_exposes_six_connector_tools(tmp_path: Path) -> None:
    suite = SandboxEnterpriseSuite(db_path=tmp_path / "sandbox.db")
    mcp = create_nova_mcp_server(suite)
    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert names == {
        "discover_app_schemas",
        "read_customer_state",
        "apply_crm_update",
        "apply_billing_update",
        "submit_support_form",
        "verify_cross_app_consistency",
    }
