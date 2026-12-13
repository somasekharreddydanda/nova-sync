"""Unit tests for semantic schema mapping (Hungarian assignment) and Hybrid RAG policy lookup."""

from configs.settings import PROJECT_ROOT
from backend.connectors.schema_mapper import SemanticSchemaMapper
from backend.knowledge.rag import PolicyHybridRAG


def test_semantic_mapper_aligns_heterogeneous_schemas() -> None:
    mapper = SemanticSchemaMapper()
    billing_schema = {
        "customer_ref": "string",
        "contact_name": "person_name",
        "invoice_email": "email",
        "primary_phone": "phone",
        "addr_line1": "street_address",
        "municipality": "city",
        "zip_code": "postal_code",
        "nation": "country_code",
        "plan_level": "subscription_tier",
    }
    mapped = {m.app_field: m.canonical_field for m in mapper.map_schema("billing", billing_schema)}
    assert mapped["invoice_email"] == "email"
    assert mapped["primary_phone"] == "phone"
    assert mapped["addr_line1"] == "street_address"
    assert mapped["municipality"] == "city"
    assert mapped["zip_code"] == "postal_code"
    assert mapped["nation"] == "country"
    assert mapped["plan_level"] == "subscription_tier"


def test_hybrid_rag_retrieves_billing_and_recovery_policies() -> None:
    rag = PolicyHybridRAG(PROJECT_ROOT / "data" / "knowledge")
    assert len(rag.chunks) >= 4
    hits = rag.retrieve("billing address approval gate finance_approver", top_k=2)
    assert hits and "01_billing_governance_policy" in hits[0]["source"]
