# Enterprise Cross-Application Billing Governance Policy

Sensitive mutations in LedgerBill (`billing`)—specifically `addr_line1`, `zip_code`, `municipality`, `nation` (billing address fields) and `plan_level` (subscription tier upgrades or downgrades)—must pass a mandatory Human-in-the-Loop (HITL) approval gate from a `finance_approver` or `admin` role prior to ledger persistence.

## Source-of-Truth Conflict Policy

When PulseCRM (`crm`) and LedgerBill (`billing`) disagree on `subscription_tier` (`tier_code` vs `plan_level`), flag a cross-application conflict and hold automated billing updates until explicit human sign-off confirms the contract tier.
