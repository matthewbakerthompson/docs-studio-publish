---
standard_id: SEC-01
title: "Identity and authentication must be defined for access paths"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, SRD-01]
reference_ids: [ISO27002-2022-5.16, NIST800-53r5-IA-5, COBIT2019-DSS05, COBIT2019-APO13, ITIL4-ISM, NISTCSF2-PR.AA, ISO27001-2022]
required_fields: [interfaces.auth_method]
evidence_types: [None]
verification_summary: "Presence checks; optional constraints by classification"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-01.v1}}
## 1. Standard Statements

- Authentication mechanism must be documented for each access path; mechanism must be appropriate to risk.
- Authentication methods must be reviewed when access paths or risk profiles change; review must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new access paths are created, risk profiles change, or security controls are modified.

This standard exists to operationalize the following architectural principles:

- SRD-02 — Design with least privilege and clear access boundaries
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer API declares OAuth2 with MFA for privileged operations. The internal admin interface declares SSO with role-based access. The integration catalog records `auth_method` for each interface. When a new high-sensitivity data flow is added, authentication is reviewed and upgraded before go-live.

**Non-Compliant Example:** An internal API has no declared authentication; it relies on network isolation. When the network boundary changes, the API becomes accessible without authentication. The interface record has no `auth_method`; there is no trigger to review authentication when the risk profile changes.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new access paths are created; risk profiles change; or security controls are modified.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence checks; optional constraints by classification

### Required metadata fields

- `interfaces.auth_method`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.16** (ISO) -- Control 5.16 (Identity management) -- Identity management expectations supporting controlled access; supports DATA-07.
- **NIST800-53r5-IA-5** (NIST) -- IA-5 Authenticator Management -- Defines requirements for managing authenticators (initialization
- **COBIT2019-DSS05** (COBIT) -- DSS05 Managed Security Services -- Protects enterprise information assets to maintain acceptable risk levels; supports identity, access control, encryption, key management, and security logging.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **ITIL4-ISM** (ITIL) -- Information Security Management practice -- Protects information needed by the organization to conduct business; supports identity, access control, secrets management, and security logging.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- SRD-01

#### 5.2.2 Related Standard

SEC-02, SEC-03, SEC-13, SEC-14, INT-03

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
