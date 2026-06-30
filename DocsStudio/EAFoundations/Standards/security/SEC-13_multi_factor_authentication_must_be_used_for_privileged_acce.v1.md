---
standard_id: SEC-13
title: "Multi-factor authentication must be used for privileged access"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, SRD-01]
reference_ids: [NIST800-53r5-IA-2, COBIT2019-DSS05, ITIL4-ISM, NISTCSF2-PR.AA, ISO27001-2022]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Evidence exists for MFA enforcement on privileged/admin access paths"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-13.v1}}
## 1. Standard Statements

- MFA must be enforced for privileged access paths where supported by the platform; enforcement must be documented.
- MFA enforcement must be verified during access reviews and audit cycles; verification must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new privileged access paths are created, MFA is configured or changed, or access reviews verify MFA enforcement.

This standard exists to operationalize the following architectural principles:

- SRD-02 — Design with least privilege and clear access boundaries
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** All administrative access to the customer database, payment API, and identity provider requires MFA. Platform configurations enforce MFA; exceptions are not permitted. Access reviews verify MFA status quarterly. Evidence includes MFA enforcement configuration and access review records confirming MFA for privileged paths.

**Non-Compliant Example:** Database administrators can log in with password only; MFA is optional. A phished credential granted full database access and led to data exfiltration. No MFA enforcement verification exists. Auditors find privileged access paths without MFA and no evidence of enforcement or verification.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new privileged access paths are created; MFA is configured or changed; or access reviews verify MFA enforcement.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence exists for MFA enforcement on privileged/admin access paths

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-IA-2** (NIST) -- IA-2 Identification and Authentication (Organizational Users) -- Specifies identification and authentication requirements for organizational users including mechanisms such as multi-factor authentication; supports MFA requirements for privileged access.
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity, access control, encryption, key management, and security logging.
- **ITIL4-ISM** (ITIL) -- Information Security Management practice -- Protects information needed by the organization to conduct business; supports identity, access control, secrets management, and security logging.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- SRD-01

#### 5.2.2 Related Standard

SEC-01, SEC-02, SEC-07, SEC-14, INT-03

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
