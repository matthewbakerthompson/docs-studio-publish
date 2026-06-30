---
standard_id: SEC-06
title: "Data leakage prevention controls must exist for regulated flows"
domain: "Security & Risk Architecture"
togaf_domain: "Technology Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: InfoSec
derived_principles: [SRD-01, DEA-03]
reference_ids: [ISO27002-2022-8.12, COBIT2019-APO13, DMBOK2-DS, NISTCSF2-PR.DS, ISO27001-2022]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "DLP/egress policy evidence exists for regulated flows"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.sec-06.v1}}
## 1. Standard Statements

- DLP or egress controls must be implemented for regulated data flows; controls must be documented and appropriate to risk.
- DLP rules must be reviewed on a defined cadence to reflect classification or regulatory changes; review must be evidenced.

## 2. Purpose

### 2.1 Understanding This Standard

Security & Risk Architecture standards establish expectations for identity, access, and security controls.

Teams encounter this standard when new regulated data flows are created, data classification or regulatory requirements change, or DLP rules are established or updated.

This standard exists to operationalize the following architectural principles:

- SRD-01 — Address security and risk early
- DEA-03 — Align data design with sensitivity and risk

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer database exports PII through a controlled pipeline; DLP rules block unapproved egress channels and alert on anomalous bulk exports. Rules were reviewed last quarter when a new data classification was introduced. Evidence includes DLP policy documentation and rule review records for regulated flows.

**Non-Compliant Example:** A billing system allows unrestricted export of payment data to CSV; no DLP controls exist. An employee exported 50,000 records to a personal device before departing. Regulatory audit finds no DLP or egress policy for regulated flows. DLP rules have not been reviewed in two years despite classification changes.

## 3. Applicability

This standard applies to access paths, interfaces, and systems handling sensitive data. It applies when: new regulated data flows are created; data classification or regulatory requirements change; or DLP rules are established or updated.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

DLP/egress policy evidence exists for regulated flows

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO27002-2022-8.12** (ISO) -- Control 8.12 (Data leakage prevention) -- Controls to prevent unauthorized access/transmission/extraction of information; supports DLP/egress guardrails.
- **COBIT2019-APO13** (COBIT) -- APO13 Managed Security -- Defines, operates, and monitors an information security management system; supports classification, access control, DLP, and encryption governance.
- **DMBOK2-DS** (DAMA) -- Ch. 7 — Data Security -- Defines practices for ensuring data privacy and confidentiality, controlling access, and preventing unauthorized disclosure; supports classification, access control, and retention.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.
- **ISO27001-2022** (ISO) -- ISO/IEC 27001:2022 (ISMS) -- Requirements for establishing, implementing, maintaining, and continually improving an ISMS; the overarching framework for information security governance.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRD-01
- DEA-03

#### 5.2.2 Related Standard

DATA-02, DATA-07, INT-09, SEC-11, PLAT-07

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
