---
standard_id: INT-04
title: "Interfaces must protect data in transit"
domain: "Integration & Interface"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, DEA-03]
reference_ids: [NIST800-53r5-SC-8, NIST800-53r5-SC-13, COBIT2019-APO13, NISTCSF2-PR.DS, ISO27001-2022]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Evidence-based encryption-in-transit approach for sensitive integrations"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-04.v1}}
## 1. Standard Statements

- Encryption must be applied in transit commensurate with payload classification; controls must be documented.
- Encryption standards and key management must align with data classification; compliance must be verifiable.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- DEA-03 — Align data design with sensitivity and risk

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API uses TLS 1.3 for all traffic. The integration catalog documents the encryption approach. A compliance audit verifies that PII and payment data are protected in transit. Certificate rotation is documented.

**Non-Compliant Example:** An internal API transmits customer data over HTTP. A network tap captures credentials. The breach is discovered during a penetration test. The interface had no encryption-in-transit; remediation requires code and deployment changes.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence-based encryption-in-transit approach for sensitive integrations

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-SC-8** (NIST) -- SC-8 Transmission Confidentiality and Integrity -- Requires protecting confidentiality/integrity of information in transit; supports interface encryption-in-transit standards.
- **NIST800-53r5-SC-13** (NIST) -- SC-13 Cryptographic Protection -- Requires employing cryptographic mechanisms to prevent unauthorized disclosure/modification; supports encryption standards.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- DEA-03

#### 5.2.2 Related Standard

INT-03, INT-09, SEC-12, PLAT-04, INT-13

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
