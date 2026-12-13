# Cross-Application Recovery, Idempotency & Self-Healing Standard

All mutating REST API and MCP connector calls must pass deterministic `idempotency_key` identifiers to avoid duplicate writes across exponential-backoff retries on transient HTTP 503 failures.

## Saga Compensating Rollbacks

Before mutating any record across CRM, Billing, or Support, capture the pre-mutation snapshot (`before_image`). If a downstream non-recoverable error (`HTTP 500`) occurs mid-workflow, execute compensating rollback updates in reverse step order to restore cross-application consistency.

## Self-Healing Browser Forms

When DeskFlow Support HTML form field selectors drift between UI versions (`v1` to `v2`), parse live `<input>` names, labels, and `data-semantic-hint` attributes, invoke semantic field mapping, cache the healed selector, and log a `HEALED` status trace.
