---
standard_id: INT-11
title: "Interfaces should support safe retry and idempotency where appropriate"
domain: "Integration & Interface"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: EA
derived_principles: [SRO-02]
reference_ids: [OWASP-ASVS4-V7, COBIT2019-BAI03, NISTCSF2-PR.IR]
required_fields: []
evidence_types: [Attestation]
verification_summary: "Retry/idempotency strategy documented for critical interfaces"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-11.v1}}
## 1. Standard Statements

- Retry and idempotency behavior must be documented where repeated requests are possible; behavior must be testable.
- Consuming systems must have access to retry and idempotency specifications; contract must specify expectations.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- SRO-02 — Expect failure and design for recovery

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The order submission API accepts an idempotency key. Duplicate requests with the same key return the original response. Retry behavior is documented: exponential backoff, max 3 attempts. A network blip causes a retry; the order is not duplicated. The consumer follows the documented behavior.

**Non-Compliant Example:** An order API has no idempotency. A transient failure causes the client to retry. The order is created twice. The customer is charged twice. Refunds and manual remediation are required. Retry behavior was never documented or designed for safety.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Retry/idempotency strategy documented for critical interfaces

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **OWASP-ASVS4-V7** (OWASP) -- V7 (Error Handling and Logging) -- Implementation guidance for application error handling and logging; supports APP-07 and APP-08.
- **COBIT2019-BAI03** (COBIT) -- BAI03 Managed Solutions Identification and Build -- Manages solution design, development, and testing aligned with requirements and architecture; supports separation of concerns, error handling, and security testing.
- **NISTCSF2-PR.IR** (NIST) -- PR.IR — Technology Infrastructure Resilience -- Manages security architectures to protect asset confidentiality, integrity, and availability and organizational resilience; supports safe failure, recovery, and retry.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRO-02

#### 5.2.2 Related Standard

INT-05, INT-06, APP-07, OPS-03, INT-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
