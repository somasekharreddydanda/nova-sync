"""Desired-state cross-application reconciliation and conflict detection."""

from typing import Any
from backend.connectors.schema_mapper import SemanticSchemaMapper
from backend.domain.models import FieldMapping, ReconciliationReport, StateDiffItem
from sandbox_apps.apps import SandboxEnterpriseSuite


COMPARE_FIELDS = (
    "full_name",
    "email",
    "phone",
    "street_address",
    "city",
    "postal_code",
    "country",
    "subscription_tier",
)


class StateReconciliationEngine:
    """Discovers schemas across CRM, Billing & Support and computes field-level drift & conflicts."""

    def __init__(self, suite: SandboxEnterpriseSuite, mapper: SemanticSchemaMapper | None = None) -> None:
        self.suite = suite
        self.mapper = mapper or SemanticSchemaMapper()

    def discover_all_mappings(self) -> dict[str, list[FieldMapping]]:
        return {
            app: self.mapper.map_schema(app, self.suite.get_app_schema(app))
            for app in ("crm", "billing", "support")
        }

    def reconcile(
        self,
        entity_id: str,
        source_app: str = "crm",
        desired_overrides: dict[str, Any] | None = None,
    ) -> ReconciliationReport:
        mappings = self.discover_all_mappings()
        canonical_records: dict[str, dict[str, Any]] = {}

        for app in ("crm", "billing", "support"):
            raw = self.suite.read_record(app, entity_id)
            if raw is None:
                raise KeyError(f"Entity '{entity_id}' not found in '{app}'.")
            canonical_records[app] = self.mapper.to_canonical_record(raw, mappings[app])

        source_rec = canonical_records.get(source_app, canonical_records["crm"])
        desired_state = dict(source_rec)
        if desired_overrides:
            desired_state.update(desired_overrides)

        diffs: list[StateDiffItem] = []
        changes_found = 0
        conflicts_found = 0

        for field in COMPARE_FIELDS:
            desired_val = desired_state.get(field)
            app_vals = {app: canonical_records[app].get(field) for app in ("crm", "billing", "support")}
            drifted = [app for app, val in app_vals.items() if val != desired_val]
            if not drifted:
                continue

            changes_found += len(drifted)
            distinct_non_empty = {str(v) for v in app_vals.values() if v is not None and str(v) != ""}
            # Flag conflict when subscription_tier diverges or billing address diverges across apps
            is_conflict = (field == "subscription_tier" and len(distinct_non_empty) > 1) or (
                field in {"street_address", "postal_code"} and len(distinct_non_empty) > 2
            )
            if is_conflict:
                conflicts_found += 1

            diffs.append(
                StateDiffItem(
                    canonical_field=field,
                    desired_value=desired_val,
                    app_values=app_vals,
                    drifted_apps=drifted,
                    has_conflict=is_conflict,
                )
            )

        return ReconciliationReport(
            entity_id=entity_id,
            connected_apps=3,
            changes_found=changes_found,
            conflicts_found=conflicts_found,
            diffs=diffs,
            is_consistent=(changes_found == 0),
        )
