# NOVA SYNC

**What happens when one application fails halfway through a multi-system update?**

After setup, run `python -m evaluation.run_eval`. Follow the transient error and rollback cases in the runner, then inspect `evaluation/reports/eval_summary.json`. A retry handles a temporary failure. A rollback compensates for an earlier successful write when a later step fails.

[Read the evaluation code](evaluation/run_eval.py) · [Explore my other AI projects](https://github.com/somasekharreddydanda)


**Connect once. Instruct naturally. Synchronise intelligently.**

An enterprise agentic AI and desired-state reconciliation platform that interprets natural-language instructions, discovers heterogeneous application schemas semantically, orchestrates stateful multi-agent workflows across CRM, billing, and support systems, enforces human-in-the-loop approvals, repairs drifted UI form selectors, recovers from failures via Saga compensating rollbacks, and independently verifies final cross-application consistency.

---

## Table of Contents

1. [Real-World Business Problem](#real-world-business-problem)
2. [Proposed Solution & Differentiators](#proposed-solution--differentiators)
3. [Key Features Implemented](#key-features-implemented)
4. [Technology Stack](#technology-stack)
5. [System Architecture & Data Flow](#system-architecture--data-flow)
6. [Repository Structure](#repository-structure)
7. [Installation & Local Execution](#installation--local-execution)
8. [Docker & Reference Cloud Deployment](#docker--reference-cloud-deployment)
9. [API Documentation & Examples](#api-documentation--examples)
10. [Evaluation Methodology & Measured Results](#evaluation-methodology--measured-results)
11. [Testing Instructions](#testing-instructions)
12. [Security & Governance Controls](#security--governance-controls)
13. [Engineering Decisions, Trade-Offs & Limitations](#engineering-decisions-trade-offs--limitations)
14. [Future Improvements & License](#future-improvements--license)

---

## Real-World Business Problem

Enterprise customer, financial, and operational records rarely live in one system. When a customer updates a billing address, upgrades a contract tier, or changes primary contact details, CRM, billing, and customer support portals drift out of sync because each application uses different field names (`work_email` vs. `invoice_email` vs. `requester_contact_email`), validation policies, and interfaces (REST APIs vs. web forms).

Conventional automation scripts and basic LLM tool callers break in production because they:

- Execute linear step lists blindly without verifying the resulting cross-system state.
- Fail silently or stall permanently when web form DOM field names drift across UI releases.
- Lack idempotency and compensating rollback when a downstream step fails midway.
- Permit unrestricted write operations without policy checks or human approval gates for high-risk financial changes.

## Proposed Solution & Differentiators

**NOVA SYNC** treats cross-application automation as a **closed-loop desired-state reconciliation problem** rather than a single prompt-to-API call:

| Capability | Typical Automation Agent | NOVA SYNC |
| :--- | :--- | :--- |
| Goal Interpretation | Runs rigid predefined scripts | Computes field-level desired-state diffs & conflict counts across apps |
| Schema Integration | Hardcoded key mappings | `SemanticSchemaMapper` via synonym expansion + char-trigram similarity + Hungarian assignment |
| Execution & Approvals | Fires all API calls immediately | Stateful `LangGraph` `StateGraph` (`AsyncSqliteSaver`) with `interrupt()` HITL billing gate |
| UI Resilience | Breaks on DOM attribute rename | `SelfHealingBrowserAgent` detects `SelectorDriftError` (`v2` DOM), re-maps fields, and repairs selector cache |
| Failure Handling | Leaves partial inconsistent writes | Idempotency keys + exponential backoff retries + reverse-snapshot `SagaRecoveryCoordinator` |
| Verification | Assumes tool call return = done | Dedicated `verifier_agent` re-reads all 3 apps to assert 0 remaining state diffs |

---

## Key Features Implemented

1. **Three Heterogeneous SQLite-Backed Sandbox Enterprise Apps (`sandbox_apps/apps.py`)**:
   - `PulseCRM` (`crm`): canonical CRM customer record store (`C-101`..`C-104`).
   - `LedgerBill` (`billing`): billing system with distinct schema keys (`invoice_email`, `billing_street_address`, `plan_tier`, etc.) and intentional drift/tier conflicts on `C-102`.
   - `DeskFlow Support` (`support`): support portal exposing both API access and an interactive HTML form (`/sandbox/support/form/{entity_id}?ui_version=v1|v2`) supporting DOM selector drift simulation.
2. **Semantic Schema Discovery (`backend/connectors/schema_mapper.py`)**: Uses token/synonym expansion, character-trigram similarity, data-type alignment, and `scipy.optimize.linear_sum_assignment` (Hungarian bipartite matching) to map heterogeneous schemas to canonical fields.
3. **Desired-State Reconciliation (`backend/reconciliation/reconciler.py`)**: Inspects live records across all connected apps, reports exact `changes_found`, `conflicts_found`, per-field `StateDiffItem` records, and final consistency verification.
4. **Stateful Multi-Agent Orchestration & HITL (`backend/orchestration/graph.py`)**: Uses `LangGraph` `StateGraph` backed by `AsyncSqliteSaver` checkpoints (`guard_and_plan` -> `execute_crm_and_support` -> `billing_hitl_gate` via `interrupt()` -> `verify_and_finalize`).
5. **Policy Hybrid RAG (`backend/knowledge/rag.py`)**: Combines `BM25Okapi` lexical scoring and TF-IDF dense cosine similarity via Reciprocal Rank Fusion (`k=60`) over governance policies in `data/knowledge/`.
6. **Self-Healing Form Agent (`backend/recovery/self_healing.py`)**: Detects broken selectors (`SelectorDriftError`) on drifted `v2` HTML forms via `_FormDOMParser`, semantically re-maps visible `<input>` elements, repairs the selector mapping, and retries submission.
7. **Idempotency, Retry & Saga Rollback (`backend/recovery/resilience.py`)**: Prevents duplicate writes via SQLite idempotency keys, retries transient failures with backoff, and restores prior application snapshots in reverse order on fatal failures.
8. **MCP Server Integration (`backend/mcp_servers/sync_mcp.py`)**: Exposes 6 reusable tools via the official `MCPServer` SDK (`discover_app_schemas`, `read_customer_state`, `apply_crm_update`, `apply_billing_update`, `submit_support_form`, `verify_cross_app_consistency`).
9. **Security, Guardrails & Immutable Audit (`backend/security/guardrails.py`)**: Enforces caller RBAC (`viewer` writes blocked; `finance_approver`/`admin` approval enforcement), prompt-injection detection, PII masking (`email`/`phone`), and persistent SQLite `audit_history`.
10. **Multi-Model Routing & Observability (`backend/routing/model_router.py`, `backend/api/app.py`)**: Routes workflows by conflict/healing complexity (`nova-planner-fast`, `gemini-2.5-flash / gpt-4o-mini`, `claude-3.5-sonnet / gpt-4o`), tracks step latency/cost spans, and exports Prometheus metrics at `/metrics`.
11. **Interactive Dashboard (`frontend/index.html`)**: Tailwind CSS web UI displaying connected apps, changes found, conflicts, execution plan agent statuses (`CRM Agent`, `Billing Agent`, `Support Agent`, `Verifier Agent`), one-click HITL Approve/Reject controls, live sandbox state snapshots, execution trace spans, and audit history.
12. **Automated Evaluation Suite (`evaluation/run_eval.py`)**: Runs 124 automated scenarios across semantic field mapping, cross-app reconciliation, HITL approval/rejection, DOM drift self-healing, transient retries, Saga rollback, RBAC blocking, prompt-injection defense, and RAG policy hit rate.

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| Language & Core | Python 3.12, SQL (SQLite local store; PostgreSQL + pgvector optional config), Pydantic v2 |
| Backend & UI | FastAPI, Uvicorn, HTML5 + Tailwind CSS dashboard (`frontend/index.html`) |
| Agentic Orchestration & Tools | LangGraph (`StateGraph`, `AsyncSqliteSaver`, `interrupt`), LangChain Core, Model Context Protocol (`mcp.server.mcpserver.MCPServer`) |
| Semantic Mapping & RAG | NumPy, SciPy (`linear_sum_assignment`), `rank-bm25` (`BM25Okapi`), Hybrid BM25 + TF-IDF RRF (`k=60`) |
| Resilience & Durable Blueprint | Idempotency Ledger, Exponential Backoff Retry, Saga Compensating Rollback, `temporalio` Python SDK workflow blueprint |
| Security & Governance | RBAC (`CallerRole`), Prompt-Injection Firewall, PII Regex Masking, SQLite Audit Ledger |
| Observability & Infra | `prometheus-client` (`/metrics`), Trace Spans, Docker Compose (API + pgvector + Redis + Prometheus), Terraform GCP Cloud Run blueprint, GitHub Actions CI |

---

## System Architecture & Data Flow

### Enterprise System Architecture

```mermaid
flowchart TB
    UI[Dashboard UI / Natural-Language Instruction] --> API[FastAPI Orchestration API]
    API --> SEC[Security: RBAC + Injection Firewall + PII Masker]
    SEC -->|Blocked| AUD[(SQLite Audit Ledger)]
    SEC -->|Authorized| PLAN[Planner + Policy Hybrid RAG BM25/TF-IDF RRF]
    PLAN --> MAP[Semantic Schema Mapper - Hungarian Assignment]
    MAP --> REC[Desired-State Reconciliation Engine]
    REC --> LG[LangGraph StateGraph + AsyncSqliteSaver]
    LG --> CRM[PulseCRM Agent]
    LG --> SUP[DeskFlow Support Self-Healing Form Agent]
    LG --> BIL[LedgerBill Agent]
    BIL -->|Address/Tier Policy Gate| HITL{HITL interrupt Gate}
    SUP -->|Fatal Failure| SAGA[Saga Compensating Rollback]
    HITL -->|Approved| VER[Verifier Agent: Cross-App Consistency Check]
    VER --> AUD
    API --> PROM[Prometheus /metrics & Step Trace Spans]
```

### End-to-End Reconciliation & Recovery Data Flow

```mermaid
sequenceDiagram
    actor Operator
    participant API as FastAPI / LangGraph
    participant Security as Security & RAG
    participant Mapper as Schema Mapper & Reconciler
    participant Apps as CRM / Support / Billing
    participant Approver as Finance Approver

    Operator->>API: POST /api/v1/sync (instruction, entity_id=C-102, ui_version=v2)
    API->>Security: RBAC check + Injection check + PII mask + Policy RAG retrieval
    Security-->>API: Authorized + masked instruction + policy citations
    API->>Mapper: Discover app schemas + compute diffs/conflicts
    Mapper-->>API: Changes=5, Conflicts=1, Execution Plan
    API->>Apps: Sync PulseCRM + Submit DeskFlow Form (self-heal v2 DOM drift if needed)
    alt Billing change requires approval
        API-->>Operator: status=awaiting_approval (LangGraph interrupt)
        Approver->>API: POST /api/v1/workflows/{thread_id}/approve
    end
    API->>Apps: Apply LedgerBill update + Verify 0 remaining diffs
    API-->>Operator: status=completed (spans, cost, reconciliation, audit_history)
```

---

## Repository Structure

```text
nova-sync/
├── backend/
│   ├── api/app.py                       # FastAPI REST endpoints, sandbox router & /metrics
│   ├── cli.py                           # CLI entrypoint (`nova-sync serve`)
│   ├── connectors/schema_mapper.py      # SemanticSchemaMapper (Hungarian assignment)
│   ├── domain/models.py                 # Pydantic request, response, plan, diff & audit schemas
│   ├── knowledge/rag.py                 # PolicyHybridRAG (BM25 + TF-IDF cosine + RRF k=60)
│   ├── mcp_servers/sync_mcp.py          # MCPServer exposing 6 cross-app tools
│   ├── orchestration/graph.py           # LangGraph StateGraph + AsyncSqliteSaver + Prometheus
│   ├── reconciliation/reconciler.py     # StateReconciliationEngine across 3 apps
│   ├── recovery/resilience.py           # IdempotencyLedger, retry backoff, SagaRecoveryCoordinator
│   ├── recovery/self_healing.py         # SelfHealingBrowserAgent & HTML Form DOM parser
│   ├── routing/model_router.py          # MultiModelRouter complexity & unit-cost routing
│   ├── security/guardrails.py           # RBAC, prompt-injection firewall, PII masking, audit DB
│   └── workflows/temporal_sync_workflow.py # Temporal Python SDK durable workflow blueprint
├── configs/settings.py                  # Pydantic BaseSettings (`NOVA_*` env prefix)
├── data/knowledge/                      # Governance policies (billing, recovery, security RBAC)
├── docs/architecture.md                 # System architecture Mermaid diagram
├── evaluation/
│   ├── run_eval.py                      # 124-scenario automated benchmark runner
│   └── reports/eval_summary.json        # Committed measured benchmark report
├── frontend/index.html                  # Interactive Tailwind dashboard UI
├── infrastructure/terraform/gcp/        # Reference GCP Cloud Run + Artifact Registry Terraform
├── monitoring/prometheus.yml            # Prometheus scrape configuration
├── sandbox_apps/apps.py                 # PulseCRM, LedgerBill & DeskFlow Support SQLite apps
├── tests/
│   ├── unit/test_schema_mapper_and_rag.py
│   ├── integration/test_reconciliation_and_mcp.py
│   ├── security/test_rbac_and_injection.py
│   └── e2e/test_sync_hitl_healing_saga_api.py
├── .github/workflows/ci.yml             # GitHub Actions CI (`pytest -v` + `evaluation.run_eval`)
├── Dockerfile
├── docker-compose.yml                   # Local multi-container reference stack
├── .env.example
├── LICENSE                              # MIT License
└── pyproject.toml
```

---

## Installation & Local Execution

### Prerequisites

- Python 3.11+ (tested on Python 3.12)

### Install Dependencies

```bash
git clone https://github.com/somasekharreddydanda/nova-sync.git
cd nova-sync
pip install -e ".[dev]"
```

### Environment Configuration

Copy `.env.example` to `.env` if customizing paths or optional external credentials:

```bash
cp .env.example .env
```

All core workflows run 100% locally out of the box with `NOVA_LLM_PROVIDER=deterministic_router` and zero external API keys required.

### Start Server & Dashboard

```bash
nova-sync serve --host 127.0.0.1 --port 8005
```

Then open:

- Interactive Dashboard: `http://127.0.0.1:8005/`
- Swagger OpenAPI Docs: `http://127.0.0.1:8005/docs`
- Health Check: `http://127.0.0.1:8005/health`
- Prometheus Metrics: `http://127.0.0.1:8005/metrics`

---

## Docker & Reference Cloud Deployment

> **Note:** `Dockerfile`, `docker-compose.yml`, and `infrastructure/terraform/gcp/` are included as reproducible deployment blueprints; container/cloud runtime execution was not run in the local workstation verification environment where Docker/Terraform CLIs are absent, whereas the Python application, test suite, evaluation suite, and HTTP API were executed and verified directly.

```bash
# Build and start API + pgvector + Redis + Prometheus reference stack
docker compose up --build
```

For Google Cloud Run provisioning, see [`infrastructure/terraform/gcp/main.tf`](infrastructure/terraform/gcp/main.tf) (`variables.tf` / `outputs.tf`).

---

## API Documentation & Examples

### Endpoints

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/` | Serve interactive Tailwind CSS control dashboard |
| `GET` | `/health` | Check connected apps, loaded policy chunks, and seeded entity IDs |
| `GET` | `/metrics` | Export Prometheus counters & latency histograms |
| `POST` | `/api/v1/sync` | Plan and execute cross-application sync (pauses on billing HITL gate) |
| `POST` | `/api/v1/workflows/{thread_id}/approve` | Resume paused workflow with HITL approve/reject decision |
| `GET` | `/api/v1/reconcile/{entity_id}` | Preview desired-state diffs and conflicts across all 3 apps |
| `GET` | `/api/v1/schemas/discover` | Inspect discovered semantic mappings per app |
| `GET` | `/api/v1/audit` | Query persistent SQLite security & execution audit logs |
| `GET` | `/sandbox/snapshot/{entity_id}` | Inspect raw stored records in PulseCRM, LedgerBill & DeskFlow Support |
| `GET` | `/sandbox/support/form/{entity_id}?ui_version=v1\|v2` | Render DeskFlow Support HTML form (v1 baseline or drifted v2 DOM) |

### Example: Run Reconciliation & HITL Approval (`C-102`)

```bash
curl -X POST http://127.0.0.1:8005/api/v1/sync \
  -H "Content-Type: application/json" \
  -d '{
    "instruction": "Synchronise customer C-102 updated information across CRM, billing and support applications.",
    "entity_id": "C-102",
    "caller_id": "ops-lead-01",
    "caller_role": "ops_operator",
    "ui_version": "v2"
  }'
```

When `status` returns `"awaiting_approval"` with a `thread_id`, approve the sensitive billing update:

```bash
curl -X POST http://127.0.0.1:8005/api/v1/workflows/<thread_id>/approve \
  -H "Content-Type: application/json" \
  -d '{
    "approved": true,
    "approver_id": "fin-mgr-01",
    "approver_role": "finance_approver",
    "comment": "Verified billing street address and enterprise tier update"
  }'
```

---

## Evaluation Methodology & Measured Results

Run the automated evaluation suite cleanly against isolated temporary SQLite databases:

```bash
python -m evaluation.run_eval
```

Actual measured results recorded in [`evaluation/reports/eval_summary.json`](evaluation/reports/eval_summary.json) across **124 total scenarios** and **34 schema field cases**:

| Metric | Target | Measured Result | Status |
| :--- | :---: | :---: | :---: |
| Total Automated Scenarios | >= 100 | **124** | Pass |
| Semantic Field Mapping Accuracy | >= 95% | **100.0% (`1.0`)** (34/34 cases) | Pass |
| Task Execution Success Rate | >= 95% | **100.0% (`1.0`)** | Pass |
| State Synchronisation Accuracy | >= 99% | **100.0% (`1.0`)** | Pass |
| Recovery Success Rate (Transient + Saga Rollback) | >= 90% | **100.0% (`1.0`)** | Pass |
| Self-Healing DOM Drift Success Rate | — | **100.0% (`1.0`)** | Pass |
| Unauthorised Operations Blocked Rate (RBAC + Prompt Injection) | 100% | **100.0% (`1.0`)** | Pass |
| Policy Hybrid RAG Hit Rate | — | **100.0% (`1.0`)** | Pass |

---

## Testing Instructions

Run the complete automated pytest suite (unit, integration, security, and FastAPI/LangGraph end-to-end tests):

```bash
python -m pytest -v
```

Latest verified test run: **7 passed** across:

- `tests/unit/test_schema_mapper_and_rag.py`
- `tests/integration/test_reconciliation_and_mcp.py`
- `tests/security/test_rbac_and_injection.py`
- `tests/e2e/test_sync_hitl_healing_saga_api.py`

Live HTTP server verification confirmed `200 OK` responses on `/health` (`connected_apps=3`, `policy_chunks=6`), `/`, `/sandbox/snapshot/C-102`, and `/sandbox/support/form/C-102?ui_version=v2`.

---

## Security & Governance Controls

- **Role-Based Access Control (RBAC)**: `viewer` callers are denied write sync workflows; billing approvals require `finance_approver` or `admin` roles.
- **Prompt-Injection Firewall**: High-risk instruction patterns attempting to override policies, skip approvals, or exfiltrate secrets are blocked prior to planning and recorded in SQLite audit logs.
- **PII Masking**: Emails and phone numbers present in free-text instructions are redacted into masked forms (`masked_instruction`) before persistence or trace logging.
- **Credential Hygiene**: `.gitignore` excludes `.env`, `*.db`, `*.sqlite*`, and `artifacts/`; no secrets or private datasets are committed.

---

## Engineering Decisions, Trade-Offs & Limitations

- **Deterministic Planner & Local Self-Healing Parser as Default**: By default (`NOVA_LLM_PROVIDER=deterministic_router`), Nova Sync runs without requiring paid external LLM tokens or Playwright Chromium binaries. Trade-off: semantic schema mapping and DOM field recovery rely on synonym/trigram + Hungarian assignment heuristics and HTML form parsing rather than live vision/LLM DOM reasoning until an external model/Playwright runtime is attached.
- **Local SQLite Checkpoints + Temporal Blueprint**: `AsyncSqliteSaver` + `SagaRecoveryCoordinator` give full local durability and compensating rollback with zero daemon dependencies, alongside a ready-to-activate `temporalio` workflow definition (`backend/workflows/temporal_sync_workflow.py`) for clustered production workloads.
- **Evaluation Scope**: The 124-scenario benchmark evaluates deterministic/simulated drift, fault injection, and security cases inside the sandbox suite rather than live third-party SaaS endpoints.

---

## Future Improvements & License

### Planned Enhancements

- Connect live Playwright headless browser adapter in `SelfHealingBrowserAgent` alongside live OpenAI/Gemini/Anthropic SDK callers behind `MultiModelRouter`.
- Activate distributed Temporal worker execution and persistent PostgreSQL/`pgvector` storage in containerized environments.

### License & Attribution

Licensed under the **MIT License** — see [`LICENSE`](LICENSE). Architecture inspired by patterns from LangGraph, Model Context Protocol (`mcp`), Temporal, Browser Use, and Prometheus.
