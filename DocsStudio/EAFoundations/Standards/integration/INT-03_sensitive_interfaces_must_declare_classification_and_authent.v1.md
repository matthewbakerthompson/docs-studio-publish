---
standard_id: INT-03
title: "Sensitive interfaces must declare classification and authentication"
domain: "Integration & Interface"
togaf_domain: "Application Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, DEA-03]
reference_ids: [ISO27002-2022-5.12, ISO27002-2022-5.15, NIST800-53r5-AC-6, COBIT2019-APO13, NISTCSF2-PR.DS, NISTCSF2-PR.AA, ISO27001-2022]
required_fields: [interfaces.data_classification, interfaces.auth_method]
evidence_types: [None]
verification_summary: "Presence checks; optional constraints by classification"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-03.v1}}
## 1. Standard Statements

- Data classification and authentication method must be declared in the interface catalog for each interface.
- Sensitive interfaces must use approved authentication and encryption; controls must be verified during review.

## 2. Purpose

### 2.1 Understanding This Standard

Integration & Interface standards establish expectations for how interfaces are inventoried, secured, and managed.

Teams encounter this standard when new interfaces are created, existing interfaces are modified, or integration records are updated.

This standard exists to operationalize the following architectural principles:

- SRD-02 — Design with least privilege and clear access boundaries
- DEA-03 — Align data design with sensitivity and risk

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer data sync interface declares data_classification Confidential and auth_method OAuth2+MFA. Security review confirms controls match sensitivity. A new interface carrying Public data receives lighter constraints. The catalog drives consistent control selection.

**Non-Compliant Example:** An interface carries PII but has no classification or auth declared. A security scan cannot assess it. The interface is deployed with weak authentication. A breach investigation finds the interface was never reviewed because it lacked catalog metadata.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence checks; optional constraints by classification

### Required metadata fields

- `interfaces.data_classification`
- `interfaces.auth_method`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.12** (ISO) -- Control 5.12 (Classification of information) -- Requires classifying information based on business and security needs; supports DATA-02.
- **ISO27002-2022-5.15** (ISO) -- Control 5.15 (Access control) -- Access control policy/rules aligned to business/security requirements; supports DATA-07.
- **NIST800-53r5-AC-6** (NIST) -- AC-6 Least Privilege -- Least privilege control requiring only authorized access needed to perform tasks; supports role/purpose-based data access.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- DEA-03

#### 5.2.2 Related Standard

DATA-02, DATA-07, INT-04, SEC-01, SEC-14

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
