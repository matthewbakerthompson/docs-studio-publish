---
standard_id: APP-07
title: "Applications must handle errors and failures predictably"
domain: "Application Architecture"
togaf_domain: "Application Architecture"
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
verification_summary: "Require documented error handling for critical systems/interfaces"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.app-07.v1}}
## 1. Standard Statements

- Error handling approach must be documented for critical systems and interfaces; failures must not leak sensitive data.
- Circuit breakers, timeouts, or equivalent controls must be in place to prevent cascading failures across dependencies.

## 2. Purpose

### 2.1 Understanding This Standard

Application Architecture standards establish expectations for how applications are designed, owned, and managed within the enterprise portfolio.

Teams encounter this standard when new applications are built, existing applications add integrations, or error handling is modified.

This standard exists to operationalize the following architectural principles:

- SRO-02 — Expect failure and design for recovery
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment service returns structured error codes (e.g., INVALID_CARD, INSUFFICIENT_FUNDS) without exposing internal details. Downstream systems handle retries and user-facing messages appropriately. A database failure triggers a circuit breaker and graceful degradation rather than cascading timeouts.

**Non-Compliant Example:** An API returns raw SQL errors to callers. A stack trace exposes internal paths and schema. A downstream timeout causes the entire request chain to hang. Failures propagate unpredictably across systems.

## 3. Applicability

This standard applies to all applications, especially those with critical interfaces or external integrations. It applies when: new applications are built; existing applications add integrations; or error handling is modified. Compliance is assessed during architecture review and permitting for critical systems.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Require documented error handling for critical systems/interfaces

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

APP-05, APP-08, INT-05, OPS-03, OPS-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
