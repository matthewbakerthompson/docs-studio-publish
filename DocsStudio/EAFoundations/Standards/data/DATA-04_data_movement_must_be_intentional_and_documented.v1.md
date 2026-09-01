---
standard_id: DATA-04
title: "Data movement must be intentional and documented"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
is_key_control: false
severity: MEDIUM
status: Active
version: v1.0
owner: DG
derived_principles: [DEA-02, SRD-03]
reference_ids: [BCBS239-P2, ISO42010-2022, COBIT2019-APO14, DMBOK2-DA, DMBOK2-DII]
required_fields: [data_assets.lineage_reference]
evidence_types: [Link, Attestation]
verification_summary: "Evidence of documented movement/replication when applicable"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-04.v1}}
## 1. Standard Statements

- Data flows must be documented with source, destination, purpose, and frequency; ad hoc replication is prohibited.
- Movement changes must be approved by data owners and reflected in lineage documentation.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-02 — Ensure data is understandable, discoverable, and traceable
- SRD-03 — Make risk explicit and understandable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** A nightly ETL from the ERP to the data warehouse is documented with lineage_reference. The flow is in the data catalog with source, target, transformation logic, and justification. An auditor can trace a report field back to its origin. A schema change triggers documented impact assessment.

**Non-Compliant Example:** A developer copies a production table to a test environment via an ad hoc script. No lineage is recorded. The copy contains PII. When retention is audited, the copy is undiscoverable. The movement violates data governance and retention expectations.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence of documented movement/replication when applicable

### Required metadata fields

- `data_assets.lineage_reference`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **BCBS239-P2** (BCBS) -- Principle 2 (Data architecture and IT infrastructure) -- Requires data architecture/IT infrastructure that supports aggregation/reporting in normal and stress conditions; supports authoritative sources
- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **DMBOK2-DA** (DAMA) -- Ch. 4 — Data Architecture -- Defines data architecture as the structure of data assets within an organization; supports authoritative sources, data flow, and integration design.
- **DMBOK2-DII** (DAMA) -- Ch. 8 — Data Integration and Interoperability -- Defines practices for moving and consolidating data across systems; supports intentional data movement, interface contracts, and integration inventory.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-02
- SRD-03

#### 5.2.2 Related Standard

DATA-02, DATA-03, DATA-07, INT-01, INT-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
