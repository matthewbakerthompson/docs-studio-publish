---
standard_id: SEC-10
title: "Secrets must be centrally managed and rotated for critical systems"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: false
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, SRO-04]
reference_ids: [NIST800-53r5-IA-5, ISO27002-2022-8.9, COBIT2019-DSS05, NISTCSF2-PR.AA]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Secrets management approach exists for critical tiers"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-10.v1}}
## 1. Standard Statements

- Secrets for critical systems must be centrally managed; rotation must occur per defined schedule commensurate with risk.
- Rotation schedules and access logs must be auditable; logs must be retained per retention policy.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new critical systems are deployed, secrets management is implemented or changed, or tation schedules are established or updated.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- SRO-04 — Prefer automation over manual intervention

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer database and payment API use a central secrets vault; credentials are rotated every 90 days for critical tiers. Rotation events and access logs are retained for audit. A departed contractor's access was automatically revoked when their identity was disabled; no manual credential rotation was needed. Evidence includes vault configuration and rotation audit logs.

**Non-Compliant Example:** A critical billing system uses credentials stored in a config management tool; rotation has not occurred in 2 years. A former admin's access was never revoked. No central secrets management exists; rotation is manual and inconsistently applied. Auditors find no evidence of central management or rotation for critical systems.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new critical systems are deployed; secrets management is implemented or changed; or rotation schedules are established or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Secrets management approach exists for critical tiers

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-IA-5** (NIST) -- IA-5 Authenticator Management -- Defines requirements for managing authenticators (initialization
- **ISO27002-2022-8.9** (ISO) -- Control 8.9 (Configuration management) -- Configuration management expectations; supports APP-04.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity, access control, encryption, key management, and security logging.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- SRO-04

#### 5.2.2 Related Standard

SEC-03, APP-04, PLAT-10, SEC-01, SEC-12

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
