---
standard_id: DATA-07
title: "Data access must be controlled and appropriate"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: HIGH
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, DEA-03]
reference_ids: [NIST800-53r5-AC-2, NIST800-53r5-AC-6, ISO27002-2022-5.15, ISO27002-2022-5.16, ISO27002-2022-5.18, COBIT2019-APO13, DMBOK2-DS, NISTCSF2-PR.AA, NISTCSF2-PR.DS, ISO27001-2022]
required_fields: [data_assets.classification, data_assets.control_ids]
evidence_types: [Link, ReferenceId]
verification_summary: "If regulated/sensitive, require linked controls and/or access policy evidence"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-07.v1}}
## 1. Standard Statements

- Access controls must be role- or purpose-based and aligned to classification; grants must be documented.
- Access must be reviewed on a defined cadence and revoked when no longer required; reviews must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- SRD-02 — Design with least privilege and clear access boundaries
- DEA-03 — Align data design with sensitivity and risk

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer PII dataset has classification and control_ids linking to an access policy. Access is role-based; quarterly reviews revoke access for departed employees. An auditor can verify that only authorized roles access the data and that handling matches classification.

**Non-Compliant Example:** A sensitive dataset has broad read access. A contractor who left six months ago still has access. No access policy exists. A breach investigation finds that access was never revoked. The organization cannot demonstrate appropriate controls.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

If regulated/sensitive, require linked controls and/or access policy evidence

### Required metadata fields

- `data_assets.classification`
- `data_assets.control_ids`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-AC-2** (NIST) -- AC-2 Account Management -- Account management control covering creation/enable/disable/review of accounts
- **NIST800-53r5-AC-6** (NIST) -- AC-6 Least Privilege -- Least privilege control requiring only authorized access needed to perform tasks; supports role/purpose-based data access.
- **ISO27002-2022-5.15** (ISO) -- Control 5.15 (Access control) -- Access control policy/rules aligned to business/security requirements; supports DATA-07.
- **ISO27002-2022-5.16** (ISO) -- Control 5.16 (Identity management) -- Identity management expectations supporting controlled access; supports DATA-07.
- **ISO27002-2022-5.18** (ISO) -- Control 5.18 (Access rights) -- Provision/review/modify/remove access rights in accordance with access control policy; supports DATA-07.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **DMBOK2-DS** (DAMA) -- Ch. 7 — Data Security -- Defines practices for ensuring data privacy and confidentiality, controlling access, and preventing unauthorized disclosure; supports classification, access control, and retention.
- **NISTCSF2-PR.AA** (NIST) -- PR.AA — Identity Management, Authentication, and Access Control -- Manages identities and credentials; authenticates and controls access based on assessed risk; supports identity, least privilege, MFA, and data access standards.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- DEA-03

#### 5.2.2 Related Standard

DATA-02, INT-03, SEC-01, SEC-02, SEC-11

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
