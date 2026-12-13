"""Self-healing Browser Automation Agent handling live HTML DOM selector drift (v1 -> v2)."""

from html.parser import HTMLParser
from typing import Any
from backend.connectors.schema_mapper import SemanticSchemaMapper
from sandbox_apps.apps import SandboxEnterpriseSuite


class SelectorDriftError(RuntimeError):
    """Raised when cached DOM form input selectors disappear after an application UI upgrade."""


class _FormDOMParser(HTMLParser):
    """Lightweight HTML parser extracting form input names, labels, and semantic hint attributes."""

    def __init__(self) -> None:
        super().__init__()
        self.labels: dict[str, str] = {}
        self.inputs: dict[str, str] = {}
        self._active_for: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        if tag == "label" and "for" in attr_map:
            self._active_for = attr_map["for"]
        elif tag == "input" and "name" in attr_map:
            name = attr_map["name"]
            hint = attr_map.get("data-semantic-hint", "")
            self.inputs[name] = hint or self.labels.get(name, "")

    def handle_data(self, data: str) -> None:
        if self._active_for and data.strip():
            self.labels[self._active_for] = data.strip()

    def handle_endtag(self, tag: str) -> None:
        if tag == "label":
            self._active_for = None


class SelfHealingBrowserAgent:
    """Interacts with DeskFlow Support HTML form, automatically healing drifted v2 DOM selectors."""

    def __init__(self, suite: SandboxEnterpriseSuite, mapper: SemanticSchemaMapper | None = None) -> None:
        self.suite = suite
        self.mapper = mapper or SemanticSchemaMapper()
        # Initial cached selectors matching v1 UI
        self.cached_selectors: dict[str, str] = {
            "full_name": "requester_name",
            "email": "support_email",
            "phone": "mobile_num",
            "street_address": "street_address",
            "city": "location_city",
            "postal_code": "postal_code",
            "country": "country",
            "subscription_tier": "sla_tier",
        }

    def sync_via_html_form(
        self,
        entity_id: str,
        canonical_updates: dict[str, Any],
        ui_version: str = "v1",
        simulate_fatal: bool = False,
    ) -> tuple[dict[str, Any], bool, str]:
        """Extract live form DOM, detect broken cached selectors, self-heal via SemanticSchemaMapper, and submit."""
        html = self.suite.render_support_form_html(entity_id, ui_version=ui_version)
        parser = _FormDOMParser()
        parser.feed(html)
        live_inputs = parser.inputs  # {input_name: label_hint}

        healed = False
        resolved_selectors: dict[str, str] = {}
        missing_canonical = [
            can for can in canonical_updates if self.cached_selectors.get(can) not in live_inputs
        ]

        if missing_canonical:
            # SelectorDrift detected: re-discover live DOM input names using labels & semantic hints
            dom_schema = {inp: "string" for inp in live_inputs}
            mappings = self.mapper.map_schema("support_dom", dom_schema, extra_labels=live_inputs)
            healed_map = {m.canonical_field: m.app_field for m in mappings}
            for can in canonical_updates:
                if can not in healed_map:
                    raise SelectorDriftError(f"Self-healing could not resolve DOM field for '{can}'.")
                resolved_selectors[can] = healed_map[can]
            self.cached_selectors.update(healed_map)
            healed = True
            detail = (
                f"Detected UI drift ({ui_version}); self-healed selectors: "
                + ", ".join(f"{c}->{resolved_selectors[c]}" for c in missing_canonical)
            )
        else:
            for can in canonical_updates:
                resolved_selectors[can] = self.cached_selectors[can]
            detail = f"Submitted DeskFlow HTML form ({ui_version}) with verified selectors."

        # Translate healed/cached form names back to Support DB schema & submit
        if ui_version == "v2":
            v2_to_v1 = {
                "requester_name": "requester_name",
                "contact_mail_addr": "support_email",
                "primary_mobile_tel": "mobile_num",
                "mailing_street": "street_address",
                "city_locality": "location_city",
                "zip_postal": "postal_code",
                "nation_code": "country",
                "service_tier": "sla_tier",
            }
            native_updates = {
                v2_to_v1[resolved_selectors[c]]: v
                for c, v in canonical_updates.items()
                if resolved_selectors[c] in v2_to_v1
            }
        else:
            native_updates = {resolved_selectors[c]: v for c, v in canonical_updates.items()}

        updated = self.suite.update_record(
            "support", entity_id, native_updates, simulate_fatal=simulate_fatal
        )
        return updated, healed, detail
