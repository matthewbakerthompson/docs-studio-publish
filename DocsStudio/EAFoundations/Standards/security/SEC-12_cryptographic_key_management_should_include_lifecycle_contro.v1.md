---
standard_id: SEC-12
title: "Cryptographic key management should include lifecycle controls"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, DEA-03]
reference_ids: [NIST800-53r5-SC-13, ISO27002-2022-8.24, COBIT2019-DSS05, NISTCSF2-PR.PS]
required_fields: []
evidence_types: [Attestation, Link]
verification_summary: "Key lifecycle controls documented for sensitive workloads"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-12.v1}}
## 1. Standard Statements

- Key lifecycle controls (generation, storage, rotation, revocation, access) must be documented and followed for sensitive assets.
- Key rotation and revocation events must be logged and auditable; logs must be retained per retention policy.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new encryption is implemented for sensitive data, key management procedures are established or changed, or key rotation or revocation is performed.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
 - DEA-03 — Align data design with sensitivity and risk

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The payment API uses a managed key service with documented lifecycle: generation in HSM, access restricted to authorized services, annual rotation, revocation procedure. Rotation and revocation events are logged and retained for 7 years. Evidence includes key lifecycle documentation for the encryption workload.

**Non-Compliant Example:** A customer database uses encryption keys stored in a config file; no rotation has occurred. A key compromise would require full re-encryption with no documented procedure. Key access is not restricted or logged. Auditors find no evidence of key lifecycle controls for sensitive workloads.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new encryption is implemented for sensitive data; key management procedures are established or changed; or key rotation or revocation is performed.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Key lifecycle controls documented for sensitive workloads

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-SC-13** (NIST) -- SC-13 Cryptographic Protection -- Requires employing cryptographic mechanisms to prevent unauthorized disclosure/modification; supports encryption standards.
- **ISO27002-2022-8.24** (ISO) -- Control 8.24 (Use of cryptography) -- Cryptography guidance to protect confidentiality/integrity; supports encryption standards.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity, access control, encryption, key management, and security logging.
- **NISTCSF2-PR.PS** (NIST) -- PR.PS — Platform Security -- Manages hardware, software, and services of physical and virtual platforms consistent with risk strategy; supports configuration, baselines, segmentation, and key management.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- DEA-03

#### 5.2.2 Related Standard

PLAT-10, PLAT-04, INT-04, SEC-03, SEC-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
