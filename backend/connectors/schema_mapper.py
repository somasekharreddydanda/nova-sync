"""Semantic field discovery and optimal bipartite assignment across heterogeneous app schemas."""

import re
import numpy as np
from scipy.optimize import linear_sum_assignment
from backend.domain.models import FieldMapping


CANONICAL_SYNONYMS: dict[str, set[str]] = {
    "entity_id": {"account", "customer", "client", "ref", "key", "id", "employee", "user"},
    "full_name": {"full", "name", "contact", "requester", "person", "display", "employee"},
    "email": {"email", "mail", "work", "invoice", "support", "contact", "addr"},
    "phone": {"phone", "mobile", "tel", "telephone", "num", "number", "primary", "e164", "cell"},
    "street_address": {"street", "addr", "address", "line", "line1", "mailing", "billing"},
    "city": {"city", "municipality", "locality", "town", "location"},
    "postal_code": {"postal", "zip", "zipcode", "postcode", "code"},
    "country": {"country", "nation", "iso", "region"},
    "subscription_tier": {"tier", "plan", "level", "sla", "service", "subscription", "package"},
}

TOKEN_EXPANSIONS: dict[str, str] = {
    "addr": "address",
    "num": "number",
    "tel": "phone",
    "mobile": "phone",
    "cell": "phone",
    "mail": "email",
    "zip": "postal",
    "postcode": "postal",
    "municipality": "city",
    "locality": "city",
    "nation": "country",
    "iso": "country",
    "plan": "tier",
    "sla": "tier",
    "level": "tier",
    "requester": "name",
    "contact": "name",
    "ref": "id",
    "key": "id",
}

CANONICAL_TYPE_HINTS: dict[str, set[str]] = {
    "entity_id": {"string", "id"},
    "full_name": {"person_name", "string"},
    "email": {"email"},
    "phone": {"phone"},
    "street_address": {"street_address", "address"},
    "city": {"city"},
    "postal_code": {"postal_code"},
    "country": {"country_code", "country"},
    "subscription_tier": {"subscription_tier", "tier"},
}


def _split_identifier(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    raw = [t.lower() for t in re.split(r"[^a-zA-Z0-9]+", spaced) if t]
    expanded = list(raw)
    for tok in raw:
        if tok in TOKEN_EXPANSIONS:
            expanded.append(TOKEN_EXPANSIONS[tok])
    return expanded


def _char_trigrams(text: str) -> set[str]:
    clean = f"^{text.lower()}$"
    if len(clean) < 3:
        return {clean}
    return {clean[i : i + 3] for i in range(len(clean) - 2)}


class SemanticSchemaMapper:
    """Aligns heterogeneous app schemas and DOM form labels to canonical attributes via Hungarian matching."""

    def __init__(self, canonical_fields: list[str] | None = None) -> None:
        self.canonical_fields = canonical_fields or list(CANONICAL_SYNONYMS.keys())

    def score_pair(
        self,
        canonical: str,
        app_field: str,
        app_type_hint: str = "",
        extra_label: str = "",
    ) -> float:
        c_tokens = set(_split_identifier(canonical)) | CANONICAL_SYNONYMS.get(canonical, set())
        f_tokens = set(_split_identifier(f"{app_field} {extra_label}"))

        # Token Jaccard / coverage weighted toward app tokens matching canonical synset
        overlap = len(c_tokens & f_tokens)
        token_sim = overlap / max(1.0, len(set(_split_identifier(app_field))) + 0.5)

        # Character trigram overlap against canonical name + normalized expanded field
        norm_field = "_".join(_split_identifier(app_field))
        tg_c = _char_trigrams(canonical)
        tg_f = _char_trigrams(norm_field)
        char_sim = len(tg_c & tg_f) / max(1, len(tg_c | tg_f))

        # Type hint compatibility
        expected_types = CANONICAL_TYPE_HINTS.get(canonical, set())
        type_bonus = 0.35 if app_type_hint and app_type_hint in expected_types else 0.0

        # Exact canonical token hit boost
        exact_bonus = 0.25 if canonical in norm_field or any(t == canonical for t in f_tokens) else 0.0

        raw = 0.45 * min(1.0, token_sim) + 0.25 * char_sim + type_bonus + exact_bonus
        return round(float(min(1.0, raw)), 4)

    def map_schema(
        self,
        app_name: str,
        app_schema: dict[str, str],
        extra_labels: dict[str, str] | None = None,
    ) -> list[FieldMapping]:
        """Compute optimal 1-to-1 field mapping via linear_sum_assignment (Hungarian algorithm)."""
        app_fields = list(app_schema.keys())
        if not app_fields:
            return []

        n_can = len(self.canonical_fields)
        n_app = len(app_fields)
        sim_matrix = np.zeros((n_can, n_app), dtype=np.float64)

        for i, can in enumerate(self.canonical_fields):
            for j, fld in enumerate(app_fields):
                lbl = (extra_labels or {}).get(fld, "")
                sim_matrix[i, j] = self.score_pair(can, fld, app_type_hint=app_schema[fld], extra_label=lbl)

        row_idx, col_idx = linear_sum_assignment(-sim_matrix)
        mappings: list[FieldMapping] = []
        for r, c in zip(row_idx, col_idx, strict=True):
            conf = float(sim_matrix[r, c])
            if conf >= 0.20:
                mappings.append(
                    FieldMapping(
                        canonical_field=self.canonical_fields[r],
                        app_name=app_name,
                        app_field=app_fields[c],
                        confidence=round(conf, 4),
                        strategy="semantic_synset_hungarian",
                    )
                )
        return mappings

    @staticmethod
    def to_canonical_record(raw_record: dict, mappings: list[FieldMapping]) -> dict:
        """Project an app-native record into canonical field keys."""
        rev = {m.app_field: m.canonical_field for m in mappings}
        return {rev[k]: v for k, v in raw_record.items() if k in rev}

    @staticmethod
    def to_app_updates(canonical_updates: dict, mappings: list[FieldMapping]) -> dict:
        """Translate canonical updates back into an app's native field names."""
        fwd = {m.canonical_field: m.app_field for m in mappings}
        return {fwd[k]: v for k, v in canonical_updates.items() if k in fwd}
