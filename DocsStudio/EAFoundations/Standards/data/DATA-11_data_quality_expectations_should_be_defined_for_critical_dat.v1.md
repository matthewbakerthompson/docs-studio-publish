---
standard_id: DATA-11
title: "Data quality expectations should be defined for critical datasets"
domain: "Data Architecture & Information"
togaf_domain: "Data Architecture"
phase: "Phase 2"
fast_path_gate: false
severity: MEDIUM
status: Active
version: v1.0
owner: DG
derived_principles: [DEA-02, DEA-04]
reference_ids: [ISO8000-61-2016, BCBS239-P2, COBIT2019-APO14, DMBOK2-DQ]
required_fields: []
evidence_types: [Link, Attestation]
verification_summary: "Evidence exists for defined data quality expectations and monitoring on critical datasets"
supported_by_patterns: "TBD"
---

# {{chunk:ea.title.standard.data-11.v1}}
## 1. Standard Statements

- Quality expectations (e.g., completeness, accuracy, timeliness) must be defined and monitored for critical datasets.
- Breaches must be reported to data owners with assigned remediation owners and tracked to closure.

## 2. Purpose

### 2.1 Understanding This Standard

Data Architecture & Information standards establish expectations for how data assets are governed, classified, and managed across the enterprise.

Teams encounter this standard when new data assets are registered, existing assets undergo significant change, or data governance records are updated.

This standard exists to operationalize the following architectural principles:

- DEA-02 — Ensure data is understandable, discoverable, and traceable
- DEA-04 — Design for responsible data use over time

Teams can accelerate compliance by adopting approved patterns:

- No approved pattern linked yet.

### 2.2 Practical Examples

**Compliant Example:** The customer master has defined quality expectations: completeness >99%, accuracy validated against source. Monitoring runs daily; breaches are reported to the data owner. A completeness drop triggers remediation before it reaches the threshold. Evidence is available for audit.

**Non-Compliant Example:** A critical dataset has no quality expectations. Duplicate and stale records accumulate. A report produces incorrect numbers. The issue is discovered only when a customer complains. No monitoring exists to alert the data owner before impact.

## 3. Applicability

This standard applies to all data assets in the enterprise. It applies when: new data assets are registered; existing assets undergo significant change; or data governance records are updated. Compliance is required for data assets in the catalog.

### 3.1 Exceptions and Considerations

Exception requests must be submitted through the ARB waiver process. Submit: justification for the deviation; assessment of residual risk; and remediation plan (if applicable). The Architecture Review Board approves or denies. Waivers are time-boxed and must include a target date for full compliance.

## 4. Verification & Evidence

Evidence exists for defined data quality expectations and monitoring on critical datasets

## 5. References

### 5.1 Governance Framework References

External frameworks and standards this requirement is derived from.

- **ISO8000-61-2016** (ISO) -- ISO 8000-61:2016 -- Defines process reference model for data quality management; supports authoritative sources
- **BCBS239-P2** (BCBS) -- Principle 2 (Data architecture and IT infrastructure) -- Requires data architecture/IT infrastructure that supports aggregation/reporting in normal and stress conditions; supports authoritative sources
- **COBIT2019-APO14** (COBIT) -- APO14 Managed Data -- Manages data assets throughout their lifecycle to ensure quality, integrity, and availability; supports data governance, classification, lineage, and quality standards.
- **DMBOK2-DQ** (DAMA) -- Ch. 13 — Data Quality -- Defines data quality management practices including measurement, monitoring, and improvement; supports quality expectations and duplication management.

### 5.2 Internal References

#### 5.2.1 Derived from Principles

- DEA-02
- DEA-04

#### 5.2.2 Related Standard

DATA-01, DATA-03, DATA-05, DATA-06, DATA-10

#### 5.2.3 Satisfied by Patterns

No approved pattern linked yet.

---

{{include:change_history_block.md}}

{{include:standard_footer.md}}
