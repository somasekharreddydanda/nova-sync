"""Genuine Model Context Protocol (MCP v2) Server exposing Nova Sync cross-application connectors."""

from typing import Any
from mcp.server.mcpserver import MCPServer
from backend.connectors.schema_mapper import SemanticSchemaMapper
from sandbox_apps.apps import SandboxEnterpriseSuite


def create_nova_mcp_server(suite: SandboxEnterpriseSuite, mapper: SemanticSchemaMapper | None = None) -> MCPServer:
    """Expose 6 typed cross-application tools over MCP."""
    active_mapper = mapper or SemanticSchemaMapper()
    mcp = MCPServer(
        name="nova-sync-mcp",
        description="Cross-application schema discovery, REST/Browser sync, and desired-state verification tools.",
    )

    @mcp.tool()
    def discover_app_schemas(app_name: str) -> dict[str, Any]:
        """Discover native fields in PulseCRM, LedgerBill, or DeskFlow Support and map semantically."""
        raw_schema = suite.get_app_schema(app_name)
        mappings = active_mapper.map_schema(app_name, raw_schema)
        return {"app": app_name, "native_schema": raw_schema, "mappings": [m.model_dump() for m in mappings]}

    @mcp.tool()
    def read_customer_state(entity_id: str) -> dict[str, Any]:
        """Read current live state of entity_id across CRM, Billing, and Support."""
        return {
            "crm": suite.read_record("crm", entity_id),
            "billing": suite.read_record("billing", entity_id),
            "support": suite.read_record("support", entity_id),
        }

    @mcp.tool()
    def apply_crm_update(entity_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        """Update fields in PulseCRM."""
        return suite.update_record("crm", entity_id, updates)

    @mcp.tool()
    def apply_billing_update(entity_id: str, updates: dict[str, Any], approved_by: str) -> dict[str, Any]:
        """Apply HITL-approved updates in LedgerBill."""
        if not approved_by:
            return {"status": "rejected", "error": "Billing updates require human approval."}
        return suite.update_record("billing", entity_id, updates)

    @mcp.tool()
    def submit_support_form(entity_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        """Apply profile updates in DeskFlow Support."""
        return suite.update_record("support", entity_id, updates)

    @mcp.tool()
    def verify_cross_app_consistency(entity_id: str) -> dict[str, Any]:
        """Compare canonical fields across CRM, Billing, and Support to detect drift."""
        from backend.reconciliation.reconciler import StateReconciliationEngine

        rec = StateReconciliationEngine(suite=suite, mapper=active_mapper)
        return rec.reconcile(entity_id=entity_id).model_dump()

    return mcp
