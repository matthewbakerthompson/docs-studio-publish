---
standard_id: INT-05
title: "Interfaces must be designed for safe failure modes"
domain: "Integration & Interface"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-02, SRD-03]
reference_ids: [NIST800-53r5-SI-11, OWASP-ASVS4-V7, COBIT2019-BAI03, NISTCSF2-PR.IR]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Documented retry/timeout/error behavior for critical integrations"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-05.v1}}
## 1. Standard Statements

- Failure behavior must be documented for critical interfaces; failures must not leak sensitive data or cascade.
- Safe failure controls (timeouts, circuit breakers) must be implemented and tested for high-impact integrations.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- SRO-02 — Expect failure and design for recovery
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The order sync integration has documented retry (exponential backoff, max 3), timeout (30s), and error handling (no PII in error messages). Tests verify failure behavior. When the upstream service is down, the integration degrades gracefully without cascading.

**Non-Compliant Example:** An integration retries indefinitely with no backoff. A downstream outage causes a thundering herd. Error messages include stack traces with connection strings. A partial failure corrupts state because retries are not idempotent.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Documented retry/timeout/error behavior for critical integrations

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-SI-11** (NIST) -- SI-11 Error Handling -- Requires error messages that enable corrective action without leaking exploitable information; supports predictable and safe error handling.
- **OWASP-ASVS4-V7** (OWASP) -- V7 (Error Handling and Logging) -- Implementation guidance for application error handling and logging; supports APP-07 and APP-08.
- **COBIT2019-BAI03** (COBIT) -- BAI03 Managed Solutions Identification and Build -- Manages solution design, development, and testing aligned with requirements and architecture; supports separation of concerns, error handling, and security testing.
- **NISTCSF2-PR.IR** (NIST) -- PR.IR — Technology Infrastructure Resilience -- Manages security architectures to protect asset confidentiality, integrity, and availability and organizational resilience; supports safe failure, recovery, and retry.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-02
- SRD-03

#### 5.2.2 Related Standard

APP-07, INT-06, INT-11, OPS-03, OPS-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
