---
standard_id: DATA-05
title: "Data duplication must be minimized and understood"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: DG
derived_principles: [SRC-01, DEA-04]
reference_ids: [ISO8000-61-2016, BCBS239-P2, COBIT2019-APO14, DMBOK2-DA, DMBOK2-DQ, DMBOK2-RDM]
required_fields: [data_assets.source_of_truth, data_assets.lineage_reference]
evidence_types: [Link, Attestation]
verification_summary: "If duplication declared, require documented sync/reconciliation ownership"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-05.v1}}
## 1. Standard Statements

- Duplication must be justified and documented; sync and reconciliation responsibilities must be assigned.
- Duplicate instances must be inventoried with clear ownership and refresh cadence.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- SRC-01 — Prefer simplicity over unnecessary complexity
- DEA-04 — Design for responsible data use over time

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A read replica of the customer database is documented with source_of_truth and lineage_reference. The Data Platform team owns sync and reconciliation. The catalog shows why the replica exists and who maintains consistency. A schema change triggers documented impact assessment.

**Non-Compliant Example:** Customer data is copied to multiple systems for reporting and analytics. No source of truth is designated. Sync logic is undocumented. When a data quality issue is found, no one knows which copy is correct. Retention and disposal cannot be applied consistently.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

If duplication declared, require documented sync/reconciliation ownership

### Required metadata fields

- `data_assets.source_of_truth`
- `data_assets.lineage_reference`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO8000-61-2016** (ISO) -- ISO 8000-61:2016 -- Defines process reference model for data quality management; supports authoritative sources
- **BCBS239-P2** (BCBS) -- Principle 2 (Data architecture and IT infrastructure) -- Requires data architecture/IT infrastructure that supports aggregation/reporting in normal and stress conditions; supports authoritative sources
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **DMBOK2-DA** (DAMA) -- Ch. 4 — Data Architecture -- Defines data architecture as the structure of data assets within an organization; supports authoritative sources, data flow, and integration design.
- **DMBOK2-DQ** (DAMA) -- Ch. 13 — Data Quality -- Defines data quality management practices including measurement, monitoring, and improvement; supports quality expectations and duplication management.
- **DMBOK2-RDM** (DAMA) -- Ch. 10 — Reference and Master Data Management -- Defines practices for managing shared data to reduce redundancy and ensure consistency; supports authoritative sources, duplication management, and data definitions.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- SRC-01
- DEA-04

#### 5.2.2 Related Standard

DATA-03, DATA-04, DATA-06, DATA-10, DATA-11

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
