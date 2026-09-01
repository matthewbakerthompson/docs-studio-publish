---
standard_id: DATA-03
title: "Authoritative sources of data must be identified"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: DG
derived_principles: [DEA-01, SRC-03]
reference_ids: [BCBS239-P2, ISO8000-61-2016, COBIT2019-APO14, DMBOK2-DG, DMBOK2-DA, DMBOK2-RDM]
required_fields: [data_assets.source_of_truth]
evidence_types: [None]
verification_summary: "Presence check for source_of_truth on key data assets"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-03.v1}}
## 1. Standard Statements

- Authoritative sources must be recorded in the data catalog for key data elements.
- Overrides by downstream systems must be documented with justification and approved by data owners.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-01 — Treat data as a shared enterprise asset
- SRC-03 — Favor consistent approaches across the enterprise

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer master is designated the authoritative source for customer identifiers. The data catalog records source_of_truth. Downstream systems reference it; a CRM sync documents why it holds a cached copy. A data quality issue is traced to the source for remediation.

**Non-Compliant Example:** Customer data exists in the CRM, billing system, and a data warehouse with no designated source. Each system has different values. A regulatory report requires customer counts; the numbers do not reconcile. No single source can be trusted.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence check for source_of_truth on key data assets

### Required metadata fields

- `data_assets.source_of_truth`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **BCBS239-P2** (BCBS) -- Principle 2 (Data architecture and IT infrastructure) -- Requires data architecture/IT infrastructure that supports aggregation/reporting in normal and stress conditions; supports authoritative sources
- **ISO8000-61-2016** (ISO) -- ISO 8000-61:2016 -- Defines process reference model for data quality management; supports authoritative sources
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **DMBOK2-DG** (DAMA) -- Ch. 3 — Data Governance -- Defines data governance activities including data ownership, stewardship, policies, and standards; the authoritative guide for establishing data accountability.
- **DMBOK2-DA** (DAMA) -- Ch. 4 — Data Architecture -- Defines data architecture as the structure of data assets within an organization; supports authoritative sources, data flow, and integration design.
- **DMBOK2-RDM** (DAMA) -- Ch. 10 — Reference and Master Data Management -- Defines practices for managing shared data to reduce redundancy and ensure consistency; supports authoritative sources, duplication management, and data definitions.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-01
- SRC-03

#### 5.2.2 Related Standard

DATA-01, DATA-04, DATA-05, DATA-06, DATA-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
