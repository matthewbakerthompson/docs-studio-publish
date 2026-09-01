---
standard_id: DATA-02
title: "Data must be classified and handled appropriately"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
is_key_control: true
severity: HIGH
status: Active
version: v1.0
owner: DG
derived_principles: [DEA-03, SRD-01]
reference_ids: [ISO27002-2022-5.12, ISO27002-2022-5.13, NIST800-60v1r1, COBIT2019-APO14, COBIT2019-APO13, DMBOK2-DG, DMBOK2-DS, NISTCSF2-PR.DS, ISO27001-2022]
required_fields: [data_assets.classification, data_assets.pii_flag, interfaces.data_classification]
evidence_types: [ReferenceId, Link]
verification_summary: "If pii_flag=Yes then classification != Public; require interface classification when applicable"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-02.v1}}
## 1. Standard Statements

- Classification must be recorded in the data catalog; handling controls must be documented per classification tier.
- Classification and handling rules must be reviewed when regulatory or risk context changes.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-03 — Align data design with sensitivity and risk
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** Customer PII is classified Confidential with pii_flag=Yes. Access controls, encryption, and audit logging align with the classification. The interface carrying the data declares data_classification. A regulator can verify that handling matches the sensitivity.

**Non-Compliant Example:** A reporting table contains customer identifiers but is classified Public. No PII flag is set. The data is exposed in a dashboard with broad access. A breach triggers regulatory scrutiny because handling did not match sensitivity.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

If pii_flag=Yes then classification != Public; require interface classification when applicable

### Required metadata fields

- `data_assets.classification`
- `data_assets.pii_flag`
- `interfaces.data_classification`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-5.12** (ISO) -- Control 5.12 (Classification of information) -- Requires classifying information based on business and security needs; supports DATA-02.
- **ISO27002-2022-5.13** (ISO) -- Control 5.13 (Labelling of information) -- Requires labeling procedures aligned to classification scheme; supports DATA-02.
- **NIST800-60v1r1** (NIST) -- NIST SP 800-60 v1r1 -- Impact-based categorization approach that supports classification schemes and handling requirements.
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **DMBOK2-DG** (DAMA) -- Ch. 3 — Data Governance -- Defines data governance activities including data ownership, stewardship, policies, and standards; the authoritative guide for establishing data accountability.
- **DMBOK2-DS** (DAMA) -- Ch. 7 — Data Security -- Defines practices for ensuring data privacy and confidentiality, controlling access, and preventing unauthorized disclosure; supports classification, access control, and retention.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-03
- SRD-01

#### 5.2.2 Related Standard

DATA-07, DATA-08, INT-03, SEC-06, SEC-11

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
