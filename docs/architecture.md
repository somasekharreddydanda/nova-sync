# NOVA SYNC — Enterprise System Architecture

```mermaid
flowchart TB
    UI[Dashboard UI / Natural-Language Instruction] --> API[FastAPI Orchestration API]
    API --> SEC[Security & RBAC + Prompt-Injection Firewall + PII Masker]
    SEC -->|Blocked| AUD[(Immutable Audit Log)]
    SEC -->|Authorized| PLAN[Planner Agent + Policy Hybrid RAG]
    PLAN --> MAP[Semantic Schema Mapper - Hungarian Assignment]
    MAP --> REC[Desired-State Reconciliation Engine]
    REC --> LG[LangGraph StateGraph + AsyncSqliteSaver]
    LG --> CRM[PulseCRM REST/MCP Agent]
    LG --> SUP[DeskFlow Support Self-Healing Browser Agent]
    LG --> BIL[LedgerBill Agent]
    BIL -->|Sensitive Address/Tier Change| HITL{HITL Approval Gate}
    SUP -->|Fatal Failure| SAGA[Saga Compensating Rollback]
    HITL -->|Approved| VER[Verifier Agent: Cross-App Consistency Check]
    VER --> AUD
    API --> PROM[Prometheus /metrics & OpenTelemetry Spans]
```
