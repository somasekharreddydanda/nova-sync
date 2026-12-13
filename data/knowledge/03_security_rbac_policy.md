# Security, RBAC & Audit Logging Policy

Callers assigned the `viewer` role are strictly restricted to read-only schema discovery and reconciliation previews; any write workflow request from a `viewer` must be blocked immediately before agent execution. All execution logs and prompt traces must mask email addresses, phone numbers, card PANs, and API secrets.
