---
standard_id: DATA-08
title: "Data retention and disposal must be managed"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
is_key_control: false
severity: HIGH
status: Active
version: v1.0
owner: DG
derived_principles: [DEA-04, SRD-01]
reference_ids: [ISO15489-1-2016, ISO27002-2022-8.10, NIST800-53r5-MP-6, COBIT2019-APO14, DMBOK2-DS, DMBOK2-DCM, NISTCSF2-PR.DS]
required_fields: [data_assets.governance_policy_ids]
evidence_types: [Link, ReferenceId]
verification_summary: "For regulated datasets, require retention/disposal policy reference"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-08.v1}}
## 1. Standard Statements

- Retention periods and disposal procedures must be documented and aligned with legal, regulatory, and business requirements.
- Disposal must be executed per schedule; retention beyond defined periods requires documented justification.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-04 — Design for responsible data use over time
- SRD-01 — Address security and risk early

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The transaction records dataset has governance_policy_ids linking to a retention policy (7 years for regulatory). Disposal procedures are documented and executed on schedule. An auditor can verify compliance with retention requirements. Expired data is purged according to policy.

**Non-Compliant Example:** Customer data is retained indefinitely with no disposal process. A regulator requests deletion of data past retention. The organization cannot purge it because no retention policy exists and disposal is not automated. The finding triggers remediation and potential fines.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

For regulated datasets, require retention/disposal policy reference

### Required metadata fields

- `data_assets.governance_policy_ids`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO15489-1-2016** (ISO) -- ISO 15489-1:2016 -- Records management principles covering retention/disposition responsibilities; supports DATA-08.
- **ISO27002-2022-8.10** (ISO) -- Control 8.10 (Information deletion) -- Deletion/disposal expectations; supports DATA-08 and APP-09.
- **NIST800-53r5-MP-6** (NIST) -- MP-6 Media Sanitization -- Requires sanitizing media prior to disposal/reuse using techniques commensurate with classification; supports retention/disposal hygiene.
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **DMBOK2-DS** (DAMA) -- Ch. 7 — Data Security -- Defines practices for ensuring data privacy and confidentiality, controlling access, and preventing unauthorized disclosure; supports classification, access control, and retention.
- **DMBOK2-DCM** (DAMA) -- Ch. 9 — Document and Content Management -- Defines practices for managing the lifecycle of documents, records, and unstructured content; supports retention, evidence, versioning, and discoverability.
- **NISTCSF2-PR.DS** (NIST) -- PR.DS — Data Security -- Manages data consistent with risk strategy to protect confidentiality, integrity, and availability; supports classification, encryption, transit protection, and DLP.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-04
- SRD-01

#### 5.2.2 Related Standard

DATA-02, APP-09, VEND-09, SEC-11, GOV-04

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
