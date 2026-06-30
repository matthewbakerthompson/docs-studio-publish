---
standard_id: DATA-01
title: "Data ownership and stewardship must be defined"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 1"
fast_path_gate: true
severity: HIGH
status: Active
version: v1.0
owner: DG
derived_principles: [DEA-01, DEA-02]
reference_ids: [BCBS239-P1, BCBS239-P2, ISO42010-2022, COBIT2019-APO14, DMBOK2-DG, DMBOK2-MM, NISTCSF2-GV.RR, NISTCSF2-ID.AM]
required_fields: [data_assets.data_owner_org_id, data_assets.data_steward_org_id]
evidence_types: [None]
verification_summary: "Presence checks on owner/steward fields"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-01.v1}}
## 1. Standard Statements

- `data_owner_org_id` and `data_steward_org_id` must be populated in the data catalog for every data asset.
- Owner and steward metadata must be discoverable and updated when responsibilities change.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-01 — Treat data as a shared enterprise asset
- DEA-02 — Ensure data is understandable, discoverable, and traceable

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer master data asset has a documented owner (Customer Data team) and steward (Data Governance team) in the data catalog. Both are discoverable via the org directory. When a classification request or retention question arises, there is no ambiguity about who decides.

**Non-Compliant Example:** A legacy reporting table has been in use for years with no owner or steward. When a data quality issue is discovered, no one knows who to escalate to. Retention decisions are deferred. The table is excluded from governance audits because it lacks accountability.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Presence checks on owner/steward fields

### Required metadata fields

- `data_assets.data_owner_org_id`
- `data_assets.data_steward_org_id`

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **BCBS239-P1** (BCBS) -- Principle 1 (Governance) -- Governance principle emphasizing strong governance over risk data aggregation/reporting; supports ownership/stewardship and traceability expectations.
- **BCBS239-P2** (BCBS) -- Principle 2 (Data architecture and IT infrastructure) -- Requires data architecture/IT infrastructure that supports aggregation/reporting in normal and stress conditions; supports authoritative sources
- **ISO42010-2022** (ISO) -- ISO/IEC/IEEE 42010:2022 -- Defines architecture description concepts (stakeholders/concerns/viewpoints) and traceability; supports ownership
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **DMBOK2-DG** (DAMA) -- Ch. 3 — Data Governance -- Defines data governance activities including data ownership, stewardship, policies, and standards; the authoritative guide for establishing data accountability.
- **DMBOK2-MM** (DAMA) -- Ch. 12 — Metadata Management -- Defines practices for managing metadata to support data understanding and governance; supports data lineage, definitions, stewardship, and discoverability.
- **NISTCSF2-GV.RR** (NIST) -- GV.RR — Roles, Responsibilities, and Authorities -- Establishes and communicates cybersecurity roles, responsibilities, and authorities; supports ownership, stewardship, and accountability standards.
- **NISTCSF2-ID.AM** (NIST) -- ID.AM — Asset Management -- Identifies and manages assets (data, hardware, software, systems, facilities, services, people) to enable risk management; supports ownership, inventory, and lifecycle.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-01
- DEA-02

#### 5.2.2 Related Standard

DATA-02, DATA-03, DATA-06, DATA-07, GOV-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
