---
standard_id: DATA-10
title: "Data lineage and traceability must be supported where required"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: DG
derived_principles: [DEA-02, SRD-03]
reference_ids: [BCBS239-P1, BCBS239-P2, ISO42010-2022, ISO8000-61-2016, COBIT2019-APO14, DMBOK2-DG, DMBOK2-MM]
required_fields: [data_assets.lineage_reference]
evidence_types: [Link, ReferenceId]
verification_summary: "Presence check for critical datasets; require lineage artifacts when required"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-10.v1}}
## 1. Standard Statements

- Lineage must be documented for critical data assets and support audit, investigation, and impact analysis.
- Lineage documentation must be maintained when data flows change and accessible to authorized stakeholders.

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

**Compliant Example:** The regulatory reporting dataset has lineage_reference to a lineage tool. The lineage shows source systems, transformations, and dependencies. An auditor traces a reported figure to its source. A schema change triggers impact analysis across the lineage.

**Non-Compliant Example:** A critical report aggregates data from multiple systems. No lineage exists. When the report is questioned, the team cannot trace the numbers. A source system change breaks the report; impact was not assessed because lineage was undocumented.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence check for critical datasets; require lineage artifacts when required

### Required metadata fields

- `data_assets.lineage_reference`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **BCBS239-P1** (BCBS) -- Principle 1 (Governance) -- Governance principle emphasizing strong governance over risk data aggregation/reporting; supports ownership/stewardship and traceability expectations.
- **BCBS239-P2** (BCBS) -- Principle 2 (Data architecture and IT infrastructure) -- Requires data architecture/IT infrastructure that supports aggregation/reporting in normal and stress conditions; supports authoritative sources
- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **ISO8000-61-2016** (ISO) -- ISO 8000-61:2016 -- Defines process reference model for data quality management; supports authoritative sources
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **DMBOK2-DG** (DAMA) -- Ch. 3 — Data Governance -- Defines data governance activities including data ownership, stewardship, policies, and standards; the authoritative guide for establishing data accountability.
- **DMBOK2-MM** (DAMA) -- Ch. 12 — Metadata Management -- Defines practices for managing metadata to support data understanding and governance; supports data lineage, definitions, stewardship, and discoverability.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-02
- SRD-03

#### 5.2.2 Related Standard

DATA-03, DATA-04, DATA-06, DATA-11, INT-08

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
