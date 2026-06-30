---
standard_id: INT-09
title: "Interfaces must minimize data exposure"
domain: "Integration & Interface"
togaf_domain: "Application Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-02, DEA-03]
reference_ids: [NIST800-53r5-AC-6, ISO27002-2022-5.12, COBIT2019-APO13, NISTCSF2-PR.DS, ISO27001-2022]
required_fields: [interfaces.data_classification]
evidence_types: [Attestation, Link]
verification_summary: "Sensitive payloads have justification and minimization approach documented"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.int-09.v1}}
## 1. Standard Statements

- Data elements exposed through interfaces must be justified by business purpose; excess exposure must be documented and approved.
- Interface payloads must be reviewed when changes occur; minimization decisions must be recorded.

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

**Compliant Example:** The CRM sync returns only the customer fields needed for the target system (name, email, status). A justification documents why each field is required. SSN is never transmitted; the interface uses a token instead. A data minimization review confirms compliance.

**Non-Compliant Example:** An API returns the full customer record including SSN, payment history, and internal notes. The consuming system needs only name and email. A breach of the consumer exposes the full dataset. Over-exposure was never assessed or minimized.

## 3. Applicability

This standard applies to all interfaces and integrations. It applies when: new interfaces are created; existing interfaces are modified; or integration records are updated. Compliance is required at intake for interface changes.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Sensitive payloads have justification and minimization approach documented

### Required metadata fields

- `interfaces.data_classification`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **NIST800-53r5-AC-6** (NIST) -- AC-6 Least Privilege -- Least privilege control requiring only authorized access needed to perform tasks; supports role/purpose-based data access.
- **ISO27002-2022-5.12** (ISO) -- Control 5.12 (Classification of information) -- Requires classifying information based on business and security needs; supports DATA-02.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-02
- DEA-03

#### 5.2.2 Related Standard

DATA-02, DATA-07, SEC-06, INT-03, INT-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
