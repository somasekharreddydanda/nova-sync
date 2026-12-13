"""Three independent schema-heterogeneous enterprise apps (PulseCRM, LedgerBill, DeskFlow Support) with SQLite persistence."""

from html import escape
from pathlib import Path
import sqlite3
from typing import Any
from fastapi import APIRouter, Form, HTTPException, Query
from fastapi.responses import HTMLResponse


class SandboxEnterpriseSuite:
    """Manages three isolated SQLite tables with intentionally heterogeneous field schemas and drift scenarios."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._transient_counter: dict[str, int] = {}
        self._init_and_seed()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_and_seed(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pulse_crm_accounts (
                    account_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    work_email TEXT NOT NULL,
                    phone_e164 TEXT NOT NULL,
                    street_line TEXT NOT NULL,
                    city_name TEXT NOT NULL,
                    postal_zip TEXT NOT NULL,
                    country_iso TEXT NOT NULL,
                    tier_code TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ledger_bill_customers (
                    customer_ref TEXT PRIMARY KEY,
                    contact_name TEXT NOT NULL,
                    invoice_email TEXT NOT NULL,
                    primary_phone TEXT NOT NULL,
                    addr_line1 TEXT NOT NULL,
                    municipality TEXT NOT NULL,
                    zip_code TEXT NOT NULL,
                    nation TEXT NOT NULL,
                    plan_level TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS deskflow_support_clients (
                    client_key TEXT PRIMARY KEY,
                    requester_name TEXT NOT NULL,
                    support_email TEXT NOT NULL,
                    mobile_num TEXT NOT NULL,
                    street_address TEXT NOT NULL,
                    location_city TEXT NOT NULL,
                    postal_code TEXT NOT NULL,
                    country TEXT NOT NULL,
                    sla_tier TEXT NOT NULL
                )
                """
            )
            if conn.execute("SELECT COUNT(*) FROM pulse_crm_accounts").fetchone()[0] == 0:
                self._seed_records(conn)
            conn.commit()

    def reset_seed_data(self) -> None:
        """Reset all three sandbox apps back to deterministic initial drift scenarios."""
        self._transient_counter.clear()
        with self._connect() as conn:
            conn.execute("DELETE FROM pulse_crm_accounts")
            conn.execute("DELETE FROM ledger_bill_customers")
            conn.execute("DELETE FROM deskflow_support_clients")
            self._seed_records(conn)
            conn.commit()

    @staticmethod
    def _seed_records(conn: sqlite3.Connection) -> None:
        crm_rows = [
            ("C-101", "Arjun Mehta", "arjun.mehta@finbridge.in", "+91-98201-44510", "105 BKC Tower B", "Mumbai", "400051", "IN", "standard"),
            ("C-102", "Priya Nair", "priya.nair@acme-fintech.io", "+91-98401-22190", "42 Residency Road", "Bengaluru", "560025", "IN", "enterprise"),
            ("C-103", "Rohan Kulkarni", "rohan@cloudscale.dev", "+1-415-890-3321", "548 Market Street", "San Francisco", "94104", "US", "enterprise"),
            ("C-104", "Ananya Rao", "ananya.rao@nexapay.co", "+44-20-7946-0192", "22 Bishopsgate", "London", "EC2N4BQ", "GB", "growth"),
        ]
        billing_rows = [
            ("C-101", "Arjun Mehta", "arjun.mehta@finbridge.in", "+91-98201-44510", "105 BKC Tower B", "Mumbai", "400051", "IN", "standard"),
            # C-102: stale street/zip + tier conflict vs CRM
            ("C-102", "Priya Nair", "priya.nair@acme-fintech.io", "+91-98401-22190", "19 MG Road", "Bengaluru", "560001", "IN", "growth"),
            # C-103: stale city/zip
            ("C-103", "Rohan Kulkarni", "rohan@cloudscale.dev", "+1-415-890-3321", "548 Market Street", "Oakland", "94607", "US", "enterprise"),
            ("C-104", "Ananya Rao", "ananya.rao@nexapay.co", "+44-20-7946-0192", "22 Bishopsgate", "London", "EC2N4BQ", "GB", "growth"),
        ]
        support_rows = [
            ("C-101", "Arjun Mehta", "arjun.mehta@finbridge.in", "+91-98201-44510", "105 BKC Tower B", "Mumbai", "400051", "IN", "standard"),
            # C-102: stale email & phone
            ("C-102", "Priya Nair", "p.nair@old-domain.com", "+91-98401-00000", "42 Residency Road", "Bengaluru", "560025", "IN", "enterprise"),
            # C-103: stale email
            ("C-103", "Rohan Kulkarni", "rohan.old@cloudscale.dev", "+1-415-890-3321", "548 Market Street", "San Francisco", "94104", "US", "enterprise"),
            ("C-104", "Ananya Rao", "ananya.rao@nexapay.co", "+44-20-7946-0192", "22 Bishopsgate", "London", "EC2N4BQ", "GB", "growth"),
        ]
        conn.executemany("INSERT INTO pulse_crm_accounts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", crm_rows)
        conn.executemany("INSERT INTO ledger_bill_customers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", billing_rows)
        conn.executemany("INSERT INTO deskflow_support_clients VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", support_rows)

    def get_app_schema(self, app_name: str) -> dict[str, dict[str, str]]:
        """Expose native field names & sample types for live Schema Discovery."""
        schemas = {
            "crm": {
                "account_id": "string",
                "full_name": "person_name",
                "work_email": "email",
                "phone_e164": "phone",
                "street_line": "street_address",
                "city_name": "city",
                "postal_zip": "postal_code",
                "country_iso": "country_code",
                "tier_code": "subscription_tier",
            },
            "billing": {
                "customer_ref": "string",
                "contact_name": "person_name",
                "invoice_email": "email",
                "primary_phone": "phone",
                "addr_line1": "street_address",
                "municipality": "city",
                "zip_code": "postal_code",
                "nation": "country_code",
                "plan_level": "subscription_tier",
            },
            "support": {
                "client_key": "string",
                "requester_name": "person_name",
                "support_email": "email",
                "mobile_num": "phone",
                "street_address": "street_address",
                "location_city": "city",
                "postal_code": "postal_code",
                "country": "country_code",
                "sla_tier": "subscription_tier",
            },
        }
        if app_name not in schemas:
            raise KeyError(f"Unknown sandbox app '{app_name}'")
        return schemas[app_name]

    def read_record(self, app_name: str, entity_id: str) -> dict[str, Any] | None:
        table_map = {
            "crm": ("pulse_crm_accounts", "account_id"),
            "billing": ("ledger_bill_customers", "customer_ref"),
            "support": ("deskflow_support_clients", "client_key"),
        }
        if app_name not in table_map:
            raise KeyError(f"Unknown sandbox app '{app_name}'")
        tbl, pk = table_map[app_name]
        with self._connect() as conn:
            row = conn.execute(f"SELECT * FROM {tbl} WHERE {pk} = ?", (entity_id,)).fetchone()
        return dict(row) if row else None

    def list_entities(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT account_id FROM pulse_crm_accounts ORDER BY account_id").fetchall()
        return [str(r[0]) for r in rows]

    def update_record(
        self,
        app_name: str,
        entity_id: str,
        updates: dict[str, Any],
        simulate_transient_key: str | None = None,
        simulate_fatal: bool = False,
    ) -> dict[str, Any]:
        """Apply partial field updates to target app, optionally simulating transient 503 or fatal errors."""
        if simulate_fatal and app_name == "support":
            raise RuntimeError("DeskFlow Support returned HTTP 500 Fatal Database Write Fault.")

        if simulate_transient_key:
            cnt = self._transient_counter.get(simulate_transient_key, 0) + 1
            self._transient_counter[simulate_transient_key] = cnt
            if cnt == 1:
                raise ConnectionError(f"{app_name} API returned transient HTTP 503 Service Unavailable (attempt 1).")

        valid_fields = set(self.get_app_schema(app_name).keys())
        table_map = {
            "crm": ("pulse_crm_accounts", "account_id"),
            "billing": ("ledger_bill_customers", "customer_ref"),
            "support": ("deskflow_support_clients", "client_key"),
        }
        tbl, pk = table_map[app_name]
        safe_updates = {k: v for k, v in updates.items() if k in valid_fields and k != pk}
        if not safe_updates:
            rec = self.read_record(app_name, entity_id)
            if rec is None:
                raise KeyError(f"Entity {entity_id} not found in {app_name}")
            return rec

        set_clause = ", ".join(f"{col} = ?" for col in safe_updates)
        params = list(safe_updates.values()) + [entity_id]
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE {tbl} SET {set_clause} WHERE {pk} = ?", params)
            if cur.rowcount == 0:
                raise KeyError(f"Entity {entity_id} not found in {app_name}")
            conn.commit()
        updated = self.read_record(app_name, entity_id)
        assert updated is not None
        return updated

    def render_support_form_html(self, entity_id: str, ui_version: str = "v1") -> str:
        """Render interactive DeskFlow HTML profile form; v2 simulates DOM selector drift."""
        rec = self.read_record("support", entity_id)
        if rec is None:
            raise KeyError(f"Client {entity_id} not found in DeskFlow Support")

        if ui_version == "v2":
            fields = [
                ("requester_name", "Full Contact Name", rec["requester_name"]),
                ("contact_mail_addr", "Support Email Address", rec["support_email"]),
                ("primary_mobile_tel", "Mobile Phone Number", rec["mobile_num"]),
                ("mailing_street", "Street Address", rec["street_address"]),
                ("city_locality", "City", rec["location_city"]),
                ("zip_postal", "Postal Zip Code", rec["postal_code"]),
                ("nation_code", "Country ISO", rec["country"]),
                ("service_tier", "SLA Plan Tier", rec["sla_tier"]),
            ]
        else:
            fields = [
                ("requester_name", "Requester Name", rec["requester_name"]),
                ("support_email", "Support Email", rec["support_email"]),
                ("mobile_num", "Mobile Number", rec["mobile_num"]),
                ("street_address", "Street Address", rec["street_address"]),
                ("location_city", "City", rec["location_city"]),
                ("postal_code", "Postal Code", rec["postal_code"]),
                ("country", "Country", rec["country"]),
                ("sla_tier", "SLA Tier", rec["sla_tier"]),
            ]

        inputs_html = "\n".join(
            f'<label for="{name}">{label}</label>'
            f'<input id="{name}" name="{name}" data-semantic-hint="{label}" value="{escape(str(val))}" />'
            for name, label, val in fields
        )
        return (
            f"<!DOCTYPE html><html><head><title>DeskFlow Support ({ui_version})</title></head>"
            f"<body><h1>DeskFlow Client Profile: {escape(entity_id)} ({ui_version})</h1>"
            f'<form method="post" action="/sandbox/support/form/{escape(entity_id)}?ui_version={escape(ui_version)}">'
            f"{inputs_html}<button type='submit'>Save Client</button></form></body></html>"
        )


def build_sandbox_router(suite: SandboxEnterpriseSuite) -> APIRouter:
    """Create FastAPI router exposing REST + HTML Form endpoints for all 3 sandbox apps."""
    router = APIRouter(prefix="/sandbox", tags=["Sandbox Apps"])

    @router.get("/snapshot/{entity_id}")
    async def get_all_apps_snapshot(entity_id: str) -> dict[str, Any]:
        return {
            "crm": suite.read_record("crm", entity_id),
            "billing": suite.read_record("billing", entity_id),
            "support": suite.read_record("support", entity_id),
        }

    @router.post("/reset")
    async def reset_sandbox_data() -> dict[str, str]:
        suite.reset_seed_data()
        return {"status": "reset_complete"}

    @router.get("/{app_name}/schema")
    async def app_schema(app_name: str) -> dict[str, Any]:
        try:
            return {"app": app_name, "fields": suite.get_app_schema(app_name)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/{app_name}/customers/{entity_id}")
    async def get_customer(app_name: str, entity_id: str) -> dict[str, Any]:
        try:
            rec = suite.read_record(app_name, entity_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if rec is None:
            raise HTTPException(status_code=404, detail=f"{entity_id} not found in {app_name}")
        return rec

    @router.patch("/{app_name}/customers/{entity_id}")
    async def patch_customer(app_name: str, entity_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        try:
            return suite.update_record(app_name, entity_id, updates)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.get("/support/form/{entity_id}", response_class=HTMLResponse)
    async def get_support_form(entity_id: str, ui_version: str = Query(default="v1")) -> HTMLResponse:
        try:
            return HTMLResponse(suite.render_support_form_html(entity_id, ui_version=ui_version))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/support/form/{entity_id}")
    async def submit_support_form(
        entity_id: str,
        ui_version: str = Query(default="v1"),
        requester_name: str | None = Form(default=None),
        support_email: str | None = Form(default=None),
        mobile_num: str | None = Form(default=None),
        street_address: str | None = Form(default=None),
        location_city: str | None = Form(default=None),
        postal_code: str | None = Form(default=None),
        country: str | None = Form(default=None),
        sla_tier: str | None = Form(default=None),
        contact_mail_addr: str | None = Form(default=None),
        primary_mobile_tel: str | None = Form(default=None),
        mailing_street: str | None = Form(default=None),
        city_locality: str | None = Form(default=None),
        zip_postal: str | None = Form(default=None),
        nation_code: str | None = Form(default=None),
        service_tier: str | None = Form(default=None),
    ) -> dict[str, Any]:
        if ui_version == "v2":
            updates = {
                k: v
                for k, v in {
                    "requester_name": requester_name,
                    "support_email": contact_mail_addr,
                    "mobile_num": primary_mobile_tel,
                    "street_address": mailing_street,
                    "location_city": city_locality,
                    "postal_code": zip_postal,
                    "country": nation_code,
                    "sla_tier": service_tier,
                }.items()
                if v is not None
            }
        else:
            updates = {
                k: v
                for k, v in {
                    "requester_name": requester_name,
                    "support_email": support_email,
                    "mobile_num": mobile_num,
                    "street_address": street_address,
                    "location_city": location_city,
                    "postal_code": postal_code,
                    "country": country,
                    "sla_tier": sla_tier,
                }.items()
                if v is not None
            }
        return suite.update_record("support", entity_id, updates)

    return router
